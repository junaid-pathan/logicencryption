"""
Real re-synthesis with Yosys + ABC, using the yowasp-yosys pip package.

    pip install yowasp-yosys

The circuit goes out as verilog, Yosys maps it onto simple gates, and the json
netlist it writes back is turned into the same dict epic.parse_bench returns.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

OPERATORS = {'AND': '&', 'NAND': '&', 'OR': '|', 'NOR': '|', 'XOR': '^', 'XNOR': '^'}
INVERTING = {'NAND', 'NOR', 'XNOR', 'NOT'}
CELLS = {f'$_{kind}_': kind for kind in ('AND', 'NAND', 'OR', 'NOR', 'XOR', 'XNOR', 'NOT')}


"""bench wire names can be plain numbers, so every wire gets a safe alias"""
def to_verilog(parsed: dict):
    wires = list(parsed['inputs']) + list(parsed['gates'])
    alias = {w: f'w{n}' for n, w in enumerate(wires)}
    inputs = [alias[w] for w in parsed['inputs']]
    outputs = [f'o{n}' for n in range(len(parsed['outputs']))]

    lines = [f"module top({', '.join(inputs + outputs)});"]
    lines += [f'  input {w};' for w in inputs]
    lines += [f'  output {w};' for w in outputs]
    lines += [f'  wire {alias[w]};' for w in parsed['gates']]

    for wire, gate in parsed['gates'].items():
        args = [alias[i] for i in gate['inputs']]
        kind = gate['type']
        if kind in OPERATORS:
            expr = f' {OPERATORS[kind]} '.join(args)
        elif kind in ('NOT', 'BUF', 'BUFF'):
            expr = args[0]
        else:
            raise ValueError(f'unsupported gate type {kind}')
        if kind in INVERTING:
            expr = f'~({expr})'
        lines.append(f'  assign {alias[wire]} = {expr};')

    lines += [f'  assign o{n} = {alias[w]};' for n, w in enumerate(parsed['outputs'])]
    lines.append('endmodule')
    return '\n'.join(lines) + '\n'


"""
json netlist -> circuit dict. inputs and outputs keep their original names,
internal wires are named after yosys's net numbers
"""
def from_json(netlist: dict, parsed: dict) -> dict:
    module = netlist['modules']['top']
    ports = module['ports']
    alias = {w: f'w{n}' for n, w in enumerate(parsed['inputs'])}

    names = {ports[alias[w]]['bits'][0]: w for w in parsed['inputs']}
    extra = []      # outputs that are just a copy of another net
    constant = []   # outputs yosys proved are always 0 or 1
    for n, out in enumerate(parsed['outputs']):
        bit = ports[f'o{n}']['bits'][0]
        if isinstance(bit, str):
            constant.append((out, bit))
        elif bit not in names:
            names[bit] = out
        elif names[bit] != out:
            extra.append((out, bit))

    def name(bit):
        if isinstance(bit, str):
            raise ValueError('yosys left a constant in the netlist')
        return names.get(bit, f'n{bit}')

    gates = {}
    for cell in module['cells'].values():
        pins = cell['connections']
        gates[name(pins['Y'][0])] = {
            'type': CELLS[cell['type']],
            'inputs': [name(pins[p][0]) for p in ('A', 'B') if p in pins],
        }
    for out, bit in extra:
        gates[out] = {'type': 'BUFF', 'inputs': [name(bit)]}

    # written as XOR(a, a) = 0 or XNOR(a, a) = 1 so no new gate type is needed
    first = parsed['inputs'][0]
    for out, value in constant:
        gates[out] = {'type': 'XNOR' if value == '1' else 'XOR', 'inputs': [first, first]}

    return {'inputs': list(parsed['inputs']), 'outputs': list(parsed['outputs']),
            'gates': gates, 'comments': list(parsed['comments'])}


def resynthesize(parsed: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, 'in.v').write_text(to_verilog(parsed))
        script = ('read_verilog in.v; synth -flatten -top top; '
                  'abc -g AND,NAND,OR,NOR,XOR,XNOR; opt_clean; write_json out.json')
        run = subprocess.run(
            [sys.executable, '-c',
             'import sys, yowasp_yosys; sys.exit(yowasp_yosys.run_yosys(sys.argv[1:]))',
             '-q', '-p', script],
            cwd=tmp, capture_output=True, text=True, timeout=600)
        if run.returncode != 0:
            raise RuntimeError(f'yosys failed: {run.stderr[-2000:]}')
        return from_json(json.loads(Path(tmp, 'out.json').read_text()), parsed)
