"""prompts_r7.py — R7 prompt additions (frozen with R7_PRESPEC v1.0, 2026-12-04).

Calendar arms A/B/C/D/V/T0 reuse prompts.py (prompts-v3) UNCHANGED, so R7 calendar
results are comparable with the earlier grid. This file adds only:
  * S5  : NATURAL PLAN's own 5-shot calendar prompt (verbatim from the vendored data)
  * Bb  : blind planner (calendar: busy times hidden; meeting: availability windows hidden)
  * Meeting Planning: benchmark 0-shot prompt + one fixed output-format line (needed
          because the official evaluator only parses the step format) + B/Bb templates.
Any wording change -> bump PROMPT_VERSION_R7 and add a dated deviation note.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import prompts  # noqa: E402  (frozen prompts-v3)

PROMPT_VERSION_R7 = "prompts-r7-v1-frozen-2026-12-04"

# ---------------------------------------------------------------- calendar: blind planner
BLIND_PLANNING_INSTRUCTION_CAL = (
    "The participants' busy times are hidden from you; another assistant will see them "
    "and execute your plan. Write a numbered plan of at most 150 words: list the "
    "constraints you can see, the order in which the executor should apply them, and how "
    "the executor should verify the chosen slot against every constraint. Do not propose "
    "any day or time slot."
)
BLIND_EXECUTION_INSTRUCTION = (
    "A planner who could NOT see the busy times wrote the plan below. Follow the plan, "
    "using the full task above, and give the final answer on a single 'SOLUTION:' line. "
    "Restate only the final answer on that line.\n\nPLAN:\n"
)

# ---------------------------------------------------------------- meeting planning
MEETING_FORMAT_INSTRUCTION = (
    "Write the plan after 'SOLUTION:' as sentences of exactly these forms, in order: "
    "'You start at <location> at <time>.' 'You travel to <location> in <N> minutes and "
    "arrive at <time>.' 'You wait until <time>.' 'You meet <name> for <N> minutes from "
    "<time> to <time>.' Use times like 9:00AM or 1:30PM."
)
PLANNING_INSTRUCTION_MEET = (
    "Before answering, write a numbered plan of at most 150 words: list the people, their "
    "locations, availability windows and minimum meeting times, the order in which you "
    "will consider meeting them, and how you will verify travel times and windows. Do not "
    "give the final answer yet."
)
EXECUTION_INSTRUCTION_MEET = (
    "Now follow your plan and give the final schedule. Your response should start with "
    "'SOLUTION:'. " + MEETING_FORMAT_INSTRUCTION
)
BLIND_PLANNING_INSTRUCTION_MEET = (
    "The friends' availability windows are hidden from you; another assistant will see "
    "them and execute your plan. Write a numbered plan of at most 150 words: list what you "
    "can see (locations, travel times, minimum meeting times), the order in which the "
    "executor should consider meeting people, and how the executor should verify travel "
    "times and windows. Do not propose any concrete schedule or times."
)
BLIND_EXECUTION_INSTRUCTION_MEET = (
    "A planner who could NOT see the availability windows wrote the plan below. Follow "
    "the plan, using the full task above, and give the final schedule. Your response "
    "should start with 'SOLUTION:'. " + MEETING_FORMAT_INSTRUCTION + "\n\nPLAN:\n"
)

_R7_TEMPLATES = (
    BLIND_PLANNING_INSTRUCTION_CAL, BLIND_EXECUTION_INSTRUCTION, MEETING_FORMAT_INSTRUCTION,
    PLANNING_INSTRUCTION_MEET, EXECUTION_INSTRUCTION_MEET, BLIND_PLANNING_INSTRUCTION_MEET,
    BLIND_EXECUTION_INSTRUCTION_MEET,
)


def templates_sha256() -> str:
    """Hash over R7 templates AND the reused prompts-v3 hash (one fingerprint)."""
    blob = (PROMPT_VERSION_R7 + "|" + prompts.templates_sha256()).encode() + b"\x00"
    blob += b"\x00".join(t.encode("utf-8") for t in _R7_TEMPLATES)
    return hashlib.sha256(blob).hexdigest()


# ---------------------------------------------------------------- blinding
_TIME_RANGE = re.compile(r"\d{1,2}:\d{2}\s*(?:to|-)\s*\d{1,2}:\d{2}")


def blind_calendar_description(desc: str) -> str:
    """Replace every schedule line that contains busy time ranges with
    '<Name>: busy times hidden.' Work hours, days, duration and stated
    preferences stay visible (they are constraints, not the answer)."""
    out = []
    for line in desc.split("\n"):
        if _TIME_RANGE.search(line) and "work hours" not in line:
            name = line.strip().split(" ")[0]
            out.append(f"{name}: busy times hidden.")
        else:
            out.append(line)
    return "\n".join(out)


_WINDOW = re.compile(r"from \d{1,2}:\d{2}\s*[AP]M to \d{1,2}:\d{2}\s*[AP]M")


def blind_meeting_prompt(p: str) -> str:
    return _WINDOW.sub("during a time window hidden from you", p)


# ---------------------------------------------------------------- renderers
def cal_blind_plan_prompt(task: dict) -> str:
    t = dict(task, description=blind_calendar_description(task["description"]))
    body = prompts.render_task(t).replace("\n\n" + prompts.OUTPUT_FORMAT_INSTRUCTION, "")  # planner gives no SOLUTION line
    return body + "\n\n" + BLIND_PLANNING_INSTRUCTION_CAL


def cal_blind_exec_prompt(task: dict, plan: str) -> str:
    return prompts.render_task(task) + "\n\n" + BLIND_EXECUTION_INSTRUCTION + plan


def meet_direct_prompt(task: dict) -> str:
    return task["prompt_0shot"].rstrip() + "\n" + MEETING_FORMAT_INSTRUCTION


def _meet_body(p: str) -> str:
    """Benchmark prompt without its closing 'Your response should start with' line."""
    return p.split("Your response should start with")[0].rstrip()


def meet_plan_prompt(task: dict) -> str:
    return _meet_body(task["prompt_0shot"]) + "\n\n" + PLANNING_INSTRUCTION_MEET


def meet_blind_plan_prompt(task: dict) -> str:
    return blind_meeting_prompt(_meet_body(task["prompt_0shot"])) + "\n\n" + BLIND_PLANNING_INSTRUCTION_MEET


def meet_blind_exec_prompt(task: dict, plan: str) -> str:
    return _meet_body(task["prompt_0shot"]) + "\n\n" + BLIND_EXECUTION_INSTRUCTION_MEET + plan


if __name__ == "__main__":
    print("PROMPT_VERSION_R7:", PROMPT_VERSION_R7)
    print("prompts-v3 sha   :", prompts.templates_sha256())
    print("r7 templates sha :", templates_sha256())
