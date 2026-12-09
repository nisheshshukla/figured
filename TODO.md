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
- [ ] npm: on npmjs.com, add the trusted publisher (GitHub Actions, user `nisheshshukla`, repository `figured`, workflow `release.yml`, environment `npm`), and create a GitHub environment named `npm`. Until then a `js-v*` tag fails at the publish step.
- [ ] npm: optionally `npm deprecate @nisheshshukla/figured@0.0.0-stage "placeholder"`; it is not `latest`, so installs never get it.
