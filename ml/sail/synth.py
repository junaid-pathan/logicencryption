"""
A small stand-in for logic re-synthesis.

The paper runs the locked netlist back through a commercial synthesis tool. We don't
have one here, so this applies a handful of local, deterministic rewrite rules of the
same flavour. Results from it do NOT transfer to Design Compiler, yosys or ABC.
"""

from collections import Counter

FLIP = {'AND': 'NAND', 'NAND': 'AND', 'OR': 'NOR', 'NOR': 'OR',
        'XOR': 'XNOR', 'XNOR': 'XOR'}


"""how many places read each wire, counting primary outputs as a reader"""
def count_readers(gates: dict, outputs: list) -> Counter:
    readers = Counter(outputs)
    for gate in gates.values():
        readers.update(gate['inputs'])
    return readers


"""
NOT(g(a, b)) becomes the complement gate when the inverter is the only reader of g.
this is what turns XOR + inverter (key bit 1) into a single XNOR
"""
def merge_inverters(gates: dict, outputs: list):
    readers = count_readers(gates, outputs)
    for wire in list(gates):
        gate = gates.get(wire)
        if not gate or gate['type'] != 'NOT':
            continue
        source = gate['inputs'][0]
        driver = gates.get(source)
        if driver and driver['type'] in FLIP and readers[source] == 1:
            gates[wire] = {'type': FLIP[driver['type']], 'inputs': list(driver['inputs'])}
            del gates[source]


"""
an inverter feeding an XOR/XNOR can be swallowed by flipping the gate type
"""
def absorb_inverters(gates: dict, outputs: list):
    readers = count_readers(gates, outputs)
    for wire in list(gates):
        gate = gates.get(wire)
        if not gate or gate['type'] not in ('XOR', 'XNOR'):
            continue
        for pos, source in enumerate(gate['inputs']):
            driver = gates.get(source)
            if driver and driver['type'] == 'NOT' and readers[source] == 1:
                gate['inputs'][pos] = driver['inputs'][0]
                gate['type'] = FLIP[gate['type']]
                del gates[source]
                break


"""
when the logic in front of a key gate is already inverting (NAND/NOR), move an
inversion onto the key wire: XNOR(a, key) -> XOR(a, NOT key) and the other way round.
this is the "inverter between key input and key gate" change from fig. 3 of the paper
"""
def push_to_key(gates: dict, outputs: list):
    for wire in list(gates):
        gate = gates[wire]
        if gate['type'] not in ('XOR', 'XNOR') or len(gate['inputs']) != 2:
            continue
        pins = [i for i in gate['inputs'] if i.startswith('keyinput')]
        if len(pins) != 1:
            continue
        other = next(i for i in gate['inputs'] if i != pins[0])
        if gates.get(other, {}).get('type') not in ('NAND', 'NOR'):
            continue
        inverted = f'{pins[0]}_n'
        gates[inverted] = {'type': 'NOT', 'inputs': [pins[0]]}
        gates[wire] = {'type': FLIP[gate['type']], 'inputs': [other, inverted]}


"""runs every rule once in a fixed order and returns a new circuit"""
def resynthesize(parsed: dict) -> dict:
    gates = {w: {'type': g['type'], 'inputs': list(g['inputs'])}
             for w, g in parsed['gates'].items()}
    outputs = list(parsed['outputs'])

    for rule in (merge_inverters, absorb_inverters, push_to_key):
        rule(gates, outputs)

    return {'inputs': list(parsed['inputs']), 'outputs': outputs,
            'gates': gates, 'comments': list(parsed['comments'])}
