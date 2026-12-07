## Hackathon mode (until Tue 8 Dec 2026 submission; delete this section afterwards)
- Read PROJECT-CONTEXT.md first. The Day 1 demo path (§10) is the spec: don't build what isn't on it unless asked.
- Make the smallest change that gets the demo path working. No refactors, no test suites, no new dependencies without asking.
- Agents/sub-agents: ask Nischay before creating one; build only if needed.
- Numbers shown to judges come from code, never from the LLM. Every LLM call gets a timeout and a rules fallback.
- Keep repo, venv, data and model caches on D:\ (C: is low on space).
- Commit after every working state with a clear message, so we can roll back fast.
- Secrets live in .env (gitignored), never in code. Keep .env.example up to date with variable names only.
- When a feature becomes Working, Partial or Mocked, update §0 and §8/§9 in PROJECT-CONTEXT.md.
