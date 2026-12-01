# Artifact scope and versioning

This expanded artifact set covers the 162-configuration main study, separate ablation and repetition-penalty diagnostic. This artifact set is published on the main branch. The existing v1.0.3 tag refers to the earlier artifact set and is not relabeled or replaced. Cite the commit used until a new versioned release is assigned.

The release_verification.json file records checks performed during local assembly, not a claim that a release tag was created. Dataset attribution and redistribution notes are preserved in data/README.md and apply also to source/reference text reproduced in predictions and reports. Final article PDFs and author-response documents are not included.

The current quantitative artifact checks are recorded in `current_results_verification.json`. The earlier `release_verification.json` records the original assembly checks. Current result locations and the active run manifest are listed in RESULTS_GUIDE.md.

## Corrected ablation materials (2026-12-01)

The definitive source-clustered ablation analysis is now included in this local
working copy under `experiments/focused_ablation_clustered_20261201/`.
It supersedes the earlier Wilcoxon/item-bootstrap inference while retaining the
historical results and all original predictions and descriptive scores.
There are no changes in significance decisions: 0/12 primary and the same 6/12
secondary contrasts reject. Material-integrity checks are recorded in
`ablation_materials_verification.json`; they are not a new experiment or a new
execution of the 10,000 bootstrap replicates. The existing main-study verification
certificates remain unchanged. No new release tag, commit or push is implied by
this local preparation.
