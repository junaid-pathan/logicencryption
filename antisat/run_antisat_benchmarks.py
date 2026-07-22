"""
Automated Anti-SAT benchmark runner.

Loops through .bench files (reusing the shared benchmarks/ directory),
locks each one with a baseline Anti-SAT block (antisat.AntiSAT) across a
matrix of block sizes and seeds, writes the locked circuits and key files,
verifies correct-key transparency, measures the wrong-key corruption count
(expected: exactly 1 pattern, per the paper's p=1 property), and appends a
row of metrics to results/antisat_results.csv.

antisat.py itself is not modified by this script -- it only calls its
public API.

Usage:
    python run_antisat_benchmarks.py
    python run_antisat_benchmarks.py --families iscas85 --block-sizes 4 8 --seeds 1 2 3
"""

import argparse
import csv
import time
from itertools import product
from pathlib import Path

import antisat as a

HERE = Path(__file__).resolve().parent
BENCH_DIR = HERE.parent / "benchmarks"
LOCKED_DIR = HERE / "locked_outputs"
KEYS_DIR = HERE / "keys"
RESULTS_DIR = HERE / "results"
RESULTS_CSV = RESULTS_DIR / "antisat_results.csv"

FIELDNAMES = [
    "benchmark", "family", "num_inputs", "num_outputs",
    "original_gates", "block_size", "seed", "target_output",
    "locked_gates", "overhead", "correct_key_pass",
    "wrong_key_mismatches", "wrong_key_sample_total",
    "wrong_key_corruption_rate_of_sample", "runtime_sec", "status", "error",
]

# antisat.py has no DFF support at all, so only combinational (iscas85)
# circuits are in scope here -- same limitation as sarlock.py.
DEFAULT_BLOCK_SIZES = {
    "iscas85": [4, 8, 16],
}


def gen_input_vectors(inputs, max_random=1000, seed=0):
    n = len(inputs)
    if n == 0:
        return []
    if 2 ** n <= max_random:
        return [dict(zip(inputs, bits)) for bits in product([0, 1], repeat=n)]
    import random
    rng = random.Random(seed)
    return [{name: rng.randint(0, 1) for name in inputs} for _ in range(max_random)]


def outputs_match(orig_circuit, orig_out, locked_circuit, locked_out) -> bool:
    """Compare by position, not dict key -- AntiSAT renames the target
    primary output (e.g. 'out1' -> 'out1_antisat')."""
    orig_vals = [orig_out[name] for name in orig_circuit.primary_outputs]
    locked_vals = [locked_out[name] for name in locked_circuit.primary_outputs]
    return orig_vals == locked_vals


def run_one(bench_path: Path, family: str, block_size: int, seed: int,
            locked_out_dir: Path, keys_dir: Path, max_random: int):
    row = {
        "benchmark": bench_path.stem,
        "family": family,
        "block_size": block_size,
        "seed": seed,
        "status": "ok",
        "error": "",
    }
    t0 = time.time()
    try:
        circ_orig = a.BenchmarkParser.parse_bench(str(bench_path))
        row["num_inputs"] = len(circ_orig.primary_inputs)
        row["num_outputs"] = len(circ_orig.primary_outputs)
        row["original_gates"] = len(circ_orig.gates)

        circ_for_lock = a.BenchmarkParser.parse_bench(str(bench_path))
        locker = a.AntiSAT(circ_for_lock, block_input_size=block_size)
        locked = locker.lock(seed=seed)

        row["target_output"] = locker.target_output
        row["locked_gates"] = len(locked.gates)
        row["overhead"] = row["locked_gates"] - row["original_gates"]

        out_path = locked_out_dir / f"{bench_path.stem}_n{block_size}_s{seed}_locked.bench"
        a.BenchmarkParser.write_bench(locked, str(out_path))
        key_path = keys_dir / f"{bench_path.stem}_n{block_size}_s{seed}.key"
        locker.write_key(str(key_path))

        vectors = gen_input_vectors(circ_orig.primary_inputs, max_random=max_random, seed=seed)

        correct_pass = True
        for vec in vectors:
            orig_out = circ_orig.evaluate(vec, {})
            locked_out = locked.evaluate(vec, locker.correct_key)
            if not outputs_match(circ_orig, orig_out, locked, locked_out):
                correct_pass = False
                break
        row["correct_key_pass"] = "Yes" if correct_pass else "No"

        wrong_key = dict(locker.correct_key)
        first_key_name = sorted(wrong_key.keys())[0]
        wrong_key[first_key_name] ^= 1

        mismatches = 0
        for vec in vectors:
            orig_out = circ_orig.evaluate(vec, {})
            locked_out = locked.evaluate(vec, wrong_key)
            if not outputs_match(circ_orig, orig_out, locked, locked_out):
                mismatches += 1
        row["wrong_key_mismatches"] = mismatches
        row["wrong_key_sample_total"] = len(vectors)
        row["wrong_key_corruption_rate_of_sample"] = (
            f"{mismatches / len(vectors):.4%}" if vectors else "n/a"
        )
    except Exception as e:
        row["status"] = "error"
        row["error"] = str(e)
        for k in FIELDNAMES:
            row.setdefault(k, "")

    row["runtime_sec"] = f"{time.time() - t0:.3f}"
    return row


def main():
    ap = argparse.ArgumentParser(description="Run Anti-SAT across benchmark families.")
    ap.add_argument("--families", nargs="+", default=["iscas85"])
    ap.add_argument("--block-sizes", nargs="+", type=int, default=None)
    ap.add_argument("--seeds", nargs="+", type=int, default=[1, 2, 3])
    ap.add_argument("--random-vectors", type=int, default=1000)
    args = ap.parse_args()

    RESULTS_DIR.mkdir(exist_ok=True)
    KEYS_DIR.mkdir(exist_ok=True)
    rows = []

    for family in args.families:
        family_dir = BENCH_DIR / family
        locked_out_dir = LOCKED_DIR / family
        locked_out_dir.mkdir(parents=True, exist_ok=True)
        if not family_dir.exists():
            print(f"[skip] {family_dir} does not exist")
            continue

        bench_files = sorted(family_dir.glob("*.bench"))
        if not bench_files:
            print(f"[skip] no .bench files found in {family_dir}")
            continue

        block_size_options = args.block_sizes or DEFAULT_BLOCK_SIZES.get(family, [8, 16])

        for bench_path in bench_files:
            for block_size in block_size_options:
                for seed in args.seeds:
                    print(f"[run] {family}/{bench_path.name} block_size={block_size} seed={seed}")
                    row = run_one(bench_path, family, block_size, seed,
                                  locked_out_dir, KEYS_DIR, args.random_vectors)
                    rows.append(row)
                    if row["status"] == "error":
                        print(f"       ERROR: {row['error']}")

    write_header = not RESULTS_CSV.exists()
    with open(RESULTS_CSV, "a", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        if write_header:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in FIELDNAMES})

    print(f"\nWrote {len(rows)} rows to {RESULTS_CSV}")


if __name__ == "__main__":
    main()
