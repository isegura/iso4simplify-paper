# Reproducibility

## Numeric reproduction without inference

Use the versions in `requirements_windows.txt` and run from the repository root:

```powershell
python -B experiments/metric_chunk_probe/joint_analysis_20261127/reproduce_current.py --output reproduction_current
```

The output directory must be new. This command reads the active 162 runs and
their saved item scores, recomputes corpus BLEU, mean/SD tables, the joint SARI
analysis and bootstrap intervals, Moses output descriptors, input lengths,
generation-limit counts and automatic screening. It compares the values against
the published files. It does not call Ollama, download models, or evaluate neural
metrics again. BERTScore, MeaningBERT and the other saved item metrics remain inputs.

The authoritative run map is
`experiments/metric_chunk_probe/joint_analysis_20261127/current_configurations.csv`.
Earlier fixed metric-based runs are retained as provenance and are not counted again.

## Separate ablation analysis

The definitive ablation analysis is independent of the 162-configuration main
study. It fits one joint model of 30 configuration means with source-clustered
CR1 covariance, two-sided t tests, and BH adjustment separately for 12 primary
and 12 secondary contrasts. The estimand remains the mean difference across
source-reference pairs. PLABA has 148 pairs from 110 sources, 38 with two pairs.
All references and configurations of a source share its bootstrap multiplicity.
There are 10,000 percentile bootstrap replicates, seed 20261104, with pointwise
95% intervals. Local t degrees of freedom are 124, 109 and 99 by dataset.

The minimal library versions are pinned separately. In a Python 3.11 environment:

```powershell
python -m pip install -r experiments/focused_ablation_clustered_20261201/requirements-statistics.txt
python -B experiments/focused_ablation_clustered_20261201/verify_materials.py
```

The verification command checks existing files, hashes, row counts, source
counts and recorded decisions only; it does not run inference, metrics, tests
or bootstrap. To run the statistical tests or reproduce the analysis later:

```powershell
python -B -m unittest discover -s experiments/focused_ablation_clustered_20261201 -p test_analysis.py -v
python -B experiments/focused_ablation_clustered_20261201/analyze.py --output experiments/focused_ablation_clustered_20261201/reproduction
```

The analysis requires a new output directory and uses only saved SARI scores,
rounded to two decimals as in the main zero-shot analysis. It imports the
released `experiments/reviewer2_concern2/statistics_core.py`; no GPU or LLM is
needed. See the [publication notes](experiments/focused_ablation_clustered_20261201/PUBLICATION_NOTES.md)
for historical-certificate scope and the unchanged significance decisions.

## Reports

Open `experiments/html_reports_20261113/reports/index.html` locally. To rebuild the
complete output reports from the current saved predictions and item scores:

```powershell
python -B experiments/html_reports_20261113/build_reports.py
```

The builder uses the 18 current metric-based runs, retains the other 144 main-study
runs, and keeps the separate ablation and repetition-penalty reports distinct.
It never runs inference or recomputes metrics. The selected qualitative package is
`experiments/error_analysis_revision_20261125/`; rebuilding automatic full-output
reports does not introduce new qualitative judgments.

## Recorded generation and evaluation

The current metric-based model-run manifests are under
`experiments/metric_chunk_probe/runs_context/{model}/run_manifest.json`.
They record the runtime, model digests, prompt hashes and decoding settings.
Both models use an 8,192-token context, a 512-token generation limit, temperature 0,
top-k 1, top-p 1.0, generation seed 42, repetition penalty 1.1 and repeat-last-n 64.
Llama uses Q4_K_M quantization and Mixtral uses Q4_0. Selection seeds are separate
from the generation seed. The separate repetition diagnostic changes penalty to 1.0.

Generation and six-metric evaluation programs are provided in
`experiments/metric_chunk_probe/`. These original programs retain recorded paths,
strict input hashes and model/cache requirements. Inspect their arguments and use
separate output directories when running new experiments. Training splits and
pretrained models are external resources; data attribution is in `data/README.md`.
The frozen extracted selector functions are included in the three dataset folders;
the final selected demonstrations and context-search certificate are included too.

Five metrics have saved item scores. Corpus BLEU is computed over the complete
run; TSAR uses both reference simplifications. Do not substitute a different SARI
implementation, checkpoint or reference protocol when reproducing the evaluation.

The portable numeric replay was checked with the released files. A fresh run of
all model inference and neural evaluations in a clean environment is a separate
procedure and is not claimed by that replay.
