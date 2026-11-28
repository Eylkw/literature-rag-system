#!/usr/bin/env python3
"""Run PageIndex regression evaluation without starting the HTTP server."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app import DEFAULT_UPLOAD_DIR, DEFAULT_WORKSPACE, _build_acceptance_report, create_app  # noqa: E402


def parse_args():
    parser = argparse.ArgumentParser(description="Run PageIndex fixed-sample and manual Research regression checks.")
    parser.add_argument("--workspace", default=str(DEFAULT_WORKSPACE), help="Workspace directory containing PageIndex JSON indexes.")
    parser.add_argument("--uploads", default=str(DEFAULT_UPLOAD_DIR), help="Upload directory used to initialize the app context.")
    parser.add_argument("--sample-size", type=int, default=20, help="Fixed-sample acceptance size, 1-50.")
    parser.add_argument("--output", default="", help="Output JSON path. Defaults to workspace/_regression_evaluation_report.json.")
    return parser.parse_args()


def main():
    args = parse_args()
    workspace = Path(args.workspace).resolve()
    uploads = Path(args.uploads).resolve()
    sample_size = max(1, min(int(args.sample_size or 20), 50))

    create_app(workspace=workspace, upload_dir=uploads, start_worker=False)
    report = _build_acceptance_report(workspace, sample_size)
    output = Path(args.output).resolve() if args.output else workspace / "_regression_evaluation_report.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    manual = report.get("manual_research_evaluation") or {}
    summary = {
        "status": report.get("status"),
        "status_label": report.get("status_label"),
        "acceptance_id": report.get("acceptance_id"),
        "case_count": report.get("case_count"),
        "passed_cases": report.get("passed_cases"),
        "failed_cases": report.get("failed_cases"),
        "pass_rate": report.get("pass_rate"),
        "manual_status": manual.get("status"),
        "manual_passed_cases": manual.get("passed_cases"),
        "manual_failed_cases": manual.get("failed_cases"),
        "output": str(output),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    failed = report.get("status") == "failed" or manual.get("status") == "failed"
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
