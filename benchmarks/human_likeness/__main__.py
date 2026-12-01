"""Replay conversational timing, run a blind version comparison or compare with human replies.

重放接话时机，盲评新旧版本，或与真人回复做对照。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .capture import capture_template, human_capture_template, load_capture, load_human_capture
from .cases import DEFAULT_SUITE, load_suite
from .human import human_inputs, human_suite
from .report import author_markdown, blind_markdown, review_markdown, timing_markdown, write_bundle
from .review import ReviewPacket, prepare_human_review, prepare_review, score_review


def _packet_files(packet: ReviewPacket) -> dict:
    return {"review-sheet.json": packet.sheet, "review.md": blind_markdown(packet.sheet),
            "review-key.json": packet.key, "ratings-template.json": packet.template}


def main(argv: list[str] | None = None) -> int:
    """Run one offline stage / 执行一个离线阶段。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE, help="frozen scenario file")
    sub = parser.add_subparsers(dest="stage", required=True)
    timing = sub.add_parser("timing", help="replay rules with fixed time, no model or host")
    export = sub.add_parser("export", help="export common reply inputs and a capture template")
    prepare = sub.add_parser("prepare", help="turn two captured outputs into a blind review packet")
    score = sub.add_parser("score", help="unblind submitted choices and report paired outcomes")
    human_export = sub.add_parser("human-export", help="export the 12 shared authoring prompts and capture templates")
    human_prepare = sub.add_parser("human-prepare", help="pair independent human replies with AI replies")
    human_score = sub.add_parser("human-score", help="report quality preference and human identification separately")
    for cmd in (timing, export, prepare, score, human_export, human_prepare, human_score):
        cmd.add_argument("--output-dir", type=Path, required=True, help="must not already exist")
    prepare.add_argument("--baseline", type=Path, required=True)
    prepare.add_argument("--target", type=Path, required=True)
    human_prepare.add_argument("--human", type=Path, required=True, help="independent human capture")
    human_prepare.add_argument("--ai", type=Path, required=True, help="AI capture on the same pilot set")
    for cmd in (score, human_score):
        cmd.add_argument("--key", type=Path, required=True)
        cmd.add_argument("--ratings", type=Path, action="append", required=True, help="repeat for multiple reviewers")
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.suite)
        human = args.stage.startswith("human-")
        if human:
            suite = human_suite(suite)
        if args.stage == "timing":
            from .timing import run_timing
            report = run_timing(suite)
            files = {"timing.json": report, "timing.md": timing_markdown(report)}
        elif args.stage == "export":
            files = {"reply-inputs.json": {
                "suite": suite.name, "suite_digest": suite.digest,
                "cases": [case.prompt_input() for case in suite.replies],
            }, "capture-template.json": capture_template(suite)}
        elif args.stage == "prepare":
            files = _packet_files(prepare_review(suite, load_capture(args.baseline, suite), load_capture(args.target, suite)))
        elif args.stage == "human-export":
            inputs = human_inputs(suite)
            files = {"reply-inputs.json": inputs, "human-author.md": author_markdown(inputs),
                     "human-capture-template.json": human_capture_template(suite),
                     "ai-capture-template.json": capture_template(suite)}
        elif args.stage == "human-prepare":
            files = _packet_files(prepare_human_review(suite, load_human_capture(args.human, suite),
                                                       load_capture(args.ai, suite)))
        else:
            report = score_review(suite, args.key, args.ratings, human=human)
            prefix = "human-result" if human else "review-result"
            files = {f"{prefix}.json": report, f"{prefix}.md": review_markdown(report)}
        write_bundle(args.output_dir, files)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
