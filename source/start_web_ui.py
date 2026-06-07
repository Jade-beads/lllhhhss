# -*- coding: utf-8 -*-
"""Standalone launcher for the local Web UI.

The desensitized source package can leave the automation entrypoint broken, so
this script starts only the control-plane UI and its local JSON endpoints.
"""
from __future__ import annotations

import argparse
import logging

from web_ui import run_web_ui


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the local Web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    run_web_ui(host=args.host, port=args.port, open_browser=args.open_browser)


if __name__ == "__main__":
    main()
