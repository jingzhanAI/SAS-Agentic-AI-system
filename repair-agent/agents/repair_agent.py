"""Legacy script. Prefer python -m orchestrator."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from orchestrator.workflow import Workflow as RepairAgent, main

if __name__ == "__main__":
    main()
