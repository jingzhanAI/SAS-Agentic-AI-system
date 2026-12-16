"""Legacy command. Prefer python -m agents.diagnosis_agent."""
from agents.diagnosis_agent import diagnose, diagnose_jobs

if __name__ == "__main__":
    import runpy
    runpy.run_module("agents.diagnosis_agent", run_name="__main__")
