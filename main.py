"""Main entry point for PS3 Command Center PRO."""

from __future__ import annotations

import argparse
import os
import sys

# Ensure `src/` is importable when running directly from repository root
_SRC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
if os.path.isdir(_SRC_DIR) and _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from ps3_center.ui.app import PS3CommandCenterApp  # noqa: E402


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PS3 Command Center PRO — webMAN MOD Edition")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Launch with realistic mock PS3 telemetry, queue, PKGs, and game library (no console needed).",
    )
    args = parser.parse_args(argv)
    app = PS3CommandCenterApp(demo_mode=args.demo)
    app.mainloop()


if __name__ == "__main__":
    main()
