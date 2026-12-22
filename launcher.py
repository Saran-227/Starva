#!/usr/bin/env python3
"""STARVA Terminal Controller Launcher.

Usage:
    python launcher.py start   - Start STARVA as a background process
    python launcher.py stop    - Stop the running STARVA process
    python launcher.py status  - Check current status and diagnostics
    python launcher.py run     - Run interactively in the current terminal (text mode)
    python launcher.py voice   - Run interactively in offline voice mode
"""

import sys
from pathlib import Path

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from starva.cli import main

if __name__ == "__main__":
    sys.exit(main())

