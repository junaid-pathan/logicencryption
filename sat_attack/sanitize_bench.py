"""
sld (the SAT-attack binary) rejects purely-numeric wire names, which is the
original ISCAS'85 convention (INPUT(1), 22 = NAND(10, 16), etc.). This
rewrites any such name to "w<name>" (e.g. "1" -> "w1"), leaving every other
name (locking-logic wires, key inputs, already-alphanumeric names) untouched.

Usage:
    python sanitize_bench.py <input.bench> <output.bench>
"""

import sys


def _sanitize_name(name: str) -> str:
    # Prefix any name starting with a digit, not just purely-numeric names --
    # locking tools derive wire names like "10_EPIC_orig" from the original
    # numeric wire "10", and those still start with a digit.
    return f"w{name}" if name[:1].isdigit() else name


def sanitize_bench_text(text: str) -> str:
    out_lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            out_lines.append(raw)
            continue

        if line.startswith('INPUT(') or line.startswith('OUTPUT('):
            keyword, _, rest = line.partition('(')
            name = rest.rstrip(')').strip()
            out_lines.append(f"{keyword}({_sanitize_name(name)})")
        elif '=' in line and '(' in line:
            lhs, _, rhs = line.partition('=')
            lhs = lhs.strip()
            gate_type, _, rest = rhs.strip().partition('(')
            args_str = rest.rstrip(')')
            args = [a.strip() for a in args_str.split(',') if a.strip()]
            sanitized_args = ', '.join(_sanitize_name(a) for a in args)
            out_lines.append(f"{_sanitize_name(lhs)} = {gate_type.strip()}({sanitized_args})")
        else:
            out_lines.append(raw)

    return '\n'.join(out_lines) + '\n'


def sanitize_bench_file(input_path: str, output_path: str):
    with open(input_path) as f:
        text = f.read()
    with open(output_path, 'w') as f:
        f.write(sanitize_bench_text(text))


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    sanitize_bench_file(sys.argv[1], sys.argv[2])
    print(f"[sanitize_bench] Wrote sanitized file to {sys.argv[2]}")
