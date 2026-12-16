# Conversion Lab

Two challengers share one control. A weak control can make both challengers look promising at once. Use the rehearsal to calculate the chance of at least one false alarm under a specified no-effect model, then inspect a fictional result that finished five percentage points below control.

## Run locally

From the repository root with Python 3.12, run the focused test, then start the browser demo.

```sh
python3.12 -B -m unittest discover -s tests -p 'test_known_truth.py' -v
python3.12 -B forge_workbench.py --port 0
```

Open the loopback address at `/rehearsal` and use the bundled fixed-look rehearsal. In the workbench, freeze a plan, load the fictional counts, and compare the −5.00-point case's signed result with its decision status. Stop with Ctrl+C. No live campaign or provider connection is needed.

## How the shared control changes the calculation

**Decision contract.** Freeze the baseline, group sizes, minimum effect assumptions and direction before interpreting observed counts. The prospective calculation and the known-truth rehearsal are different outputs: one helps design a fixed look, while the other asks how a rule behaves for a specified data-generating case. The actual analysis preserves the signed treatment-minus-control percentage-point difference rather than silently clipping losses to zero. A historical or mismatched observation may be explored but cannot earn the precommitted decision label.

**Statistical method.** For the rehearsal, the implementation builds exact integer Fisher rejection rules at the multiplicity-adjusted alpha. The simulated binomial group counts are conditionally independent given the shared control count. Enumerating the probability of at least one rejection over that control count avoids pretending all pairwise test outcomes are independent. Independent enumeration of one small three-arm design produced 0.6927% false-threshold probability under its specified null; the case study illustrates a different design. This check does not validate repeated peeking, other traffic mixes, or live lift. See the [NIST Bonferroni reference](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm) and the repository's `METHODS_AND_SOURCES.md`.

[Case study and screenshots · private access](https://app.notion.com/p/43298b9d180981e7ad16c5354eaaa033)

## Sources and redistribution

Private review snapshot; no public distribution license is granted here.

Included references: [METHODS_AND_SOURCES.md](METHODS_AND_SOURCES.md).
