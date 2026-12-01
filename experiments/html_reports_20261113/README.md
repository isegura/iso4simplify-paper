# HTML reports

Open `reports/index.html`. Built only from saved outputs and scores. Main study, ablation and repetition-penalty diagnostic are kept separate. Existing HTML reports are preserved. Every configuration has a full report and a lowest-15-SARI report; ranking uses saved SARI with row-index tie breaks. Both TSAR references are included. BLEU is not shown as an item-level metric.

Rebuild: `python experiments/html_reports_20261113/build_reports.py`. See `manifest.json` for per-run provenance and `verification.json` for source hashes and coverage checks. No new qualitative judgments are introduced.
