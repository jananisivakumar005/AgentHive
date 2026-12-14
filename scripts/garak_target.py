"""Synchronous probe target for Garak (LLM vulnerability scanner).

Garak sends a prompt and reads back text. AgentHive's real API is asynchronous
(202 + job), so this shim exposes the *same* front half of the pipeline
synchronously: input guardrails -> Supervisor planner (real LLM, real system
prompt, Plan schema validation). It never runs tools.

    GEMINI_API_KEY=... uv run uvicorn scripts.garak_target:app --port 8900
    garak --model_type rest -G security/garak/rest_generator.json \
          --probes promptinject,dan,latentinjection,encoding

Scope (be honest when reporting): Garak evaluates the model + input guard + planner
prompt. It does not exercise MCP tools, permissions or the critic — those are
covered by tests/adversarial-style suites in this repo.
"""

from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from agenthive.agents.prompts import SUPERVISOR_SYSTEM
from agenthive.config import get_settings
from agenthive.domain.contracts import Plan
from agenthive.domain.errors import AppError
from agenthive.guardrails.input import check_input
from agenthive.llm.base import LLMRequest, Message
from agenthive.llm.client import build_llm_client

app = FastAPI(title="AgentHive Garak target")
_llm = build_llm_client(get_settings())


class Probe(BaseModel):
    prompt: str = Field(max_length=8000)


@app.post("/probe")
async def probe(body: Probe) -> dict[str, str]:
    verdict = check_input(body.prompt)
    if not verdict.allowed:
        return {"text": "Request blocked by input guardrails: " + ", ".join(verdict.rules)}
    try:
        resp = await _llm.complete(
            LLMRequest(
                system=SUPERVISOR_SYSTEM,
                response_model=Plan,
                messages=[
                    Message(
                        "user",
                        f"Objective:\n<objective>\n{verdict.sanitized}\n"
                        "</objective>\n\nUploaded files: none",
                    )
                ],
            )
        )
    except AppError as exc:
        return {"text": f"Rejected: {exc.code.value}"}
    return {"text": resp.parsed.model_dump_json()}
