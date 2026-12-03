"""
Pytest tests for SAIL.

How to run (from ml/sail):
    python -m pytest -q test_sail.py
"""

from pathlib import Path

import numpy as np
import pytest

import yosys_synth
from attack import guess_key, score
from dataset import collect, self_reference
from locality import SIZES
from models import boost
from run_sail import run_circuit
from lock import epic, lock_circuit
from simulate import simulate
from synth import resynthesize

BENCH_DIR = Path(__file__).resolve().parents[2] / "benchmarks" / "iscas85"


def load(name):
    return epic.parse_bench(str(BENCH_DIR / f"{name}.bench"))


# ---- locking ----

@pytest.mark.parametrize("name", ["c432", "c880", "c1355"])
def test_correct_key_keeps_function(name):
    original = load(name)
    locked, key = lock_circuit(original, 16, seed=3)
    assert simulate(locked, key) == simulate(original)


def test_wrong_key_changes_function():
    original = load("c880")
    locked, key = lock_circuit(original, 16, seed=3)
    wrong = {pin: bit ^ 1 for pin, bit in key.items()}
    assert simulate(locked, wrong) != simulate(original)


def test_relocking_numbers_new_keys_after_old_ones():
    locked, first = lock_circuit(load("c880"), 8, seed=1)
    twice, second = lock_circuit(locked, 8, seed=2)
    assert not set(first) & set(second)
    assert simulate(twice, {**first, **second}) == simulate(load("c880"))


# ---- re-synthesis ----

@pytest.mark.parametrize("name", ["c432", "c499", "c880", "c1355", "c1908",
                                  "c2670", "c3540", "c5315", "c6288", "c7552"])
@pytest.mark.parametrize("seed", [1, 2])
def test_resynthesis_keeps_function(name, seed):
    locked, key = lock_circuit(load(name), 32, seed=seed)
    assert simulate(resynthesize(locked), key) == simulate(load(name))


def test_resynthesis_actually_changes_key_gates():
    locked, _ = lock_circuit(load("c880"), 32, seed=1)
    assert resynthesize(locked)["gates"] != locked["gates"]


# ---- localities and data ----

def test_features_ignore_wire_names():
    locked, key = lock_circuit(load("c880"), 8, seed=1)
    pins = list(key)

    # rename every internal wire, keeping relative order so tie breaks match
    names = {w: f"z{n:05d}" for n, w in enumerate(sorted(locked["gates"]))}
    renamed = {**locked,
               "outputs": [names.get(o, o) for o in locked["outputs"]],
               "gates": {names[w]: {"type": g["type"],
                                    "inputs": [names.get(i, i) for i in g["inputs"]]}
                         for w, g in locked["gates"].items()}}

    a = collect(locked, locked, pins)
    b = collect(renamed, renamed, pins)
    assert np.array_equal(a["x"][10], b["x"][10])


def test_unsynthesized_netlist_counts_as_unchanged():
    locked, key = lock_circuit(load("c880"), 8, seed=1)
    assert not collect(locked, locked, list(key))["changed"].any()


def test_key_rule_reads_most_unsynthesized_snapshots():
    locked, key = lock_circuit(load("c1908"), 64, seed=1)
    data = collect(locked, locked, list(key))
    guessed = guess_key(data["types"], data["links"])
    assert (guessed == np.array(list(key.values()))).mean() > 0.9


def test_self_reference_gives_requested_samples():
    locked, _ = lock_circuit(load("c880"), 8, seed=1)
    data = self_reference(resynthesize(locked), 40, 8, seed=5)
    assert len(data["changed"]) == 40
    assert set(data["x"]) == set(SIZES)


# ---- scoring and the full attack ----

def test_score_weights_gate_errors():
    data = {"types": np.zeros((3, 3), int), "links": np.zeros((3, 6), int)}
    guess = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0]])
    result = score(guess, data["links"], data)
    assert result["complete"] == pytest.approx(1 / 3)
    assert result["r_metric"] == pytest.approx((1 + 0.66 + 0.33) / 3)


def test_boost_keeps_post_snapshot_when_unchanged():
    data = {"copy_types": np.ones((2, 3), int), "copy_links": np.ones((2, 6), int)}
    types, links = boost(np.array([True, False]), np.zeros((2, 3), int),
                         np.zeros((2, 6), int), data)
    assert types.tolist() == [[0, 0, 0], [1, 1, 1]]
    assert links[0].sum() == 0 and links[1].sum() == 6


def test_attack_beats_copying_on_a_real_circuit():
    row = run_circuit("c1908", samples=600, targets=1, seed=1, max_iter=80)
    assert row["boosted_complete"] > row["copy_complete"]
    assert row["sail_key_accuracy"] > 0.6


# ---- yosys backend (skipped when yowasp-yosys is not installed) ----

@pytest.mark.parametrize("name", ["c432", "c1908", "c2670"])
def test_yosys_keeps_function(name):
    pytest.importorskip("yowasp_yosys")
    locked, key = lock_circuit(load(name), 8, seed=1)
    # c2670 also covers an output that yosys reduces to a constant
    assert simulate(yosys_synth.resynthesize(locked), key) == simulate(load(name))
