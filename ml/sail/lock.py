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


"""
picks random gate outputs to lock and puts a key gate on each one. primary outputs and
flip flops are left alone. numbering starts after any key inputs already in the circuit
so an already locked netlist can be locked a second time (needed for self referencing)

Returns:
    locked circuit dict
    key : dict  key input name -> correct bit
"""
def lock_circuit(parsed: dict, key_bits: int, seed: int = 0):
    rng = random.Random(seed)
    gates = {w: {'type': g['type'], 'inputs': list(g['inputs'])}
             for w, g in parsed['gates'].items()}
    outputs = set(parsed['outputs'])

    candidates = [w for w, g in gates.items()
                  if w not in outputs and g['type'] != 'DFF'
                  and not any(i.startswith('keyinput') for i in g['inputs'])]
    if len(candidates) < key_bits:
        raise ValueError(f"only {len(candidates)} lockable wires for {key_bits} key bits")

    start = sum(i.startswith('keyinput') for i in parsed['inputs'])
    inputs = list(parsed['inputs'])
    key = {}

    for n, wire in enumerate(rng.sample(candidates, key_bits)):
        pin = f'keyinput{start + n}'
        bit = rng.getrandbits(1)
        shadow = f'{wire}_s{start + n}'
        gates[shadow] = gates[wire]

        if bit == 0:
            gates[wire] = {'type': 'XOR', 'inputs': [shadow, pin]}
        else:
            middle = f'{wire}_x{start + n}'
            gates[middle] = {'type': 'XOR', 'inputs': [shadow, pin]}
            gates[wire] = {'type': 'NOT', 'inputs': [middle]}

        inputs.append(pin)
        key[pin] = bit

    locked = {'inputs': inputs, 'outputs': list(parsed['outputs']),
              'gates': gates, 'comments': list(parsed['comments'])}
    return locked, key
