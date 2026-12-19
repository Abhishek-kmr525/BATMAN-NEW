# Contributing

## 1. Workflow

1. Pick an issue from the current milestone (see `docs/ROADMAP.md`). Assign it to yourself.
2. Create a branch from the default branch:
   - `feature/<short-name>` — new functionality
   - `fix/<short-name>` — bug fix
   - `docs/<short-name>` — documentation only
   - `strategy/<strategy-name>` — a new strategy
3. Commit small, focused changes.
4. Open a pull request using the PR template. Link the issue (`Closes #<n>`).
5. The owner reviews and merges.

## 2. Commit messages

- English, imperative mood: `Add MT5 tick download`, `Fix daily loss reset time`.
- First line ≤ 72 characters; details in the body if needed.

## 3. Code rules

- **All comments in English.**
- Every module starts with a header comment: purpose, inputs, outputs.
- Every function has a docstring/comment explaining *what* it does and *why*.
- Comment non-obvious trading logic (e.g. why a fill price is chosen).
- No magic numbers: risk values and settings go into config files.
- Never commit secrets (`.env`, logins, account numbers) or large data files.

## 4. Strategies

- Write the spec first (`docs/STRATEGY_TEMPLATE.md`), get it approved, then implement.
- Strategies return signals only; risk and sizing belong to the engine.

## 5. Labels

| Label | Use |
|---|---|
| `area: bridge` | MT5 connection and data download |
| `area: backtester` | Engine, fills, prop rules |
| `area: strategy` | Strategy specs and implementations |
| `area: portal` | Dashboard and analytics |
| `area: docs` | Documentation |
| `type: feature` / `bug` / `research` | Kind of work |
| `blocked: owner-input` | Waiting for a decision in `OPEN_QUESTIONS.md` |
| `priority: high` | Do first |
