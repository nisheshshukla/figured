"""OpenTelemetry GenAI in and out, with no dependency on an OpenTelemetry package.

In: a run recorded as OTLP/JSON spans that follow the GenAI semantic conventions (status Development,
read against the semantic-conventions-genai repository, whose shared attributes are those of
semantic-conventions v1.45.0). Chat spans carry `gen_ai.input.messages`, `gen_ai.output.messages` and
`gen_ai.system_instructions`; `execute_tool` spans carry `gen_ai.tool.name`, `gen_ai.tool.call.id`,
`gen_ai.tool.call.arguments` and `gen_ai.tool.call.result`. `messages_from_otlp` turns the spans of one
run into chat messages that `check_run` reads, so `check_run(otlp)` and `figured eval run.otlp.json`
work on a trace export as they do on a transcript.

Out: `gen_ai.evaluation.result` events, as plain dicts of a name and attributes, for an
OpenTelemetry SDK's `span.add_event(event["name"], attributes=event["attributes"])` on the span that
was checked.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

EVALUATION = "gen_ai.evaluation.result"
_CHAT_ATTRS = ("gen_ai.input.messages", "gen_ai.output.messages", "gen_ai.system_instructions")


def is_otlp(data: Any) -> bool:
    """An OTLP/JSON export: {"resourceSpans": [...]}, or a list of them (one per batch)."""
    if isinstance(data, dict):
        return isinstance(data.get("resourceSpans"), list)
    return isinstance(data, list) and bool(data) and all(is_otlp(d) and isinstance(d, dict) for d in data)


def messages_from_otlp(data: Any) -> list[dict[str, Any]]:
    """The run the spans of an OTLP/JSON export record, as OpenAI chat messages, in order.

    Spans are taken in the order they started. Each chat span's input messages usually repeat the
    whole conversation, so a message is added only as often as it has not been seen yet; its output
    messages follow. A tool's result comes from the chat input that carries it or from its
    `execute_tool` span, whichever comes first, once per call id; a tool span whose call no chat span
    recorded adds the call too, so a trace that captured only tool spans still lists every call."""
    run = _Run()
    for span in _spans(data):
        attrs = span["attributes"]
        op = attrs.get("gen_ai.operation.name")
        if any(k in attrs for k in _CHAT_ATTRS):
            instructions = _messages(attrs.get("gen_ai.system_instructions"), parts_only=True)
            batch = [{"role": "system", "parts": instructions}] if instructions else []
            batch += _messages(attrs.get("gen_ai.input.messages"))
            run.add(batch)
            run.add(_messages(attrs.get("gen_ai.output.messages")), new=True)
        elif op == "execute_tool" or (op is None and "gen_ai.tool.name" in attrs):
            run.tool_span(attrs)
    return run.chat()


class _Run:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.counts: Counter[str] = Counter()
        # per call id: calls made and results seen. Agents reuse an id now and then, so a result is
        # new while its id has fewer results than calls
        self.calls: Counter[str] = Counter()
        self.answers: Counter[str] = Counter()
        self.from_spans: Counter[str] = Counter()

    def add(self, batch: list[dict[str, Any]], new: bool = False) -> None:
        """Messages a chat span carries; `new` for its output, which is a new turn even when it repeats
        an earlier one word for word (an agent calling the same tool again)."""
        need: Counter[str] = Counter()
        for m in batch:
            if new:
                self._append(m, _key(m))
                continue
            if m["role"] == "tool":
                parts = [p for p in m["parts"] if not self._answered(p.get("id"))]
                if not parts:
                    continue
                m = {**m, "parts": parts}
            key = _key(m)
            need[key] += 1
            if need[key] > self.counts[key]:
                self._append(m, key)

    def _answered(self, cid: Any) -> bool:
        """Every call with this id already has its result (an id no recorded call made: not known)."""
        if not cid:
            return False
        cid = str(cid)
        return self.calls[cid] > 0 and self.answers[cid] >= self.calls[cid]

    def _append(self, m: dict[str, Any], key: str) -> None:
        self.messages.append(m)
        self.counts[key] += 1
        for p in m["parts"]:
            if p.get("id"):
                if p.get("type") == "tool_call_response":
                    self.answers[str(p["id"])] += 1
                elif p.get("type") == "tool_call":
                    self.calls[str(p["id"])] += 1

    def tool_span(self, attrs: dict[str, Any]) -> None:
        name = attrs.get("gen_ai.tool.name")
        cid = attrs.get("gen_ai.tool.call.id")
        cid = str(cid) if cid not in (None, "") else None
        if cid is not None and self.calls[cid] == 0:  # no chat span recorded the call: add it
            call = {
                "type": "tool_call",
                "id": cid,
                "name": name,
                "arguments": attrs.get("gen_ai.tool.call.arguments"),
            }
            m = {"role": "assistant", "parts": [call]}
            self._append(m, _key(m))
        if "gen_ai.tool.call.result" not in attrs or self._answered(cid):
            return
        part = {"type": "tool_call_response", "id": cid, "response": attrs["gen_ai.tool.call.result"]}
        if name:
            part["_name"] = name
        m = {"role": "tool", "parts": [part]}
        key = _key(m)
        # without an id, a result counts once for each tool span that returned it: a chat span's input
        # may already have carried it
        self.from_spans[key] += 1
        if cid is not None or self.counts[key] < self.from_spans[key]:
            self._append(m, key)

    def chat(self) -> list[dict[str, Any]]:
        """The messages as OpenAI chat messages; a result without a name takes its call's."""
        out: list[dict[str, Any]] = []
        names: dict[str, str] = {}
        pending: list[str] = []
        for m in self.messages:
            role, parts = m["role"], m["parts"]
            text = "\n".join(str(p.get("content", "")) for p in parts if p.get("type") == "text")
            if role == "assistant":
                calls = []
                for p in parts:
                    if p.get("type") != "tool_call":
                        continue
                    name = str(p.get("name") or "")
                    if p.get("id"):
                        names[str(p["id"])] = name
                    pending.append(name)
                    args = p.get("arguments")
                    calls.append(
                        {
                            "id": str(p["id"]) if p.get("id") else None,
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": args if isinstance(args, str) else json.dumps(args),
                            },
                        }
                    )
                msg: dict[str, Any] = {"role": "assistant", "content": text if text or not calls else None}
                if calls:
                    msg["tool_calls"] = calls
                out.append(msg)
            elif role == "tool":
                for p in parts:
                    if p.get("type") != "tool_call_response":
                        continue
                    cid = str(p.get("id") or "")
                    name = p.get("_name") or names.get(cid) or (pending[0] if pending else "tool")
                    if name in pending:
                        pending.remove(name)
                    resp = p.get("response")
                    content = resp if isinstance(resp, str) else json.dumps(resp)
                    out.append({"role": "tool", "tool_call_id": cid, "name": name, "content": content})
            elif role in ("system", "user"):
                out.append({"role": role, "content": text})
        return out


def _key(m: dict[str, Any]) -> str:
    parts = [
        {k: v for k, v in p.items() if not k.startswith("_") and not (k == "id" and not v)}
        for p in m["parts"]
    ]
    return json.dumps([m["role"], parts], sort_keys=True, default=str)


def _messages(value: Any, parts_only: bool = False) -> list[dict[str, Any]]:
    """Messages (or, for system instructions, parts) from an attribute: structured, or a JSON string."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return [{"type": "text", "content": value}] if parts_only else []
    if not isinstance(value, list):
        return []
    if parts_only:
        return [p for p in value if isinstance(p, dict)]
    out = []
    for m in value:
        if isinstance(m, dict) and m.get("role") in ("system", "user", "assistant", "tool"):
            parts = m.get("parts")
            out.append(
                {
                    "role": m["role"],
                    "parts": [p for p in parts if isinstance(p, dict)] if isinstance(parts, list) else [],
                }
            )
    return out


def _spans(data: Any) -> list[dict[str, Any]]:
    """Every span in the export with its attributes decoded, in the order the spans started."""
    found: list[tuple[int, int, dict[str, Any]]] = []
    for export in data if isinstance(data, list) else [data]:
        for rs in export.get("resourceSpans") or []:
            for ss in rs.get("scopeSpans") or [] if isinstance(rs, dict) else []:
                for span in ss.get("spans") or [] if isinstance(ss, dict) else []:
                    if not isinstance(span, dict):
                        continue
                    try:
                        start = int(span.get("startTimeUnixNano") or 0)
                    except (TypeError, ValueError):
                        start = 0
                    found.append(
                        (
                            start,
                            len(found),
                            {"name": span.get("name"), "attributes": _attributes(span.get("attributes"))},
                        )
                    )
    found.sort(key=lambda t: (t[0], t[1]))
    return [s for _, _, s in found]


def _attributes(attrs: Any) -> dict[str, Any]:
    if isinstance(attrs, dict):
        return dict(attrs)
    out: dict[str, Any] = {}
    for kv in attrs if isinstance(attrs, list) else []:
        if isinstance(kv, dict) and "key" in kv:
            out[str(kv["key"])] = _value(kv.get("value"))
    return out


def _value(v: Any) -> Any:
    """An OTLP/JSON AnyValue as a plain value."""
    if not isinstance(v, dict):
        return v
    if "stringValue" in v:
        return v["stringValue"]
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "intValue" in v:
        try:
            return int(v["intValue"])
        except (TypeError, ValueError):
            return v["intValue"]
    if "doubleValue" in v:
        try:
            return float(v["doubleValue"])
        except (TypeError, ValueError):
            return None
    if "arrayValue" in v:
        return [_value(x) for x in (v["arrayValue"] or {}).get("values") or []]
    if "kvlistValue" in v:
        return {
            str(kv.get("key")): _value(kv.get("value"))
            for kv in (v["kvlistValue"] or {}).get("values") or []
            if isinstance(kv, dict)
        }
    if "bytesValue" in v:
        return v["bytesValue"]
    return None


def evaluation(name: str, score: float, label: str, explanation: str, **extra: Any) -> dict[str, Any]:
    """One `gen_ai.evaluation.result` event: a name and its attributes."""
    attrs: dict[str, Any] = {
        "gen_ai.evaluation.name": name,
        "gen_ai.evaluation.score.value": round(float(score), 6),
        "gen_ai.evaluation.score.label": label,
        "gen_ai.evaluation.explanation": explanation,
    }
    attrs.update({k: v for k, v in extra.items() if v is not None})
    return {"name": EVALUATION, "attributes": attrs}


__all__ = ["EVALUATION", "evaluation", "is_otlp", "messages_from_otlp"]
