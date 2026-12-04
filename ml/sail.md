# SAIL, the simple version

SAIL is an attack on XOR logic locking. It does not need a working chip. It only
looks at the shape of the locked netlist and learns to undo what synthesis did.

Paper: Chakraborty, Cruz, Bhunia, "SAIL: Machine Learning Guided Structural
Analysis Attack on Hardware Obfuscation".

## The idea

- Locking adds a key gate: XOR for key bit 0, XOR then NOT for key bit 1.
- Synthesis rewrites the gates around it to hide it.
- Those rewrites are small and follow rules, so a model can learn them backwards.

## Steps I did

1. **Locked the circuit** the way the paper does (`sail/lock.py`). `epic.py` uses
   XOR/XNOR, which gives the key away directly, so I did not use its locker.
2. **Checked it still works** with a simulator (`sail/simulate.py`).
3. **Re-synthesized it** with three rewrite rules of my own (`sail/synth.py`):
   merge an inverter into the gate before it, absorb an inverter into an XOR/XNOR,
   and move an inversion onto the key wire.
4. **Cut out the neighbourhood** around each key gate, 3 to 10 gates, as gate types
   and connections only (`sail/locality.py`). Wire names are never used.
5. **Made training data** by locking the target again with keys I know
   (`sail/dataset.py`). The paper calls this pseudo self referencing.
6. **Trained two models** (`sail/models.py`):
   - a random forest that predicts "did synthesis change this spot?"
   - small neural nets, one set per neighbourhood size, that vote on what the
     3 gates looked like before synthesis
7. **Combined them**: if the forest says nothing changed, keep what is there.
8. **Guessed the key**: XOR followed by NOT means 1, otherwise 0 (`sail/attack.py`).
9. **Tested it** (`sail/test_sail.py`) and ran it on ISCAS-85 (`sail/run_sail.py`).

## How to run

From `ml/sail`:

    python -m pytest -q test_sail.py
    python run_sail.py                  # my toy rules
    python run_sail.py --synth yosys    # real synthesis (Yosys + ABC)

The toy run took about 24 minutes and the Yosys run longer. Needs numpy,
scikit-learn, pytest, and `pip install yowasp-yosys` (the code imports it
only when Yosys is actually used).

## Results with real synthesis (Yosys + ABC)

These are the ones to quote. Here I first ran the circuit through Yosys, then
locked it, then ran Yosys again (`sail/yosys_synth.py`).

| Circuit | Key bits | Bits tested | Fully recovered | R-metric | SAIL key accuracy | Simple XNOR=1 guess |
|---|---|---|---|---|---|---|
| c1355 | 8 | 32 | 44% | 79% | 72% | 47% |
| c1908 | 8 | 32 | 38% | 74% | 72% | 50% |
| c2670 | 8 | 32 | 50% | 79% | 78% | 50% |
| c3540 | 32 | 128 | 52% | 76% | 69% | 47% |
| c5315 | 64 | 256 | 64% | 84% | 80% | 49% |
| c6288 | 64 | 256 | 95% | 98% | 99% | 43% |
| c7552 | 64 | 256 | 46% | 76% | 71% | 54% |
| **average** | | | **55%** | **81%** | **77%** | **49%** |

- *R-metric*: partial credit, from the paper (1 wrong gate still counts 0.66).
- c6288 is very repetitive and pulls the average up.
- Yosys changed 99% of the spots, so the "did it change?" model has almost
  nothing to decide here. Its 99% accuracy does not mean much.
- The paper reports about 75% full recovery and 84% R-metric. Mine is lower on
  full recovery. The synthesis tool and model details differ, and I have not
  tested which of those causes the gap.

Side by side numbers are in `sail/results/sail_comparison.csv`.

## Results with my toy rules

4 locked copies of each circuit, 1600 training samples per copy.

| Circuit | Key bits | Bits tested | Fully recovered | Without ML | SAIL key accuracy | Simple XNOR=1 guess |
|---|---|---|---|---|---|---|
| c1355 | 8 | 32 | 100% | 3% | 100% | 47% |
| c1908 | 8 | 32 | 94% | 19% | 97% | 56% |
| c2670 | 8 | 32 | 75% | 16% | 88% | 41% |
| c3540 | 32 | 128 | 91% | 21% | 95% | 67% |
| c5315 | 64 | 256 | 92% | 20% | 95% | 61% |
| c6288 | 64 | 256 | 99% | 4% | 100% | 53% |
| c7552 | 64 | 256 | 97% | 21% | 98% | 60% |
| **average** | | | **92%** | **15%** | **96%** | **55%** |

- *Fully recovered*: all 3 gates and their connections are right.
- *Without ML*: just reading the synthesized gates as they are.
- Guessing key bits at random would give about 50%.

## What these numbers do not mean

- The toy numbers are much too optimistic. Three simple rules are easy to learn.
- Yosys is not the commercial flow the paper used, so this is not an exact repeat.
- Nothing here says how SAIL does on Design Compiler netlists.
- The paper does not give network sizes or the input encoding, so I picked them.
- The change predictor boost made almost no difference here (only c2670 moved).
- The 8 bit circuits have only 32 tested bits each, so their numbers are rough.
- It recovers a small snapshot and a key guess. It does not rebuild the whole netlist.
- Only ISCAS-85 (combinational) circuits were tried.

## Next step

Try more training samples and bigger networks on the Yosys data, one change at a
time, to see what closes the gap to the paper.
