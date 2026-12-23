"""One-command local demo console (Phase 16).

    .venv/bin/python -m complianceguard.app.console   # opens http://localhost:8501
    .venv/bin/python -m complianceguard.app.console --port 8600

Runs the Streamlit UI against an in-process app with a fresh in-memory store: no API server, no
`.env`, and no model calls (scripted and replayed agents only). Stop it with Ctrl+C.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

UI = Path(__file__).with_name("ui.py")


def command(port: int) -> list[str]:
    return [sys.executable, "-m", "streamlit", "run", str(UI), "--server.port", str(port),
            "--server.headless", "false", "--browser.gatherUsageStats", "false"]  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args(argv)
    os.environ["CG_UI_INPROCESS"] = "1"
    os.execv(sys.executable, command(args.port))  # noqa: S606  # nosec B606 - fixed argv, no shell


if __name__ == "__main__":
    main()
