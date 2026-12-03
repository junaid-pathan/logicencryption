"""
Pytest tests for SAIL.

How to run (from ml/sail):
    python -m pytest -q test_sail.py
"""

from pathlib import Path

import pytest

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
