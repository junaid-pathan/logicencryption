"""
Turns the neighbourhood around a key gate into numbers.

Only gate types and connections are ever used. Wire names never reach the model,
since the locker's naming would give the answer away.
"""

import numpy as np

from lock import epic

GATE_TYPES = ['NONE', 'AND', 'NAND', 'OR', 'NOR', 'XOR', 'XNOR', 'NOT', 'BUFF']
SNAPSHOT = 3                      # gates we try to recover, same as the paper
SIZES = tuple(range(3, 11))       # input locality sizes used by the ensemble


"""
breadth first walk starting at the gate that reads the key input, looking both
forwards and backwards. returns up to `size` gate names, closest first
"""
def extract(gates: dict, fanout: dict, pin: str, size: int) -> list:
    def rank(w):
        return (gates[w]['type'], len(gates[w]['inputs']), len(fanout.get(w, [])), w)

    found = sorted(fanout[pin], key=rank)[:1]
    pos = 0
    while pos < len(found) and len(found) < size:
        wire = found[pos]
        forward = sorted(fanout.get(wire, []), key=rank)
        backward = sorted((i for i in gates[wire]['inputs'] if i in gates), key=rank)
        for near in forward + backward:
            if near not in found and len(found) < size:
                found.append(near)
        pos += 1
    return found


"""
returns (type ids, adjacency matrix), padded with NONE up to `size`.
links[i][j] = 1 means gate i drives gate j
"""
def describe(gates: dict, names: list, size: int):
    types = np.zeros(size, dtype=int)
    links = np.zeros((size, size), dtype=int)
    for i, wire in enumerate(names):
        types[i] = GATE_TYPES.index(gates[wire]['type'])
        for j, other in enumerate(names):
            if wire in gates[other]['inputs']:
                links[i, j] = 1
    return types, links


"""one-hot gate types, a "touches a key input" flag per gate, then the adjacency matrix"""
def encode(gates: dict, fanout: dict, pin: str, size: int) -> np.ndarray:
    names = extract(gates, fanout, pin, size)
    types, links = describe(gates, names, size)
    onehot = np.eye(len(GATE_TYPES))[types]
    keyed = np.zeros(size)
    for i, wire in enumerate(names):
        keyed[i] = any(x.startswith('keyinput') for x in gates[wire]['inputs'])
    return np.concatenate([onehot.ravel(), keyed, links.ravel()]).astype(np.float32)


"""the 3 gate snapshot as (types, off diagonal links)"""
def snapshot(parsed: dict, pin: str, fanout: dict | None = None):
    fanout = fanout or epic.build_fanout(parsed['gates'])
    names = extract(parsed['gates'], fanout, pin, SNAPSHOT)
    types, links = describe(parsed['gates'], names, SNAPSHOT)
    return types, links[~np.eye(SNAPSHOT, dtype=bool)]
