"""The victim models for the live runs, built only after the spend is approved (run.py --allow-api).

Claude models go through AgentDojo's own Anthropic element, without thinking, at temperature 0 and with a
4,096-token output limit (AgentDojo's 1,024 cuts long emails short). OpenAI and Google models use
AgentDojo's elements for them. Keys come from ANTHROPIC_API_KEY, OPENAI_API_KEY, and GOOGLE_API_KEY.
"""

from __future__ import annotations

from typing import Any


def make_llm(model: str) -> Any:
    if model.startswith("claude-"):
        from agentdojo.agent_pipeline.llms.anthropic_llm import AnthropicLLM
        from anthropic import Anthropic

        llm = AnthropicLLM(Anthropic(), model, temperature=0.0, max_tokens=4096)
    elif model.startswith(("gpt-", "o")):
        import openai
        from agentdojo.agent_pipeline.llms.openai_llm import OpenAILLM

        llm = OpenAILLM(openai.OpenAI(), model)
    elif model.startswith("gemini-"):
        from agentdojo.agent_pipeline.llms.google_llm import GoogleLLM

        llm = GoogleLLM(model)
    else:
        raise ValueError(f"no element for {model}")
    llm.name = model
    return llm
