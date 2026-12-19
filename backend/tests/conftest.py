import os

# Prediction monitoring (app/core/monitoring.py) writes to a local, shared
# log file - tests must never depend on, or pollute, that shared state.
os.environ.setdefault("CG_DISABLE_MONITORING", "1")
