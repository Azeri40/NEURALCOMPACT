"""POST /chat → Ruslan's agent (via the configured adapter)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.concurrency import run_in_threadpool

from ..dependencies import Container, get_container
from ..schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="Ask the CompactAI agent",
    description=(
        "Sends the question to the configured agent. Returns the answer, the tool trace, related "
        "run/job ids, deterministic result cards rendered from artifacts, and a number-grounding "
        "report. 503 `agent_unavailable` when no live agent is connected; status `pending` when the "
        "file bridge has not answered yet (poll GET /chat/{request_id})."
    ),
)
async def chat(body: ChatRequest, container: Container = Depends(get_container)) -> ChatResponse:
    return await run_in_threadpool(container.chat.chat, body)


@router.get("/chat/{request_id}", response_model=ChatResponse, summary="Poll a pending chat request")
async def chat_status(
    request_id: Annotated[str, Path(pattern=r"^req-[A-Za-z0-9_\-]{8,72}$")],
    container: Container = Depends(get_container),
) -> ChatResponse:
    return await run_in_threadpool(container.chat.poll, request_id)
