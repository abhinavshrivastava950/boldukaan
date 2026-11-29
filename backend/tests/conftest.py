import sys
from pathlib import Path

# Let `pytest` work from the repo root as well as from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
