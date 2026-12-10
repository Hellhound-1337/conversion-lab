# Conversion Lab

Use a known-truth A/B/n rehearsal to see how a shared control and multiple comparisons affect the decision.

## What the shared control does to the error budget

**Decision contract.** Freeze the baseline, group sizes, minimum effect assumptions and direction before interpreting observed counts. The prospective calculation and the known-truth rehearsal are different outputs: one helps design a fixed look, while the other asks how a rule behaves for a specified data-generating case. The actual analysis preserves the signed treatment-minus-control percentage-point difference rather than silently clipping losses to zero. A historical or mismatched observation may be explored but cannot earn the precommitted decision label.

**Statistical method.** For the rehearsal, the implementation builds exact integer Fisher rejection rules at the multiplicity-adjusted alpha. The simulated binomial group counts are conditionally independent given the shared control count. Enumerating the probability of at least one rejection over that control count avoids pretending all pairwise test outcomes are independent. Independent enumeration of one small three-arm design produced 0.6927% false-threshold probability under its specified null; it was not the design pictured in the screenshot. This check does not validate repeated peeking, other traffic mixes, or live lift. See the [NIST Bonferroni reference](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm) and the repository's `METHODS_AND_SOURCES.md`.

**Reproduce.** With Python 3.12 and a browser, run `python3.12 -B forge_workbench.py --port 0` from the repository root. Open the loopback address at `/rehearsal` and use the bundled fixed-look rehearsal. In the workbench, freeze a plan, load the fictional counts, and compare the −5.00-point case's signed result with its decision status. Stop with Ctrl+C. No live campaign or provider connection is needed.

## Visual evidence

No screenshot is bundled with this review snapshot. The professional case study retains the existing labeled visual evidence.

[Professional case study](https://app.notion.com/p/43298b9d180981e7ad16c5354eaaa033)

## Sources and redistribution

Private review snapshot; no public distribution license is granted here.

Included references: [METHODS_AND_SOURCES.md](METHODS_AND_SOURCES.md).
