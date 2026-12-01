"""Compatibility entry point; implementation lives in experiments."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from experiments.check_ollama import *
if __name__ == "__main__":
    sys.exit(main())
