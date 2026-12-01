# Joint SARI reanalysis with the new metric-based demonstrations

This is a local comparison requested on 27 November 2026, after the new
Llama and Mixtral evaluation results were inspected. It is not preregistered.
It does not modify the paper, the public repository, or any earlier analysis.

Use the original 162-configuration main-study design and the complete
14-global / 78-local / 15-Wald comparison families. Replace all 18 fixed
few_metric configurations, for both models, with their newly evaluated
per-item SARI scores. The remaining 144 configurations are unchanged.
Retain all 20,142 responses, 373 test rows and 335 dataset/source groups.
The organization ablation and repetition diagnostic remain separate studies.

Reuse the original saturated fixed-effects specification, equal weighting
over structural levels and demonstration-selection seeds, CR1 covariance,
two-sided t contrast tests, and all 15 cluster-robust Wald F tests. Refit the
means and covariance; do not copy the previous omnibus results. Apply BH
separately within the same 14, 78, and 15 test families. Generate pointwise
percentile intervals using 10,000 source-group bootstrap draws, stratified
by dataset, with seed 20261104 and the original bootstrap implementation.

Validate the original certificates and hashes before analysis. Check every
new evaluation certificate, source/reference alignment, complete row counts,
per-item scores, and preservation of the original source-group counts.
Replay the original fit and all 92 original scalar contrasts before changing
the scores. Verify that the 144 unchanged columns and the raw estimates,
standard errors, p values and bootstrap intervals for unaffected contrasts
are preserved. Adjusted q values can change even for an unaffected contrast
because BH is recomputed for the entire family.

Save new results, all comparison tables and provenance under this directory.
Refuse to overwrite an existing results directory. Verify historical hashes
again after execution. The other five metrics remain descriptive; save an
updated isolated six-metric table source for context. Do not run inference,
semantic metric evaluation, publication, or manuscript edits.
