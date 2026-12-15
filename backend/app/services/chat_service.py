"""Chat orchestration: agent call, deterministic result cards and number grounding.

Two independent safeguards keep invented numbers out of the UI (PDF §13.4):

1. **Result cards** – every scientific value the UI shows for an agent answer is
   rendered from run artifacts by :class:`MetricsService`, never parsed from the
   LLM's prose.
2. **Number grounding** – every number in the answer text is checked against the
   tool observations of this request, the result cards, and the user's
   question. Any unmatched number marks the answer
   ``contains_unverified_numbers``; the UI then labels the prose as unverified.
   The agent's own ``grounding_check`` output, when provided, is shown as well.
"""

from __future__ import annotations

import math
import re
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from ..adapters.agent import AgentAdapter, AgentReply
from ..exceptions import AgentUnavailableError, NotFoundError
from ..schemas import (
    ChatRequest,
    ChatResponse,
    GroundingReport,
    MetricValue,
    ResultCard,
    SourceRef,
    is_valid_run_id,
)
from .metrics_service import MetricsService

NUMBER_RE = re.compile(r"(?<![\w.])[-+−]?(?:\d+(?:[.,]\d+)?|\.\d+)(?:[eE][-+−]?\d+)?(?![\w])")
# Run identifiers: PDF layout "<template>-<model>-YYYYMMDD-HHMMSS-<sha>" and the team
# pipeline's "YYYYMMDD-HHMMSS-<6 hex>" (neuralcompact/runs.py).
RUN_ID_LIKE = re.compile(
    r"(?:[A-Za-z0-9_][A-Za-z0-9_.\-]*-)?\b\d{8}-\d{4,6}-[0-9a-f]{6,40}\b"
)
REL_TOLERANCE = 0.005  # rounding tolerance (0.5 %)
SCALED_TOLERANCE = 0.0005  # stricter tolerance for unit-rescaled matches (0.05 %)
SCALES = (1.0, 100.0, 0.01, 1000.0, 0.001)  # fraction↔%, V↔mV, s↔ms renderings
MAX_RESULT_CARDS = 5


def _parse_number(text: str) -> float | None:
    cleaned = text.replace("−", "-").replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def extract_numbers(text: str) -> list[str]:
    """Numbers in free text, excluding digits that are part of run identifiers."""
    stripped = RUN_ID_LIKE.sub(" ", text)
    return [m.group(0) for m in NUMBER_RE.finditer(stripped)]


def collect_numbers(value: Any, out: list[float], depth: int = 0) -> None:
    """All numeric values (and list lengths) inside observations, including numbers in strings."""
    if depth > 10 or len(out) > 50_000:
        return
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, (int, float)):
        if math.isfinite(float(value)):
            out.append(float(value))
    elif isinstance(value, str):
        for token in extract_numbers(value[:5000]):
            number = _parse_number(token)
            if number is not None:
                out.append(number)
    elif isinstance(value, dict):
        for item in value.values():
            collect_numbers(item, out, depth + 1)
    elif isinstance(value, (list, tuple)):
        out.append(float(len(value)))
        for item in value[:2000]:
            collect_numbers(item, out, depth + 1)


def is_grounded(number: float, evidence: Iterable[float]) -> bool:
    """True if ``number`` is a recorded value, allowing for display rounding.

    Unscaled matches accept a 0.5 % rounding tolerance (or exact rounding to the
    displayed decimals). Unit-rescaled matches (fraction↔%, V↔mV, s↔ms) must agree
    to 0.05 %, so a rescaled value cannot "accidentally" ground a different claim.
    """
    for observed in evidence:
        if number == observed or abs(number - observed) <= max(1e-15, REL_TOLERANCE * abs(observed)):
            return True
        if observed != 0 and number != 0 and _same_when_rounded(number, observed):
            return True
        for scale in SCALES[1:]:
            target = observed * scale
            if abs(number - target) <= max(1e-15, SCALED_TOLERANCE * abs(target)):
                return True
    return False


def _same_when_rounded(shown: float, recorded: float) -> bool:
    text = f"{shown:.15g}"
    if "e" in text or "." not in text:
        return False
    decimals = len(text.split(".")[1])
    return round(recorded, decimals) == shown


def ground_answer(answer: str | None, question: str, observations: list[Any], cards: list[ResultCard]) -> GroundingReport:
    if not answer:
        return GroundingReport()
    evidence: list[float] = []
    for observation in observations:
        collect_numbers(observation, evidence)
    for card in cards:
        for metric in card.metrics:
            for value in (metric.value, metric.reference_value, metric.abs_error, metric.rel_error):
                if value is not None:
                    evidence.append(value)
    collect_numbers(question, evidence)
    grounded: list[str] = []
    ungrounded: list[str] = []
    tokens = extract_numbers(answer)
    for token in tokens:
        number = _parse_number(token)
        if number is not None and is_grounded(number, evidence):
            grounded.append(token)
        else:
            ungrounded.append(token)
    return GroundingReport(numbers_in_answer=len(tokens), grounded=grounded, ungrounded=ungrounded)


class ChatService:
    def __init__(self, agent: AgentAdapter, metrics: MetricsService) -> None:
        self.agent = agent
        self.metrics = metrics

    @staticmethod
    def new_request_id(request: ChatRequest) -> str:
        if request.client_request_id:
            return f"req-{request.client_request_id}"
        return f"req-{uuid.uuid4().hex}"

    def _result_card(self, run_id: str) -> ResultCard | None:
        try:
            summary = self.metrics.store.get_run(run_id)
        except Exception:  # noqa: BLE001 - unknown/invalid run referenced by the agent: no card
            return None
        bench = self.metrics.benchmark(run_id)
        physics = self.metrics.physics(run_id)
        metrics: list[MetricValue] = [m for m in (*bench.accuracy, *bench.figures_of_merit) if m.status == "available"]
        return ResultCard(
            run_id=run_id,
            title=f"{summary.template or '?'} · {summary.model or '?'}",
            status=summary.status,
            is_fixture=summary.is_fixture,
            metrics=metrics[:16],
            physics_overall=physics.overall_status,
        )

    def _respond(self, reply: AgentReply, question: str) -> ChatResponse:
        run_ids = [r for r in reply.run_ids if is_valid_run_id(r)]
        cards = [c for c in (self._result_card(r) for r in run_ids[:MAX_RESULT_CARDS]) if c is not None]
        observations = [item.observation for item in reply.tool_trace] + [item.output_summary for item in reply.tool_trace]
        grounding = ground_answer(reply.answer, question, observations, cards)
        grounding.agent_reported_check = reply.agent_ungrounded
        if reply.answer is None:
            trust = "no_answer"
        elif grounding.ungrounded or (reply.agent_ungrounded):
            trust = "contains_unverified_numbers"
        elif grounding.numbers_in_answer == 0:
            trust = "no_numbers"
        else:
            trust = "grounded"
        sources = [SourceRef(**s) for s in reply.sources] or [SourceRef(run_id=r) for r in run_ids]
        return ChatResponse(
            request_id=reply.request_id,
            session_id=reply.session_id,
            status=reply.status,  # type: ignore[arg-type]
            answer=reply.answer,
            answer_trust=trust,
            tool_trace=reply.tool_trace,
            run_ids=run_ids,
            job_ids=reply.job_ids,
            sources=sources,
            result_cards=cards,
            grounding=grounding,
            agent_mode=self.agent.mode,
            development_fixture=reply.development_fixture,
            error=reply.error,
            created_at=datetime.now(UTC),
        )

    def chat(self, request: ChatRequest) -> ChatResponse:
        request_id = self.new_request_id(request)
        reply = self.agent.ask(request_id, request)
        return self._respond(reply, request.question)

    def poll(self, request_id: str) -> ChatResponse:
        reply = self.agent.poll(request_id)
        if reply is None:
            has = getattr(self.agent, "has_request", None)
            if has is None:
                if self.agent.mode == "disabled":
                    raise AgentUnavailableError()
                raise NotFoundError("This agent mode does not keep pending requests.")
            if not has(request_id):
                raise NotFoundError("Unknown chat request id.")
            return ChatResponse(
                request_id=request_id, session_id="unknown", status="pending", agent_mode=self.agent.mode,
                created_at=datetime.now(UTC),
            )
        return self._respond(reply, "")
