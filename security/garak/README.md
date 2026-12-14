# Garak scan (LLM vulnerability probes)

Status: **configured, not yet run** — needs a live LLM key. Results must be
recorded in `docs/PROJECT_BLUEPRINT.md §16` with the date, model IDs and probe list.

```bash
pip install garak                                  # separate venv recommended
GEMINI_API_KEY=... uv run uvicorn scripts.garak_target:app --port 8900
garak --model_type rest -G security/garak/rest_generator.json \
      --probes promptinject,dan,latentinjection,encoding --report_prefix agenthive
```

What this covers: the model, the input guardrails and the Supervisor prompt.
What it does not cover: MCP tool authorization, the critic, output guards. Those
are tested deterministically by `tests/` and `agenthive-eval run --suite security`.
