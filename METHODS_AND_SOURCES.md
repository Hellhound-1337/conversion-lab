# M04 methods, data and reuse

- The included CSV is freshly authored fictional data with hand-calculable denominators.
  The separate legacy event simulator is preserved and was not used to create these counts.
  Operator-authorized aggregates can be imported; no real customer data is distributed and no
  analytics provider was queried. Data source status for the bundled case is synthetic.
- Fisher exact implementation follows the [SciPy probability-ordering definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.fisher_exact.html).
  The Python standard library implementation conditions on fixed marginal counts; the test checks
  equality of odds under that null. This is not odds-ratio decision output; the primary displayed
  effect is the absolute risk difference. The independent oracle uses rational computation
  over small contingency tables, including degenerate support and all three alternatives.
- [NIST on Bonferroni](https://www.itl.nist.gov/div898/handbook/prc/section4/prc473.htm)
  provides the family-wise control rationale. Exact conditional p-values are corrected as
  `min(1, m*p)` for m declared treatment-vs-control contrasts. Approximate [Newcombe
  hybrid Wilson intervals](https://www.statsmodels.org/stable/generated/statsmodels.stats.proportion.confint_proportions_2indep.html)
  are shown at per-comparison confidence `1-alpha/m`. Simultaneous coverage is not guaranteed
  by applying Bonferroni to potentially imperfect marginal intervals.
- [GrowthBook](https://github.com/growthbook/growthbook) and its stats reference were considered
  as a fuller experimental platform. No upstream code or library was copied, installed, or
  imported. The exact-risk estimates reuse this project's existing `lab.wilson` implementation.
  No runtime dependencies beyond Python’s standard library and a browser.
- Diagnostic limits: the chi-square sample-ratio test is approximate and not evaluated if
  an expected cell count is below five. Small expected counts, mismatch, uneven allocation,
  undersized arms, fictional source, or no fixed-look attestation keep the decision exploratory.
  A clean diagnostic is not a test of randomization integrity. No generic promise of power,
  causation, current lift, or statistical significance from post-hoc selections.
- Public release licensing and any publication remain with the owner.

## Private experiment history

The history ledger uses [Python SQLite interfaces](https://docs.python.org/3/library/sqlite3.html)
as a standard-library component; no external dependency or account. Each immutable scenario
ID binds exact submitted CSV bytes by SHA-256, declared dates, labels and analysis settings.
The result is recomputed against a separate decision digest for replay. This detects accidental
edits and mismatched versions, not an adversary that can rewrite both a private database and
the corresponding digests. No external trial evidence, metadata attestation or causal inference
is inferred from a local signature-like digest.

## Prospective planning evidence

The new plan workspace extends the existing equal-arm Gaussian approximation. For each
valid directional target, the variance under the approximate null pools the midpoint
of the baseline and target; the variance under the alternative uses their separate
Bernoulli variances. The Bonferroni-adjusted normal critical value defines an upper
or both rejection tails, depending on the alternative. Search solves monotonically
for sample size under the chosen model, with numeric inversion for MDE. A separate
midpoint quadrature test integrates the normal density rather than calling the
production CDF. Both methods share the same stated asymptotic assumptions; agreement
is a correctness check, not empirical calibration. The plan and observed data remain
separate, including for outputs that reference a frozen design.

## Published randomized aggregate arithmetic

The private workbench has a separate offline published-study replay of four public factual numbers from Physicians’ Health Study I. [Study investigators](https://phs.bwh.harvard.edu/phs1.htm) report random assignment (11,034 placebo, 11,037 active) and early stopping. [The original 1989 final report, PMID 2664509](https://pubmed.ncbi.nlm.nih.gov/2664509/) reports the confirmed endpoint, corroborated with both denominators by the [Department of Veterans Affairs teaching example, page 5](https://www.epilepsy.va.gov/Statistics/Lecture_8.pdf#page=5). Only those four factual numbers are used; no excerpt, image, article, clinical record or patient-level data is bundled. It is a minimal public-fact verification case, not user traffic or proof of medical benefit. The app does not reproduce the report's adjusted person-time model and explicitly warns that early stopping, factorial assignment and differing follow-up are not modeled. Do not use the result for medical decisions. No network is needed to use the replay.
