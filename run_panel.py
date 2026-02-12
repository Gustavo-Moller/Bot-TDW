"""Run web panel only."""

import os

os.environ["APP_RUN_MODE"] = "panel"

from main import main


if __name__ == "__main__":
    main()
