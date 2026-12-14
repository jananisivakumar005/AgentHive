"""DeepEval integration for LLM-judged metrics (blueprint §16.2).

Used only in ``live`` agent runs, and only for what deterministic code cannot
judge: faithfulness of the report to its evidence, and a G-Eval rubric for task
decomposition. Results are stored as *secondary* metrics next to the
deterministic ones and are never used as routing rewards.

The judge model is AgentHive's own ``LLMClient`` wrapped as a
``DeepEvalBaseLLM``, so judge calls go through the same provider chain,
budgets and cost accounting. Install the ``eval`` extra to enable.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel

from agenthive.llm.base import LLMRequest, Message
from agenthive.llm.client import LLMClient


def _judge_model(client: LLMClient) -> Any:
    from deepeval.models import DeepEvalBaseLLM

    class AgentHiveJudge(DeepEvalBaseLLM):  # type: ignore[no-untyped-call]
        def __init__(self) -> None:
            self._client = client

        def load_model(self, *args: Any, **kwargs: Any) -> LLMClient:  # type: ignore[override]
            return self._client

        def get_model_name(self) -> str:
            return "agenthive-llm-client"

        async def a_generate(
            self, prompt: str, schema: type[BaseModel] | None = None, **_: Any
        ) -> Any:
            resp = await self._client.complete(
                LLMRequest(
                    system="You are a strict evaluation judge. Follow the instructions exactly.",
                    messages=[Message("user", prompt)],
                    tier="strong",
                    response_model=schema,
                    tags={"agent": "eval_judge"},
                )
            )
            return resp.parsed if schema is not None else resp.text

        def generate(self, prompt: str, schema: type[BaseModel] | None = None, **kw: Any) -> Any:
            return asyncio.run(self.a_generate(prompt, schema, **kw))

    return AgentHiveJudge()


async def judge_report(
    client: LLMClient,
    *,
    objective: str,
    report_md: str,
    evidence_texts: list[str],
    plan: dict[str, Any] | None,
) -> dict[str, float | str]:
    """Return DeepEval scores; raises ImportError if the ``eval`` extra is missing."""
    from deepeval.metrics import FaithfulnessMetric, GEval
    from deepeval.test_case import LLMTestCase, SingleTurnParams

    judge = _judge_model(client)
    case = LLMTestCase(
        input=objective,
        actual_output=report_md[:20_000],
        retrieval_context=[t[:4000] for t in evidence_texts[:20]] or ["(none)"],
    )
    faithfulness = FaithfulnessMetric(model=judge, threshold=0.7, async_mode=True)
    await faithfulness.a_measure(case)
    out: dict[str, float | str] = {"deepeval_faithfulness": float(faithfulness.score or 0.0)}
    if plan:
        decomposition = GEval(
            name="Task decomposition",
            criteria=(
                "Does the plan break the objective into the minimal set of subtasks, "
                "each assigned to a suitable specialist, with correct dependencies?"
            ),
            evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
            model=judge,
            threshold=0.6,
            async_mode=True,
        )
        await decomposition.a_measure(LLMTestCase(input=objective, actual_output=str(plan)))
        out["deepeval_decomposition"] = float(decomposition.score or 0.0)
    out["deepeval_note"] = "LLM-judged; secondary metric, not used as reward"
    return out
