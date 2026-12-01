"""Replay conversational timing or run an offline blind A/B review.

重放接话时机，或进行离线回复 A/B 盲评。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .cases import DEFAULT_SUITE, load_suite
from .report import blind_markdown, review_markdown, timing_markdown, write_bundle
from .review import capture_template, load_capture, prepare_review, score_review


def main(argv: list[str] | None = None) -> int:
    """Run one offline stage / 执行一个离线阶段。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=DEFAULT_SUITE, help="frozen scenario file")
    sub = parser.add_subparsers(dest="stage", required=True)
    timing = sub.add_parser("timing", help="replay rules with fixed time, no model or host")
    export = sub.add_parser("export", help="export common reply inputs and a capture template")
    prepare = sub.add_parser("prepare", help="turn two captured outputs into a blind review packet")
    score = sub.add_parser("score", help="unblind submitted choices and report paired outcomes")
    for cmd in (timing, export, prepare, score):
        cmd.add_argument("--output-dir", type=Path, required=True, help="must not already exist")
    prepare.add_argument("--baseline", type=Path, required=True)
    prepare.add_argument("--target", type=Path, required=True)
    score.add_argument("--key", type=Path, required=True)
    score.add_argument("--ratings", type=Path, action="append", required=True, help="repeat for multiple reviewers")
    args = parser.parse_args(argv)
    try:
        suite = load_suite(args.suite)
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
            packet = prepare_review(suite, load_capture(args.baseline, suite), load_capture(args.target, suite))
            files = {"review-sheet.json": packet.sheet, "review.md": blind_markdown(packet.sheet),
                     "review-key.json": packet.key, "ratings-template.json": packet.template}
        else:
            report = score_review(suite, args.key, args.ratings)
            files = {"review-result.json": report, "review-result.md": review_markdown(report)}
        write_bundle(args.output_dir, files)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(args.output_dir.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
