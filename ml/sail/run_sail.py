"""
Runs SAIL on ISCAS'85 circuits and writes one csv row per circuit.

    python run_sail.py
    python run_sail.py --synth yosys
    python run_sail.py --circuits c880 --samples 2000

For every circuit: lock + synthesize a target, train only on the target netlist
(pseudo self referencing), then score the attack on the target's own key gates.
The original netlist and real key are used for scoring and nothing else.
"""

import argparse
import csv
import time
from pathlib import Path

import numpy as np

import yosys_synth
from attack import guess_key, naive_key, score
from dataset import collect, merge, self_reference
from lock import epic, lock_circuit
from models import ChangePredictor, ReconstructionEnsemble, boost
from synth import resynthesize

SYNTH = {"toy": resynthesize, "yosys": yosys_synth.resynthesize}

HERE = Path(__file__).resolve().parent
BENCH_DIR = HERE.parents[1] / "benchmarks" / "iscas85"

# key sizes the paper uses per circuit
KEY_BITS = {"c1355": 8, "c1908": 8, "c2670": 8, "c3540": 32,
            "c5315": 64, "c6288": 64, "c7552": 64}


def run_circuit(name: str, samples: int, targets: int, seed: int, max_iter: int = 150,
                synth_name: str = "toy") -> dict:
    start = time.time()
    original = epic.parse_bench(str(BENCH_DIR / f"{name}.bench"))
    bits = KEY_BITS.get(name, 8)
    synth = SYNTH[synth_name]
    if synth_name == "yosys":
        # lock a netlist that has already been through the tool, like a real flow
        original = synth(original)

    train_parts, tests, truth = [], [], []
    per_target = -(-samples // targets)
    for t in range(targets):
        locked, key = lock_circuit(original, bits, seed=seed + t)
        target = synth(locked)

        # a fresh model per target, trained only on that target
        train_parts.append(self_reference(target, per_target, bits, seed=seed + 1000 * (t + 1),
                                          synth=synth))
        tests.append(collect(locked, target, list(key)))
        truth.append(np.array(list(key.values())))

    results = []
    for train, test in zip(train_parts, tests):
        changed = ChangePredictor(seed=seed).fit(train).predict(test)
        types, links = ReconstructionEnsemble(seed=seed, max_iter=max_iter).fit(train).predict(test)
        results.append((changed, types, links, *boost(changed, types, links, test)))

    test = merge(tests)
    key = np.concatenate(truth)
    changed, types, links, b_types, b_links = (np.concatenate(c) for c in zip(*results))

    plain = score(types, links, test)
    boosted = score(b_types, b_links, test)
    copy = score(test['copy_types'], test['copy_links'], test)
    return {
        "benchmark": name,
        "synth": synth_name,
        "key_bits": bits,
        "targets": targets,
        "train_samples_per_target": len(train_parts[0]['changed']),
        "test_localities": len(key),
        "changed_fraction": round(float(test['changed'].mean()), 4),
        "cpm_accuracy": round(float((changed == test['changed']).mean()), 4),
        "copy_complete": round(copy['complete'], 4),
        "rm_complete": round(plain['complete'], 4),
        "rm_r_metric": round(plain['r_metric'], 4),
        "boosted_complete": round(boosted['complete'], 4),
        "boosted_r_metric": round(boosted['r_metric'], 4),
        "sail_key_accuracy": round(float((guess_key(b_types, b_links) == key).mean()), 4),
        "naive_key_accuracy": round(float((naive_key(test) == key).mean()), 4),
        "runtime_sec": round(time.time() - start, 1),
    }


def main():
    ap = argparse.ArgumentParser(description="Run the SAIL attack on ISCAS'85.")
    ap.add_argument("--circuits", nargs="+", default=list(KEY_BITS))
    ap.add_argument("--samples", type=int, default=1600,
                    help="training localities per target")
    ap.add_argument("--targets", type=int, default=4,
                    help="independently locked targets per circuit")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--synth", choices=list(SYNTH), default="toy")
    ap.add_argument("--output", default=None)
    args = ap.parse_args()
    if args.output is None:
        suffix = "" if args.synth == "toy" else f"_{args.synth}"
        args.output = str(HERE / "results" / f"sail_results{suffix}.csv")

    rows = []
    for name in args.circuits:
        print(f"[run] {name}", flush=True)
        rows.append(run_circuit(name, args.samples * args.targets, args.targets, args.seed,
                                synth_name=args.synth))
        print("      ", rows[-1], flush=True)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
