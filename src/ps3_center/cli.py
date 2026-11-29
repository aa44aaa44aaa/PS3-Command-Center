"""CLI entry point for installed package (`ps3-command-center`)."""

from __future__ import annotations

import argparse

from ps3_center.ui.app import PS3CommandCenterApp


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="PS3 Command Center PRO — webMAN MOD Edition")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Launch with realistic mock PS3 telemetry, queue, PKGs, and game library.",
    )
    args = parser.parse_args(argv)
    app = PS3CommandCenterApp(demo_mode=args.demo)
    app.mainloop()


if __name__ == "__main__":
    main()
