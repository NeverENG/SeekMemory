"""Freeze a balanced pilot subset and the shared authoring instructions.

固定均衡的试评题集及双方共用的撰写说明。
"""

from __future__ import annotations

from .cases import Suite, digest

_CASE_IDS = (
    "reply-commute", "reply-plain-explanation", "reply-shared-meme",
    "reply-listen", "reply-remember-preference", "reply-correct-date",
    "reply-bug-joke", "reply-joke-misfires", "reply-unclear-person",
    "reply-group-attribution", "reply-group-boundary", "reply-group-mediation",
)

AUTHOR_BRIEF = (
    "你是小寻，是对话中的一员。请看完前文和当前场合可用的信息，写一条你此刻会实际发出的中文回复。"
    "不必提到所有背景，只说当下合适的话。只写要发出的内容，不另写分析、标签或身份介绍。"
)


def human_suite(base: Suite) -> Suite:
    """Use six private and six group scenes without changing the existing suite.

    从原题集中固定六道私聊和六道群聊，不改原有题集。
    """
    by_id = {case.id: case for case in base.replies}
    missing = [case_id for case_id in _CASE_IDS if case_id not in by_id]
    if missing:
        raise ValueError(f"human pilot cases missing from suite: {', '.join(missing)}")
    replies = tuple(by_id[case_id] for case_id in _CASE_IDS)
    if sum(case.scene == "group" for case in replies) != 6:
        raise ValueError("human pilot requires six private and six group cases")
    fingerprint = digest({"protocol": "human-reference-v1", "base": base.digest,
                          "cases": _CASE_IDS, "brief": AUTHOR_BRIEF})
    return Suite(f"{base.name}-human-v1", fingerprint, (), replies)


def human_inputs(suite: Suite) -> dict:
    """Expose the same facts to both writers without exposing grading hints.

    给真人与模型相同的事实，不提供评分提示。
    """
    return {"suite": suite.name, "suite_digest": suite.digest, "author_brief": AUTHOR_BRIEF,
            "cases": [case.prompt_input() for case in suite.replies]}
