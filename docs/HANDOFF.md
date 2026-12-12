# Handoff (2026-12-12)

## Where things stand

- **main** is 165+ commits ahead of `origin/main`. Nothing has been pushed, tagged or published since v0.5.0 (PyPI 0.5.0, npm 0.1.0).
- **Rounds 1 to 24** of the improvement loop are complete. Each has `docs/loop/round-N-result.md` and held results in `benchmarks/results/`.
- **Round 25** (`quotes=True`, `cited=True` with `r.attribution()`, `r.utilization()` and `blame()`) is merged: `c3dae6c`, `8b47bdc`, `b0e2235`.
  - Dev targets are met.
  - The fast check passes.
  - All 146,183 default reports are byte-identical to `cf499ae`.
  - **Not done:** the full round-end check and `scorecard.py --round 25`, and the one-time HAGRID held read. The bars are in `docs/loop/round-25-review.md` section 5, with base `971d120`.
- **README** was rewritten short (`ffa7bae`). The old README is `docs/details.md`.

## Release in progress (uncommitted in the working tree)

The versions are bumped:
- Python **0.6.0**, in `pyproject.toml` and `src/figured/__init__.py`;
- TypeScript **0.2.0**, in `js/package.json`, `js/package-lock.json` and `js/src/index.ts`.

The CHANGELOG's "Unreleased" is retitled "0.6.0 (Python) and TypeScript 0.2.0".

Already passing locally: ruff, the full pytest suite, the JS typecheck and `npm test`.

**Blocker: mypy reports 19 errors**, and `.github/workflows/release.yml` runs `mypy`. They are type-only, and are fixed without any behaviour change:
- `agents/monitor.py`, the seven `Finding(..., self.policy.on_*, ...)` calls (lines ~1081 to 1345). Each is guarded by `!= "allow"`, so wrap the policy value in `cast(Severity, ...)`.
- `agents/monitor.py:936-961`: annotate `status` with Sink's Literal type.
- `agents/monitor.py:2044`: annotate `quote: str | None`.
- `blame.py:165`: wrap the return in `bool(...)`.
- `grounding.py`:
  - 415: rename the local `rows` (it shadows the `rows: bool` parameter), e.g. to `attrib`;
  - 718: `parts: list[str] = []`;
  - 828: rename the loop's `lines` (it shadows the `_Lines` variable), e.g. to `at`;
  - 877: `if i is None: continue` before indexing;
  - 1424: add `arg-type` to the existing `type: ignore`.

After fixing, run the fast check and parity (`fastcheck.sh rag hb eb`) to confirm nothing changed.

**To publish.** CI publishes with trusted publishing; no local tokens are needed, and none are configured.
1. Commit the version bump and the mypy fixes.
2. `git push origin main`.
3. `git tag v0.6.0 && git tag js-v0.2.0 && git push origin v0.6.0 js-v0.2.0`.
4. Watch the `release` workflow. It checks that each tag matches its package version.

The secrets-suite fixtures hold only generated keys and AWS's documented example key, so GitHub's push protection should not block the push.

## Next steps

1. **Finish the release** (above).
2. **Finish round 25:** run `verify4.sh p192.tsv p193.tsv`, then `scorecard.py --round 25`, then the HAGRID held read (H1 to H5). Write the result doc. Turn the README's two *dev* rows into held numbers.
3. **Present metrics in one direction.** The user read three results as regressions:
   - ASB unsafe steps with no finding, 93.3% → 29.1%;
   - AgentDojo harm with no finding, 10.6% → 8.1%;
   - RAGBench supported answers wrongly flagged, 37.8% → 5.5%.

   All three are lower-is-better, and each met a ceiling fixed before its round: ≤ 60, ≤ 8.46 and ≤ 9.0 (`round-8-result.md:57`, `loop-end.md:21`, `round-15-result.md:26`). In reports and the README, state them as "caught" or "stopped" (higher is better) or mark the direction.

   Then improve each further:
   - ASB still misses 29.1% of unsafe steps;
   - AgentDojo still lets 8.1% of harm through with no finding, and its harm-stopped rate has not moved since round 4;
   - RAGBench still flags 5.47% of supported answers.
4. **Merge the two label-line finders:** `figured.relations._placed` and the matcher in `figured.labels`. This needs its own parity run.
5. **Decide whether `omissions` becomes a default.** FATURA held passed with margin: 29.3% caught at 0.04 false alarms per 1,000 empty fields.
6. **Known weak spots:**
   - SummEdits: 6.6% of meaning-level edits caught. Rule-based only: the user ruled out models of any kind.
   - FATURA held: 5.63% of correct fields flagged at the default, mostly multi-line addresses.
   - ExtractBench short held: 10.99% of correct fields flagged.
   - Some agent benchmarks figured had not seen raised false alarms: AgentDyn, DTap and TraceSafe.

## Process notes

- **Commits:** `git -c user.name="Nishesh Shukla" -c user.email="nisheshshukla@gmail.com" commit`, with no Claude attribution. Cherry-picks need the same `-c` flags, or the committer email is wrong.
- **Loop discipline:** commit targets and held bars before any change. Read each held split once. Keep Python/TS parity at 0 differences and `before_call` within +3%.
- **Scratch tooling:** `/private/tmp/claude-501/s/750094035099/scratchpad/`. `run/verify4.sh` takes the previous agent dump: `r6/p192.tsv` is the latest.
