# strategies/ — trading strategies (planned)

One folder per strategy:

```
strategies/<strategy-name>/
├── SPEC.md      ← filled-in copy of docs/STRATEGY_TEMPLATE.md (required first)
└── ...          ← implementation (added after the spec is approved)
```

Strategies only produce signals. Position size and risk checks are handled by the backtester.
