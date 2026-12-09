# TODO (Nishesh)

- [ ] Get figured upstream where developers already are (the moat is being the default):
  - [ ] LangChain: contribute the middleware to `langchain` community middleware / docs.
  - [ ] OpenAI Agents SDK: an example in their examples or docs (guardrails page).
  - [ ] Claude Agent SDK: a hooks example.
  - [ ] Vercel AI SDK: a `toolApproval` example.
  - [ ] MCP gateways: plugins for Docker MCP Gateway, agentgateway, and LiteLLM's guardrails.
  - [ ] AgentDojo: register figured as a defence (pipeline element) upstream.

- [ ] npm: first publish of the TypeScript package as `@nisheshshukla/figured` (npm refused `figured` as too close to `figures`): `cd js && npm publish --access public --auth-type=web`
- [ ] npm: after the first publish, add a trusted publisher on npmjs.com (repository `nisheshshukla/figured`, workflow `release.yml`) and an npm job in `.github/workflows/release.yml`, so later releases publish from CI with provenance like PyPI does.
