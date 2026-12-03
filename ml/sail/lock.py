"""
XOR locking the way the SAIL paper describes it.

key bit 0 -> XOR key gate
key bit 1 -> XOR key gate followed by an inverter

epic.py picks XOR or XNOR directly, which would hand the key to the attacker
before any synthesis, so SAIL gets its own locker here. The .bench parsing and
ordering helpers are still reused from epic.py.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "epic"))
import epic
