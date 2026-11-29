"""Agent loop: Claude chooses and configures templates through tools; it never makes up numbers.

Grounding is enforced three ways:
1. The system prompt forbids stating any figure not present in a tool result.
2. Every experiment goes through ``run_experiment``, which logs a run the answer must cite.
3. After the answer is produced, :func:`ungrounded_numbers` lists any number in the text
   that does not appear in a tool result, and the API returns that list to the UI.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import anthropic

from . import tools

MODEL = os.environ.get("NC_AGENT_MODEL", "claude-opus-5-5")
MAX_TOOL_ROUNDS = 12

SYSTEM_PROMPT = """\
You are the experiment agent of NeuralCompact, a platform for physics-constrained neural \
compact models of semiconductor devices (FinFET, RRAM, and others).

Turn the user's device question into reproducible experiments using the tools:
- Pick the device template that matches the question; inspect it with describe_template if \
you need its configuration.
- Run experiments with run_experiment. Reuse an existing run (list_runs / get_run) when it \
already answers the question with the same configuration.
- Report results: fit error, physics checks, figures of merit (e.g. Vth, SS, DIBL, Ion/Ioff \
for transistors; set/reset voltage, on/off ratio for RRAM) and SPICE convergence/runtime \
when present.

Hard rules:
- Every number you state must be copied from a tool result in this conversation. Never \
estimate, recall from memory, or compute new figures yourself. If a number is not in a \
tool result, say it was not measured.
- Cite the run id next to every result, like (run 20260101-120000-abc123).
- If a run failed, report the error message; do not guess what the result would have been.
- If no template fits the question, say so and list the templates that exist.
"""

_NUM = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _numbers(text: str) -> list[float]:
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m))
        except ValueError:
            pass
    return out


def ungrounded_numbers(answer: str, tool_texts: list[str], rel_tol: float = 0.02) -> list[str]:
    """Numbers in the answer (ignoring run ids and small integers) with no close match in any
    tool result. Values are compared after rounding, so 0.2112 matches 0.21121587."""
    answer_wo_ids = re.sub(r"\b\d{8}-\d{6}-[0-9a-f]{6}\b", "", answer)
    pool = [abs(x) for t in tool_texts for x in _numbers(t)]
    flagged = []
    for tok in _NUM.findall(answer_wo_ids):
        x = abs(float(tok))
        if float(x).is_integer() and x <= 10:  # list numbering, "2 layers", ...
            continue
        scales = (1, 1e3, 1e-3, 1e6, 1e-6, 1e9, 1e-9, 100, 0.01)  # unit changes, percent
        if not any(abs(x * s - p) <= rel_tol * max(abs(p), 1e-300) for p in pool for s in scales):
            flagged.append(tok)
    return flagged


def run_agent(question: str, history: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    client = anthropic.Anthropic()
    messages: list[Any] = list(history or []) + [{"role": "user", "content": question}]
    trace: list[dict[str, Any]] = []
    run_ids: list[str] = []
    tool_texts: list[str] = []

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=tools.TOOLS,
            messages=messages,
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if response.stop_reason == "refusal":
            return {"answer": "The model declined this request.", "run_ids": run_ids,
                    "trace": trace, "ungrounded_numbers": [], "stop_reason": "refusal"}

        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if response.stop_reason != "tool_use" or not tool_uses:
            answer = "".join(b.text for b in response.content if b.type == "text")
            return {
                "answer": answer,
                "run_ids": run_ids,
                "trace": trace,
                "ungrounded_numbers": ungrounded_numbers(answer, tool_texts),
                "stop_reason": response.stop_reason,
            }

        results = []
        for block in tool_uses:
            try:
                result, run_id = tools.execute(block.name, dict(block.input))
                text = tools.to_text(result)
                if run_id and run_id not in run_ids:
                    run_ids.append(run_id)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": text})
                trace.append({"tool": block.name, "input": block.input, "run_id": run_id})
                tool_texts.append(text)
            except Exception as exc:  # report to the model, don't crash the chat
                results.append({"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                                "content": f"{type(exc).__name__}: {exc}"})
                trace.append({"tool": block.name, "input": block.input, "error": str(exc)})
        messages.append({"role": "user", "content": results})

    return {"answer": "Stopped: too many tool rounds without a final answer.",
            "run_ids": run_ids, "trace": trace, "ungrounded_numbers": [],
            "stop_reason": "max_rounds"}


if __name__ == "__main__":
    import sys

    print(json.dumps(run_agent(" ".join(sys.argv[1:]) or "List the device templates."),
                     indent=2, default=str))
