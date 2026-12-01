# Results and artifact map

## Current main study

The active 162 runs are listed in
`experiments/metric_chunk_probe/joint_analysis_20261127/current_configurations.csv`.
This manifest excludes the 18 superseded metric-based runs from the active study.

| Material | Location |
| --- | --- |
| All six metrics for the 90 strategy cells | `results/main_metrics_full_precision.csv` |
| Current analysis, documentation and portable reproduction | `experiments/metric_chunk_probe/joint_analysis_20261127/` |
| Current 18 metric-based prediction files and run certificates | `experiments/metric_chunk_probe/runs_context/{model}/` |
| Current metric-based item scores and corpus BLEU summaries | `experiments/metric_chunk_probe/evaluation_six_metrics/{model}/` |
| Final metric-based prompts, demonstration selections and context checks | `experiments/metric_chunk_probe/new_prompts_context/` |
| Current global/local SARI contrasts and Wald tests | Current analysis folder: `results/global_sari.csv`, `local_sari.csv`, `omnibus_sari.csv` |
| Main-study output descriptors (Moses) | Current analysis folder: `integration/S4_moses_all/` |
| Input lengths, generation-limit audit and screening | Current analysis folder: `integration/S5/`, `S6/`, `S7/` |
| Current figure and plotted SARI data | Current analysis folder: `integration/figure/output/pdf/` |
| All saved outputs and lowest-15-SARI reports | `experiments/html_reports_20261113/reports/index.html` |
| Additional random-selection runs and item scores | `experiments/reviewer2_concern2/predictions/`, `evaluation/metrics/` |
| Retrieval runs, scores, selected demonstrations and token counts | `experiments/reviewer2_concern5/prepared_retrieval_20261102/` |

The original `outputs/*_512/` folders retain 72 runs for provenance. Only 54 of
those remain active; their 18 metric-based runs are superseded by the current
files above. Together with 72 additional seed runs, 18 retrieval runs and 18
current metric-based runs, the active study still contains 162 configurations
and 20,142 outputs. Do not combine earlier and current versions as replications.

`joint_analysis_final`, `joint_analysis_all_pairs` and the earlier descriptor,
input-length and screening folders remain provenance dependencies. Their older
result files are not the current main-study tables.

## Separate supporting experiments

- Definitive organization/summary ablation: `experiments/focused_ablation_clustered_20261201/`.
  The 24 CR1 mean contrasts are in `results/all_24_contrasts.csv`, and their
  comparison with the previous analysis is in `results/comparison_previous_vs_clustered.csv`.
  Bootstrap draws, sufficient statistics, methodology, tests and LaTeX table
  proposals are included. Historical Wilcoxon/BH results remain in
  `experiments/focused_ablation/combined/wilcoxon_bh/` for provenance and are
  superseded for definitive inference.
- Repetition-penalty diagnostic:
  `experiments/reviewer2_concern4/repeat_penalty/cochrane_iso_shared_subset/`.
  Its 62 paired outputs cover 31 selected texts and are not part of the main-study totals.

## Qualitative error analysis

[Selected reports and evidence](experiments/error_analysis_revision_20261125/index.html)
cover 18 configurations and 270 selected outputs. Mixtral on TSAR uses ISO+examples
with metric-based few-shot as High-SARI, ISO zero-shot as Low-SARI, and baseline
retrieval as Comparative. Five selected same-prompt random/retrieval groups provide
118 matched input pairs; four have explicitly documented comparison notes.
AI-assisted examples and screening indicators are not validated error-frequency
or ISO-adherence estimates.
