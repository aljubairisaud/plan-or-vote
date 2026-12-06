"""prompts.py — FROZEN prompt templates for the P4 MVE (Week-5).

Frozen 2026-10-03 (Week-4 required action 4: freeze prompt templates before
the main experiment). Templates are versioned constants; edit NOTHING inline.
Any wording change requires bumping PROMPT_VERSION and recording a dated
entry in EXPERIMENT-LOG.md.

Conditions covered
  direct               : 1 call, task + answer instruction (baseline A)
  plan_then_act        : call 1 task + plan instruction, call 2 execute (B)
  direct_spend_matched : same prompt as direct, n samples + majority vote (E,
                         diagnostic control -- identical wording, extra samples)

Usage:
    import prompts
    body   = prompts.render_task(task)                 # shared task rendering
    p      = prompts.render_direct_prompt(task)         # baseline / E samples
    p1     = prompts.render_plan_prompt(task)           # B call 1
    p2     = prompts.EXECUTION_INSTRUCTION              # B call 2 (user msg)
    sha    = prompts.templates_sha256()                 # freeze fingerprint
"""

from __future__ import annotations

import hashlib

PROMPT_VERSION = "prompts-v3-frozen-2026-11-09"
FROZEN_DATE = "2026-11-09"
# v2 = v1 templates UNCHANGED (byte-identical, MVE reproducibility preserved)
#      + DECOMPOSE_INSTRUCTION / EXECUTE_DECOMPOSED_INSTRUCTION appended for P5
#      conditions C (uses v1 CHECKER/REPLAN) and D. EXPERIMENT-LOG run 5.

# ---------------------------------------------------------------------------
# Frozen instruction strings
# ---------------------------------------------------------------------------

TASK_PREAMBLE = (
    "You are a precise scheduling assistant. Solve the scheduling task below. "
    "Respect every stated constraint. Work within the given working hours and "
    "availability windows. If day selection is required, choose the earliest "
    "valid day; where multiple valid slots exist, choose the earliest one."
)

OUTPUT_FORMAT_INSTRUCTION = (
    "End your reply with a single line starting with 'SOLUTION:' followed "
    "only by the final answer (day, start time to end time, and the meeting "
    "or room/person label for each item when the task has more than one). "
    "Example of the final line format: 'SOLUTION: Monday 10:00 to 11:00'. "
    "Anything before that line is not scored."
)

DIRECT_INSTRUCTION = (
    "Answer directly. You may reason briefly, then give the final answer "
    "using the required SOLUTION line."
)

PLANNING_INSTRUCTION = (
    "Before answering, write a numbered plan of at most 150 words: list the "
    "constraints, the order in which you will apply them, and how you will "
    "verify the slot(s) satisfy every constraint. Do not give the final "
    "answer yet."
)

EXECUTION_INSTRUCTION = (
    "Now follow your plan and give the final answer, starting with "
    "'SOLUTION:'. Restate only the final answer on the SOLUTION line."
)

# Reserved for the full-experiment condition C (replan-on-failure); frozen now
# so the MVE and main grid share one frozen prompt set.
CHECKER_INSTRUCTION = (
    "List every constraint in the task as a checklist, verify the proposed "
    "answer against each item, and reply PASS or FAIL followed by any "
    "violated constraints. Do not propose a new answer."
)

REPLAN_INSTRUCTION = (
    "The check reported FAIL. Identify the violated constraint(s), produce a "
    "corrected answer, and restate it on a new 'SOLUTION:' line."
)

# --- P5 additions (2026-11-05), frozen before any P5 model call ---------------
# Condition C = direct -> CHECKER -> (on FAIL) REPLAN, at most 2 replan rounds.
# Condition D = DECOMPOSE -> EXECUTE_DECOMPOSED.

DECOMPOSE_INSTRUCTION = (
    "Before answering, decompose the task into at most 3 numbered subtasks "
    "that must be solved in order (for example: collect everyone's "
    "constraints, intersect availabilities, apply the duration/preference "
    "constraints). For each subtask state what it must establish. Do not "
    "give the final answer yet."
)

EXECUTE_DECOMPOSED_INSTRUCTION = (
    "Now solve your subtasks one by one, in order, showing each subtask's "
    "result briefly, then verify the final slot against every constraint "
    "and give the final answer on a single 'SOLUTION:' line. Restate only "
    "the final answer on that line."
)

# --- P7 additions (2026-11-09), frozen before any P7 call (EXPERIMENT-LOG run 10) ---

VERIFIER_RERANK_INSTRUCTION = (
    "You are a strict scheduler verifier. Below are candidate answers (numbered) for the "
    "same task stated above. For each candidate, silently check it against every task "
    "constraint. Then reply with EXACTLY two lines: first 'CHECKS: <candidate>: <ok/violation "
    "in <=8 words>; ...' for each candidate, then 'BEST: <candidate number>'. Pick the "
    "earliest-valid candidate on ties. Do not propose new slots."
)

PLAN_RETRY_INSTRUCTION = (
    "Your plan already contained a final answer, which was not allowed. Rewrite the "
    "numbered plan WITHOUT any final answer, time slot, or SOLUTION line - only the "
    "constraint list, the order you will apply them, and how you will verify. Do not "
    "give the final answer yet."
)

JSON_FORMAT_INSTRUCTION = (
    "Give your final answer ONLY as JSON with keys day, start, end (24h 'HH:MM'). "
    "Example: {\"day\": \"Monday\", \"start\": \"14:00\", \"end\": \"14:30\"}."
)


# ---------------------------------------------------------------------------
# Task rendering (shared by all conditions; whitelist of fields sent to the
# model -- expected_answer and evaluation_checklist are NEVER rendered)
# ---------------------------------------------------------------------------

_RENDER_FIELDS = ("task_id", "family", "horizon", "description", "initial_state", "goal")


def _render_value(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(_render_value(v) for v in value)
    if isinstance(value, dict):
        return "\n".join(f"  - {k}: {_render_value(v)}" for k, v in value.items())
    return str(value)


def render_task(task: dict) -> str:
    """Render a task manifest entry as the user-visible task block."""
    lines = [TASK_PREAMBLE, "", "TASK"]
    for field in _RENDER_FIELDS:
        if field in task:
            lines.append(f"{field}: {_render_value(task[field])}")
    lines.append("")
    lines.append(OUTPUT_FORMAT_INSTRUCTION)
    return "\n".join(lines)


def render_direct_prompt(task: dict) -> str:
    """Condition A (direct) and each sample of Condition E (spend-matched)."""
    return render_task(task) + "\n\n" + DIRECT_INSTRUCTION


def render_plan_prompt(task: dict) -> str:
    """Condition B (plan-then-act), call 1."""
    return render_task(task) + "\n\n" + PLANNING_INSTRUCTION


# Execution call 2 is messages + assistant plan reply + EXECUTION_INSTRUCTION.

# ---------------------------------------------------------------------------
# Freeze fingerprint
# ---------------------------------------------------------------------------

_TEMPLATE_ORDER = (
    TASK_PREAMBLE,
    OUTPUT_FORMAT_INSTRUCTION,
    DIRECT_INSTRUCTION,
    PLANNING_INSTRUCTION,
    EXECUTION_INSTRUCTION,
    CHECKER_INSTRUCTION,
    REPLAN_INSTRUCTION,
    DECOMPOSE_INSTRUCTION,
    EXECUTE_DECOMPOSED_INSTRUCTION,
    VERIFIER_RERANK_INSTRUCTION,
    PLAN_RETRY_INSTRUCTION,
    JSON_FORMAT_INSTRUCTION,
)


def templates_sha256() -> str:
    """Stable hash over the frozen template strings (freeze fingerprint)."""
    blob = PROMPT_VERSION.encode("utf-8") + b"\x00"
    blob += b"\x00".join(t.encode("utf-8") for t in _TEMPLATE_ORDER)
    return hashlib.sha256(blob).hexdigest()


if __name__ == "__main__":
    print(f"PROMPT_VERSION : {PROMPT_VERSION}")
    print(f"frozen_date    : {FROZEN_DATE}")
    print(f"templates_sha  : {templates_sha256()}")
