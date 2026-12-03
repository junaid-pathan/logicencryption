"""
Small bit parallel simulator. Every wire holds one python int where bit i is the
wire's value for test vector i, so a thousand vectors cost about the same as one.
"""

import random

from lock import epic


def eval_gate(kind: str, values: list, mask: int) -> int:
    if kind in ('NOT', 'INV'):
        return values[0] ^ mask
    if kind in ('BUF', 'BUFF'):
        return values[0]

    result = values[0]
    for v in values[1:]:
        if kind in ('AND', 'NAND'):
            result &= v
        elif kind in ('OR', 'NOR'):
            result |= v
        elif kind in ('XOR', 'XNOR'):
            result ^= v
        else:
            raise ValueError(f"unsupported gate type {kind}")
    return result ^ mask if kind in ('NAND', 'NOR', 'XNOR') else result


"""
runs the circuit on `count` random vectors. key inputs are held at the given bits.
the same seed always produces the same vectors so two circuits can be compared
"""
def simulate(parsed: dict, key: dict | None = None, count: int = 1024, seed: int = 0) -> list:
    rng = random.Random(seed)
    mask = (1 << count) - 1
    key = key or {}

    env = {}
    for name in parsed['inputs']:
        if name in key:
            env[name] = mask if key[name] else 0
        else:
            env[name] = rng.getrandbits(count)

    for wire in epic.topological_order(parsed['gates'], parsed['inputs']):
        gate = parsed['gates'][wire]
        env[wire] = eval_gate(gate['type'], [env[i] for i in gate['inputs']], mask)

    return [env[o] for o in parsed['outputs']]
