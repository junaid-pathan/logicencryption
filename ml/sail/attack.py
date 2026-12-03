"""
Scoring and key guessing on top of recovered snapshots.
"""

import numpy as np

from locality import GATE_TYPES, SNAPSHOT

# position of the "gate 0 drives gate 1" entry in the off diagonal link vector
LINK_0_TO_1 = 0


"""
R metric from eqn. 1: full credit for no wrong gates, 0.66 for one, 0.33 for two.
complete = every gate type and every link right
"""
def score(types: np.ndarray, links: np.ndarray, data: dict) -> dict:
    gate_errors = (types != data['types']).sum(axis=1)
    link_errors = (links != data['links']).sum(axis=1)
    weights = np.array([1.0, 0.66, 0.33] + [0.0] * (SNAPSHOT - 2))
    return {
        'complete': float(np.mean((gate_errors == 0) & (link_errors == 0))),
        'r_metric': float(weights[gate_errors].mean()),
    }


"""
a key gate followed by an inverter means bit 1, a lone XOR means bit 0.
can be fooled when the original circuit already had an inverter right there
"""
def guess_key(types: np.ndarray, links: np.ndarray) -> np.ndarray:
    inverted = (types[:, 1] == GATE_TYPES.index('NOT')) & (links[:, LINK_0_TO_1] == 1)
    return inverted.astype(int)


"""no learning at all: read XNOR as 1 straight off the synthesized netlist"""
def naive_key(data: dict) -> np.ndarray:
    return (data['copy_types'][:, 0] == GATE_TYPES.index('XNOR')).astype(int)
