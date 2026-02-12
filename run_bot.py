"""Run Discord bot only."""

import os

os.environ["APP_RUN_MODE"] = "bot"

from main import main


if __name__ == "__main__":
    main()
