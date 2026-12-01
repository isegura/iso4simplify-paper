# Current quantitative results

This folder contains the current 162-configuration main-study analysis. The
18 metric-based runs replace the earlier runs for the same configurations;
they are not additional independent replications. The other 144 runs are unchanged.

`current_configurations.csv` identifies the active prediction and item-score files.
There are 20,142 output instances on 373 evaluation rows and 335 source groups.
One-shot and random few-shot use demonstration-selection seeds 42, 44 and 46.

## Results

- `results/six_metric_table_values.csv`: 540 means and the applicable between-seed SDs.
- `results/global_sari.csv`, `local_sari.csv`, `omnibus_sari.csv`: 14 global contrasts,
  78 model–dataset contrasts, and 15 cluster-robust Wald tests.
- `results/sufficient_statistics.npz`: current source-group sums, counts and covariance.
- `integration/S2/`, `S3/`: detailed metric and statistical tables in LaTeX.
- `integration/S4_moses_all/`: main-study word counts, compression and lexical overlap.
- `integration/S5/`, `S6/`, `S7/`: input lengths, generation-limit counts and screening.
- `integration/figure/output/pdf/`: the current SARI contrast figure, plot data and checks.

All three main-study output descriptors use English Moses word tokens from
`sacremoses==0.1.1`, excluding tokens with no letters or numbers. Lexical overlap
uses casefolded matching and counts repeated output words separately. Compression
is averaged over item-level output/source word-count ratios. The existing screening
rules remain separate; indicators are candidates for inspection, not confirmed errors.

## Reproduce from saved outputs

From the repository root, using the versions in `requirements_windows.txt`:

```powershell
python -B experiments/metric_chunk_probe/joint_analysis_20261127/reproduce_current.py --output reproduction_current
```

Choose a new output directory. The program reads all active saved outputs and
item scores, recomputes corpus BLEU, the six-metric mean/SD table, CR1 covariance,
all 107 statistical tests, 10,000 stratified source-group bootstrap resamples,
Moses descriptors, input lengths, cap counts and screening indicators. It checks
the resulting values against this release. No LLM inference, model downloads,
BERTScore evaluation or MeaningBERT evaluation is performed.

The remaining five item metrics are read from the released evaluation files.
BLEU is a corpus score; it is not averaged over sentence-level BLEU scores.
The two TSAR references are used together.

The original analysis and authoring programs are also included for provenance.
Some authoring helpers require the author's LaTeX templates; use the portable
command above for numeric reproduction. Original selection/inference/evaluation
programs record their model, training-data and cache requirements. The extracted
selector functions and scored candidates are included under the three dataset
folders in `experiments/metric_chunk_probe/`. The final Cochrane selection and
context-search certificate are under `new_prompts_context/`.

Preparation manifests preserve the state at the time they were created. Completed
runs are established by the model-specific run manifests and completion certificates.
Earlier result folders are provenance dependencies, not the active result tables.
Ablation and repetition-penalty diagnostic runs remain separate and unchanged.
