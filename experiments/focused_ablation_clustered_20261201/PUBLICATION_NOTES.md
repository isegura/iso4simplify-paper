# Definitive organization and hierarchy ablation analysis

This delivery preserves the exact analysis code, tests, result CSVs, bootstrap
draws, sufficient statistics and original certificates from experimental-repo
commit `6bccd20ebe7a84dacedecda7aaff6b1f472b83d7` (2026-12-01).
The adjacent Spanish README is the original experimental documentation; use the
portable commands in the repository-root [REPRODUCIBILITY.md](../../REPRODUCIBILITY.md).

## Method and findings

- One separate joint model of 30 configuration means: baseline, two full prompts
  and two ablated prompts for each of two models and three datasets.
- 3,730 scores, 335 dataset/source groups, CR1 factor
  `335/334 * 3729/3700`; two-sided t tests with 124/109/99 local degrees of freedom.
- Mean SARI difference weighted by source-reference pairs, not equally weighted
  source means; scores at two-decimal instance precision.
- 10,000 paired source-group percentile bootstrap replicates, stratified by
  dataset, seed 20261104. All references/configurations share source multiplicity.
- Two separate 12-test BH families. No primary contrast rejects; the same six
  secondary contrasts reject as before. Non-rejection does not establish equivalence.

## Files and provenance

`results/all_24_contrasts.csv` is definitive. The old/new comparison is
`results/comparison_previous_vs_clustered.csv`. The original descriptive values
and historical Wilcoxon results are retained unchanged in their existing paths.
`results/methodology.json` identifies the 59 exact inputs and the shared core.
`results/complete.json` hashes the result files. `results/verification.json`
is a historical snapshot of the development workspace, including logs, a cache
and manuscript-preparation paths intentionally absent from this public artifact
set. Those optional historical paths are not analysis dependencies; do not treat
their absence as a failed numerical reproduction. The analysis and its tests
need only the released inputs and code checked by `verify_materials.py`.

`S6_primary.tex`, `S6_secondary.tex` and `S6_tables_preview.tex` are standalone
statistical table proposals, not a copy of the final article or supplement.
Their structure was checked, but compilation was not verified because the
Tectonic bundle could not be downloaded. No paper or response-letter edits are
included in this material update.

This copy operation does not repeat generations, metric evaluation, statistical
tests or bootstrap. The prior five successful tests remain recorded in
`results/delivery_validation.json`; the separate current material check is
`ablation_materials_verification.json` at repository root.
