"""
Builds [post synthesis locality, pre synthesis snapshot] pairs.
"""

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from lock import epic, lock_circuit
from locality import SIZES, encode, snapshot
from synth import resynthesize


"""
one sample per key input:
    x       : dict  locality size -> feature matrix
    types   : pre synthesis gate type ids (N x 3)
    links   : pre synthesis links (N x 6)
    changed : did synthesis alter the snapshot
    copy_*  : the post synthesis snapshot, used when we decide to leave it alone
"""
def collect(pre: dict, post: dict, pins: list) -> dict:
    pre_fan = epic.build_fanout(pre['gates'])
    post_fan = epic.build_fanout(post['gates'])
    rows = {k: [] for k in ('types', 'links', 'changed', 'copy_types', 'copy_links')}
    x = {size: [] for size in SIZES}

    for pin in pins:
        types, links = snapshot(pre, pin, pre_fan)
        seen_types, seen_links = snapshot(post, pin, post_fan)
        for size in SIZES:
            x[size].append(encode(post['gates'], post_fan, pin, size))
        rows['types'].append(types)
        rows['links'].append(links)
        rows['copy_types'].append(seen_types)
        rows['copy_links'].append(seen_links)
        rows['changed'].append(not (np.array_equal(types, seen_types)
                                    and np.array_equal(links, seen_links)))

    data = {k: np.array(v) for k, v in rows.items()}
    data['x'] = {size: np.array(v) for size, v in x.items()}
    return data


def merge(parts: list) -> dict:
    data = {k: np.concatenate([p[k] for p in parts]) for k in parts[0] if k != 'x'}
    data['x'] = {s: np.concatenate([p['x'][s] for p in parts]) for s in SIZES}
    return data


"""
pseudo self referencing: the attacker only has the locked netlist, so treat it as if
it were the original, lock it again with keys we know, synthesize, and learn from that.
rounds run in parallel because a real synthesis tool takes seconds per call
"""
def self_reference(target: dict, samples: int, key_bits: int, seed: int = 0,
                   synth=resynthesize) -> dict:
    def one_round(round_no):
        relocked, key = lock_circuit(target, key_bits, seed=seed + round_no)
        return collect(relocked, synth(relocked), list(key))

    with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
        return merge(list(pool.map(one_round, range(-(-samples // key_bits)))))
