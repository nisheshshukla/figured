# TODO (Nishesh)

- [ ] Get figured upstream where developers already are (the moat is being the default):
  - [ ] LangChain: contribute the middleware to `langchain` community middleware / docs.
  - [ ] OpenAI Agents SDK: an example in their examples or docs (guardrails page).
  - [ ] Claude Agent SDK: a hooks example.
  - [ ] Vercel AI SDK: a `toolApproval` example.
  - [ ] MCP gateways: plugins for Docker MCP Gateway, agentgateway, and LiteLLM's guardrails.
  - [ ] AgentDojo: register figured as a defence (pipeline element) upstream.

- [x] npm: first publish of the TypeScript package as `@nisheshshukla/figured` (npm refused `figured` as too close to `figures`): `cd js && npm publish --access public --auth-type=web`
- [x] npm: a job in `.github/workflows/release.yml` publishes on `js-v*` tags with provenance (see `CONTRIBUTING.md`, Releasing).
- [x] npm: trusted publisher added on npmjs.com (GitHub Actions, `nisheshshukla/figured`, `release.yml`, environment `npm`; permissions publish and stage publish) and the `npm` GitHub environment created, on 2026-12-08. The first `js-v*` tag is the first end-to-end run.
- [x] npm: deprecated the stray `0.0.0-stage` version ("Placeholder from the first publish. Install 0.1.0 or later.") on 2026-12-08.
