"""
Real functional-correctness checking for sequential (DFF-containing) locked
circuits, using unroll.py to turn both the original and locked circuit into
purely combinational circuits over a fixed number of cycles, then comparing.

This is what replaces the "n/a (sequential)" placeholder in each tool's
results CSV -- see run_epic_benchmarks.py / run_ttlock_benchmarks.py.

Only works with tools whose own .bench parser keeps DFF gates as-is
(epic.py, ttlock.py). sarlock.py/antisat.py explicitly whitelist gate
types and silently drop DFF lines, so a "locked" sequential circuit from
those tools would already be structurally broken before this ever runs.

Key insight this module has to get right: a key input (e.g. "keyinput0")
represents one physical register bit that's the same for the whole
attack/operation window, not something that changes every clock cycle.
Unroller duplicates every primary input once per cycle (keyinput0_c0,
keyinput0_c1, ...) -- this module pins all of a key bit's per-cycle copies
to the same value, rather than letting them vary independently like real
per-cycle circuit inputs do.
"""

import random
import re
from itertools import product
from pathlib import Path
from typing import Dict

import unroll as u

KEY_PIN_RE = re.compile(r"^(keyinput\d+)_c\d+$")


def _gen_vectors(free_inputs, max_random=200, seed=0):
    names = sorted(free_inputs)
    n = len(names)
    if n == 0:
        return [{}]
    if 2 ** n <= max_random:
        return [dict(zip(names, bits)) for bits in product([0, 1], repeat=n)]
    rng = random.Random(seed)
    return [{name: rng.randint(0, 1) for name in names} for _ in range(max_random)]


def check_sequential_correctness(original_path: str, locked_path: str,
                                  correct_key: Dict[str, int], cycles: int = 3,
                                  max_random: int = 200, seed: int = 0) -> dict:
    """Returns a dict with correct_key_pass, wrong_key_mismatches,
    wrong_key_sample_total, wrong_key_corruption_rate -- same shape the
    combinational branch of each runner already produces."""

    orig = u.BenchmarkParser.parse_bench(original_path)
    locked = u.BenchmarkParser.parse_bench(locked_path)

    orig_unroller = u.Unroller(orig)
    orig_u = orig_unroller.unroll(cycles)
    locked_unroller = u.Unroller(locked)
    locked_u = locked_unroller.unroll(cycles)

    orig_reset_pins = {f"{q}_c0" for q in orig_unroller.dff_gates}
    locked_reset_pins = {f"{q}_c0" for q in locked_unroller.dff_gates}

    locked_key_pins_by_index: Dict[str, list] = {}
    for w in locked_u.primary_inputs:
        m = KEY_PIN_RE.match(w)
        if m:
            locked_key_pins_by_index.setdefault(m.group(1), []).append(w)

    orig_free_inputs = {w for w in orig_u.primary_inputs if w not in orig_reset_pins}
    locked_free_inputs = {
        w for w in locked_u.primary_inputs
        if w not in locked_reset_pins and not KEY_PIN_RE.match(w)
    }

    missing_in_locked = orig_free_inputs - locked_free_inputs
    if missing_in_locked:
        raise ValueError(
            "Locked circuit is missing primary circuit inputs present in "
            f"the original: {missing_in_locked}"
        )
    # locked-only extras are fine and expected -- e.g. ttlock.py pads with
    # synthetic "ttlock_pi_N" inputs when a circuit doesn't have enough real
    # primary inputs to fill its cone. They get their own random values fed
    # only into the locked circuit below.
    extra_locked_only_inputs = locked_free_inputs - orig_free_inputs

    po_names = orig_u.primary_outputs
    if set(po_names) != set(locked_u.primary_outputs):
        raise ValueError(
            "Original and locked circuits disagree on primary output wires "
            "after unrolling -- this checker assumes locking preserves "
            "output names (true for epic.py/ttlock.py, not for schemes "
            "that rename a target output like sarlock.py/antisat.py)."
        )

    vectors = _gen_vectors(orig_free_inputs, max_random=max_random, seed=seed)
    extra_vectors = _gen_vectors(extra_locked_only_inputs, max_random=max_random, seed=seed + 1)
    # pad/cycle extra_vectors to match len(vectors) in case sizes differ
    # (e.g. one side was small enough to be exhaustive, the other wasn't)
    if extra_locked_only_inputs and len(extra_vectors) != len(vectors):
        extra_vectors = [extra_vectors[i % len(extra_vectors)] for i in range(len(vectors))]

    def locked_inputs_for(vec, key_values, extra_vec):
        locked_in = dict(vec)
        locked_in.update(extra_vec)
        for p in locked_reset_pins:
            locked_in[p] = 0
        for key_name, bit in key_values.items():
            for pin in locked_key_pins_by_index.get(key_name, []):
                locked_in[pin] = bit
        return locked_in

    def orig_inputs_for(vec):
        orig_in = dict(vec)
        for p in orig_reset_pins:
            orig_in[p] = 0
        return orig_in

    correct_pass = True
    for vec, extra_vec in zip(vectors, extra_vectors or [{}] * len(vectors)):
        orig_out = orig_u.evaluate(orig_inputs_for(vec), {})
        locked_out = locked_u.evaluate(locked_inputs_for(vec, correct_key, extra_vec), {})
        if {n: orig_out[n] for n in po_names} != {n: locked_out[n] for n in po_names}:
            correct_pass = False
            break

    wrong_key = dict(correct_key)
    first_key_name = sorted(wrong_key.keys())[0]
    wrong_key[first_key_name] ^= 1

    mismatches = 0
    for vec, extra_vec in zip(vectors, extra_vectors or [{}] * len(vectors)):
        orig_out = orig_u.evaluate(orig_inputs_for(vec), {})
        locked_out = locked_u.evaluate(locked_inputs_for(vec, wrong_key, extra_vec), {})
        if {n: orig_out[n] for n in po_names} != {n: locked_out[n] for n in po_names}:
            mismatches += 1

    return {
        "correct_key_pass": "Yes" if correct_pass else "No",
        "wrong_key_mismatches": mismatches,
        "wrong_key_sample_total": len(vectors),
        "wrong_key_corruption_rate": f"{mismatches / len(vectors):.2%}" if vectors else "n/a",
        "cycles": cycles,
    }
