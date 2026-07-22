"""
Runs the sld SAT-attack tool against locked circuits from all four locking
tools (epic, ttlock, sarlock, antisat).

sld rejects purely-numeric wire names (ISCAS'85 convention), so each
locked/original pair is sanitized into a throwaway temp directory right
before the attack -- benchmarks/ and every tool's locked_outputs/ are left
untouched.

sld runs inside a Docker container (ubuntu:22.04) since it's a Linux-only
statically-linked binary; this script drives `docker run` via subprocess
from the Windows host.

Usage:
    python run_sat_attack.py
    python run_sat_attack.py --tools epic --circuits c17 --time-limit 60
"""

import argparse
import csv
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sanitize_bench import sanitize_bench_file

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
BENCH_DIR = REPO_ROOT / "benchmarks"
RESULTS_DIR = HERE / "results"
LOGS_DIR = RESULTS_DIR / "logs"
RESULTS_CSV = RESULTS_DIR / "sat_attack_results.csv"

DOCKER_IMAGE = "ubuntu:22.04"

FIELDNAMES = [
    "tool", "circuit", "key_size", "seed", "time_limit_s", "elapsed_s",
    "exit_code", "timed_out", "recovered_key", "iterations", "cpu_time_s",
    "log_file", "status", "error",
]

# Each tool names its locked files a little differently. Pattern groups:
# (circuit, key_size, seed)
LOCKED_FILENAME_PATTERNS = {
    "epic": re.compile(r"^(?P<circuit>.+)_k(?P<key_size>\d+)_s(?P<seed>\d+)_locked\.bench$"),
    "ttlock": re.compile(r"^(?P<circuit>.+)_n(?P<key_size>\d+)_s(?P<seed>\d+)_locked\.bench$"),
    "sarlock": re.compile(r"^(?P<circuit>.+)_(?P<scheme>random|strong|sarlock|sarlock_sll)_n(?P<key_size>\d+)_s(?P<seed>\d+)_locked\.bench$"),
    "antisat": re.compile(r"^(?P<circuit>.+)_n(?P<key_size>\d+)_s(?P<seed>\d+)_locked\.bench$"),
}


def find_locked_files(tool: str, family: str, circuits, key_sizes, seeds):
    tool_dir = REPO_ROOT / tool / "locked_outputs" / family
    if not tool_dir.exists():
        return []

    pattern = LOCKED_FILENAME_PATTERNS[tool]
    matches = []
    for path in sorted(tool_dir.glob("*.bench")):
        m = pattern.match(path.name)
        if not m:
            continue
        groups = m.groupdict()
        circuit = groups["circuit"]
        key_size = int(groups["key_size"])
        seed = int(groups["seed"])
        if circuits and circuit not in circuits:
            continue
        if key_sizes and key_size not in key_sizes:
            continue
        if seeds and seed not in seeds:
            continue
        matches.append({
            "path": path,
            "circuit": circuit,
            "key_size": key_size,
            "seed": seed,
            "scheme": groups.get("scheme", ""),
        })
    return matches


def run_sld(locked_path: Path, original_path: Path, time_limit: int, log_path: Path):
    """Sanitizes both files into a temp dir, runs sld via Docker, returns a result dict."""
    with tempfile.TemporaryDirectory(dir=REPO_ROOT) as tmp:
        tmp_path = Path(tmp)
        san_locked = tmp_path / "locked.bench"
        san_original = tmp_path / "original.bench"
        sanitize_bench_file(str(locked_path), str(san_locked))
        sanitize_bench_file(str(original_path), str(san_original))

        rel_locked = san_locked.relative_to(REPO_ROOT).as_posix()
        rel_original = san_original.relative_to(REPO_ROOT).as_posix()

        cmd = [
            "docker", "run", "--rm",
            "-v", f"{REPO_ROOT}:/work",
            "-w", "/work",
            DOCKER_IMAGE,
            "./sld", "-c", str(time_limit),
            rel_locked, rel_original,
        ]

        t0 = time.time()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                   timeout=time_limit + 60)
            elapsed = time.time() - t0
            output = proc.stdout + proc.stderr
            exit_code = proc.returncode
            timed_out = False
        except subprocess.TimeoutExpired as e:
            elapsed = time.time() - t0
            output = (e.stdout or "") + (e.stderr or "")
            exit_code = None
            timed_out = True

    log_path.write_text(output)

    key_match = re.search(r"key=([01]+)", output)
    iter_match = re.search(r"iteration=(\d+)", output)
    cpu_match = re.search(r"cpu_time=([\d.]+)", output)

    return {
        "elapsed_s": f"{elapsed:.3f}",
        "exit_code": exit_code if exit_code is not None else "",
        "timed_out": timed_out,
        "recovered_key": key_match.group(1) if key_match else "",
        "iterations": iter_match.group(1) if iter_match else "",
        "cpu_time_s": cpu_match.group(1) if cpu_match else "",
    }


def main():
    ap = argparse.ArgumentParser(description="Run sld SAT attack against locked circuits.")
    ap.add_argument("--tools", nargs="+", default=["epic", "ttlock", "sarlock", "antisat"])
    ap.add_argument("--family", default="iscas85",
                    help="Only iscas85 is combinational/sld-compatible today")
    ap.add_argument("--circuits", nargs="+", default=None,
                    help="Restrict to specific circuit names, e.g. c17 c432")
    ap.add_argument("--key-sizes", nargs="+", type=int, default=None)
    ap.add_argument("--seeds", nargs="+", type=int, default=None)
    ap.add_argument("--time-limit", type=int, default=60, help="Per-attempt CPU time limit (s)")
    args = ap.parse_args()

    RESULTS_DIR.mkdir(exist_ok=True)
    LOGS_DIR.mkdir(exist_ok=True)
    rows = []

    for tool in args.tools:
        locked_files = find_locked_files(tool, args.family, args.circuits,
                                          args.key_sizes, args.seeds)
        if not locked_files:
            print(f"[skip] no locked files found for tool={tool}")
            continue

        for entry in locked_files:
            circuit = entry["circuit"]
            key_size = entry["key_size"]
            seed = entry["seed"]
            scheme = entry["scheme"]
            original_path = BENCH_DIR / args.family / f"{circuit}.bench"
            if not original_path.exists():
                print(f"[skip] original benchmark not found: {original_path}")
                continue

            label = f"{tool}{'/' + scheme if scheme else ''}/{circuit} key_size={key_size} seed={seed}"
            print(f"[run] {label}")

            log_name = f"{tool}_{scheme + '_' if scheme else ''}{circuit}_k{key_size}_s{seed}.log"
            log_path = LOGS_DIR / log_name

            row = {
                "tool": f"{tool}{'/' + scheme if scheme else ''}",
                "circuit": circuit,
                "key_size": key_size,
                "seed": seed,
                "time_limit_s": args.time_limit,
                "log_file": str(log_path.relative_to(REPO_ROOT)),
                "status": "ok",
                "error": "",
            }
            try:
                result = run_sld(entry["path"], original_path, args.time_limit, log_path)
                row.update(result)
            except Exception as e:
                row["status"] = "error"
                row["error"] = str(e)
                for k in FIELDNAMES:
                    row.setdefault(k, "")

            rows.append(row)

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
