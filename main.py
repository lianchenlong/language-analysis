import os
import sys
from pathlib import Path

# All inference loads local files. Only the explicit model/download jobs use HTTP.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("PYTHONUTF8", "1")

if __name__ == "__main__":
    if "--worker" in sys.argv:
        from ptecoach.worker import main
        main()
    else:
        from ptecoach.ui import run
        run()
