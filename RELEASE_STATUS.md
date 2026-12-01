# Artifact scope and versioning

Version **v1.1.0**, released on **2026-12-01**, identifies the expanded artifact set covering the 162-configuration main study, corrected source-clustered ablation analysis and separate repetition-penalty diagnostic. Cite the versioned repository reference in `CITATION.bib`. The existing v1.0.3 tag refers to the earlier artifact set and is not relabeled or replaced. The version is identified by an annotated Git tag; a GitHub Release page or DOI is not required or claimed here.

The release_verification.json file records checks performed during local assembly, not a claim that a release tag was created. Dataset attribution and redistribution notes are preserved in data/README.md and apply also to source/reference text reproduced in predictions and reports. Final article PDFs and author-response documents are not included.

The current quantitative artifact checks are recorded in `current_results_verification.json`. The earlier `release_verification.json` records the original assembly checks. Current result locations and the active run manifest are listed in RESULTS_GUIDE.md.

## Corrected ablation materials (2026-12-01)

The definitive source-clustered ablation analysis is included in v1.1.0
under `experiments/focused_ablation_clustered_20261201/`.
It supersedes the earlier Wilcoxon/item-bootstrap inference while retaining the
historical results and all original predictions and descriptive scores.
There are no changes in significance decisions: 0/12 primary and the same 6/12
secondary contrasts reject. Material-integrity checks are recorded in
`ablation_materials_verification.json`; they are not a new experiment or a new
execution of the 10,000 bootstrap replicates. The existing main-study verification
certificates remain unchanged. The earlier preparation certificates describe
their original checks; version v1.1.0 was assigned subsequently without rerunning
experiments or metrics.
