"""Rebuild the current numeric analyses from released outputs and saved metrics.

No inference, model downloads, BERTScore or MeaningBERT evaluation. Corpus BLEU
is recomputed; the other five item metrics are read from their saved files.
Use --output with a new directory. Published results are never overwritten.
"""
from __future__ import annotations

import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")

import argparse
import csv
import functools
import hashlib
import importlib.util
import itertools
import json
from pathlib import Path
import statistics
import sys

import numpy as np
import pandas as pd
from sacrebleu.metrics import BLEU
from sacremoses import MosesTokenizer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "experiments/joint_analysis_final"))
import run_analysis as core


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


pairs = module("current_complete_contrasts", ROOT / "experiments/joint_analysis_all_pairs/run_analysis.py")
detectors = module("current_screening", ROOT / "experiments/reviewer2_concern7/detectors.py")
legacy = module("current_endpoint_rule", ROOT / "generate_systematic_error_analysis_512.py")
TOKENIZER = MosesTokenizer(lang="en")
KEYS = ["model", "dataset", "prompt", "strategy"]
METRICS = ["BLEU", "SARI", "BERTScore-F1", "MeaningBERT", "FKGL", "FRE"]
MEASURES = ["output_words", "compression_ratio", "copy_rate"]
FLAGS = ["empty_prediction", "reached_generation_limit", "ended_abruptly",
         "stop_no_terminal_punctuation_candidate", "endpoint_screen_union", "preamble_candidate",
         "list_markers_present", "two_or_more_list_markers", "acronym_without_detected_expansion_candidate",
         "new_acronym_without_detected_expansion_candidate", "source_copied_verbatim"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write(path, rows):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def key(row):
    return tuple(row[name] for name in KEYS)


def words(text):
    return [w for w in TOKENIZER.tokenize(text, escape=False, aggressive_dash_splits=False)
            if any(c.isalnum() for c in w)]


@functools.lru_cache(maxsize=1024)
def source_words(text):
    tokens = words(text)
    return len(tokens), {word.casefold() for word in tokens}


def compare(actual, expected, keys, numeric):
    index = {tuple(row[name] for name in keys): row for row in expected}
    assert len(index) == len(actual)
    verified = 0
    for row in actual:
        prior = index[tuple(row[name] for name in keys)]
        for name in numeric:
            if row[name] == "":
                assert prior[name] == ""
            else:
                np.testing.assert_allclose(float(row[name]), float(prior[name]), rtol=0, atol=1e-10)
                verified += 1
    return verified


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new directory for the reproduction")
    args = parser.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise FileExistsError("Choose a new output directory; no existing results are overwritten.")
    manifest_path = HERE / "current_configurations.csv"
    configurations = read(manifest_path)
    assert len(configurations) == 162
    cells = core.configurations()
    clusters = pd.read_csv(HERE / "results/clusters.csv", dtype={"cluster_id": str})
    column = dict(zip(cells.cell_id, cells.index))
    cluster_index = dict(zip(clusters.cluster_id, clusters.index))
    sums = np.zeros((335, 162))
    counts = np.zeros((335, 162), dtype=int)
    inputs = {manifest_path.relative_to(ROOT).as_posix(): sha(manifest_path)}
    gold = read(ROOT / "data/tsar2025/tsar2025_test_200.csv")
    tsar = {}
    for row in gold:
        import re
        tsar.setdefault(re.match(r"\d+", row["text_id"]).group(), []).append(row["reference"])
    run_metrics, run_descriptors, run_flags, metadata, flags_items = [], [], [], [], []
    for run_number, config in enumerate(configurations, 1):
        raw_path, score_path = ROOT / config["prediction_path"], ROOT / config["score_path"]
        for path in [raw_path, score_path]:
            inputs[path.relative_to(ROOT).as_posix()] = sha(path)
        raw, scores = read(raw_path), read(score_path)
        test = read(ROOT / f"data/{config['dataset']}/{config['dataset']}_test.csv")
        assert len(raw) == len(scores) == len(test) == int(config["n"])
        i = column[config["cell_id"]]
        refs, descriptor_items, screen = [], [], []
        for row_index, (prediction, score, expected) in enumerate(zip(raw, scores, test)):
            assert prediction["text_id"] == score["text_id"] == expected["text_id"]
            assert prediction["original"] == expected["original"] and prediction["reference"] == expected["reference"]
            if "prediction" in score:
                assert prediction["prediction"] == score["prediction"]
            values = json.loads(score["references_json"]) if score.get("references_json") else (
                tsar[prediction["text_id"]] if config["dataset"] == "tsar2025" else [prediction["reference"]])
            refs.append(values)
            cluster = cluster_index[config["dataset"] + "/" + prediction["text_id"]]
            sums[cluster, i] += float(score["SARI"])
            counts[cluster, i] += 1
            n_source, vocabulary = source_words(prediction["original"])
            output = words(prediction["prediction"])
            assert n_source > 0
            descriptor_items.append(dict(output_words=len(output), compression_ratio=len(output)/n_source,
                                         copy_rate=sum(w.casefold() in vocabulary for w in output)/len(output) if output else 0.0))
            original = legacy.classify_row(dict(dataset=config["dataset"]),
                                           dict(prediction, LEN_PRED=len(prediction["prediction"].split())))
            extra = detectors.extra_flags(prediction["original"], prediction["prediction"], prediction["done_reason"])
            flags = {name: int(original[name]) for name in FLAGS[:3]}
            flags.update({name: int(extra[name]) for name in FLAGS if name in extra})
            flags["endpoint_screen_union"] = int(flags["ended_abruptly"] or flags["stop_no_terminal_punctuation_candidate"])
            screen.append(flags)
            context = {name: config[name] for name in KEYS + ["selection_seed"]}
            meta = dict(**context, row_index=row_index, text_id=prediction["text_id"],
                        done_reason=prediction["done_reason"], generated_tokens=int(prediction["eval_count"]),
                        prompt_eval_count=int(prediction["prompt_eval_count"]), token_capped=int(prediction["done_reason"] == "length"))
            metadata.append(meta)
            flags_items.append(dict(**context, row_index=row_index, text_id=prediction["text_id"], **flags))
        context = {name: config[name] for name in KEYS + ["selection_seed"]}
        result = dict(**context, n=len(raw))
        for metric in METRICS[1:]:
            result[metric] = statistics.mean(float(row[metric]) for row in scores)
        reference_streams = [[r[i] for r in refs] for i in range(len(refs[0]))]
        result["BLEU"] = BLEU().corpus_score([row["prediction"] for row in raw], reference_streams).score
        run_metrics.append(result)
        run_descriptors.append(dict(**context, n=len(raw), **{name: statistics.mean(r[name] for r in descriptor_items) for name in MEASURES}))
        totals = dict(**context, n=len(raw))
        for flag in FLAGS:
            totals[flag + "_n"] = sum(r[flag] for r in screen)
            totals[flag + "_pct"] = 100 * totals[flag + "_n"] / len(raw)
        run_flags.append(totals)
        if run_number % 18 == 0:
            print(f"Recomputed {run_number}/162 configurations.", flush=True)
    assert len(metadata) == 20142 and counts.sum() == 20142
    saved = np.load(HERE / "results/sufficient_statistics.npz")
    np.testing.assert_array_equal(counts, saved["counts"])
    np.testing.assert_allclose(sums, saved["sums"], rtol=0, atol=1e-10)
    table_metrics, descriptors, screening, lengths = [], [], [], []
    seen = list(dict.fromkeys(key(row) for row in run_metrics))
    for cell_key in seen:
        context = dict(zip(KEYS, cell_key))
        metrics = [row for row in run_metrics if key(row) == cell_key]
        desc = [row for row in run_descriptors if key(row) == cell_key]
        flags = [row for row in run_flags if key(row) == cell_key]
        n = len(metrics)
        assert n == (3 if context["strategy"] in ["one", "few_random"] else 1)
        for metric in METRICS:
            table_metrics.append(dict(**context, metric=metric, mean=statistics.mean(r[metric] for r in metrics),
                                      sample_sd=statistics.stdev(r[metric] for r in metrics) if n == 3 else ""))
        descriptor = dict(**context, selections=n)
        for name in MEASURES:
            descriptor[name + "_mean"] = statistics.mean(row[name] for row in desc)
            descriptor[name + "_seed_sd"] = statistics.stdev(row[name] for row in desc) if n == 3 else ""
        descriptors.append(descriptor)
        screened = dict(**context, selections=n)
        for name in FLAGS:
            screened[name + "_mean_pct"] = statistics.mean(row[name + "_pct"] for row in flags)
            screened[name + "_seed_sd_pct"] = statistics.stdev(row[name + "_pct"] for row in flags) if n == 3 else ""
        screening.append(screened)
        tokens = [row["prompt_eval_count"] for row in metadata if key(row) == cell_key]
        lengths.append(dict(**context, n=len(tokens), minimum=min(tokens), median=statistics.median(tokens),
                            maximum=max(tokens), headroom=8192-512-max(tokens)))
    checks = {}
    checks["six_metric_numeric_values"] = compare(table_metrics, read(HERE / "results/six_metric_table_values.csv"), KEYS + ["metric"], ["mean", "sample_sd"])
    checks["descriptor_numeric_values"] = compare(descriptors, read(HERE / "integration/S4_moses_all/descriptors_90_mean_sd.csv"), KEYS,
                                                  [name + suffix for name in MEASURES for suffix in ["_mean", "_seed_sd"]])
    checks["input_length_values"] = compare(lengths, read(HERE / "integration/S5/all_input_lengths_90.csv"), KEYS,
                                            ["n", "minimum", "median", "maximum", "headroom"])
    checks["screening_numeric_values"] = compare(screening, read(HERE / "integration/S7/by_strategy_mean_sd_90.csv"), KEYS,
                                                 [name + suffix for name in FLAGS for suffix in ["_mean_pct", "_seed_sd_pct"]])
    means, covariance = core.fit_clustered(sums, counts)
    np.testing.assert_allclose(covariance, saved["covariance"], rtol=0, atol=1e-12)
    records, weights = pairs.design(cells)
    np.testing.assert_array_equal(weights, np.load(HERE / "results/contrast_weights.npy"))
    degrees = [int(clusters.dataset.isin(cells.loc[w != 0, "dataset"].unique()).sum())-1 for w in weights]
    scalar = records.copy()
    for name, values in core.test_contrasts(means, covariance, weights, degrees).items():
        scalar[name] = values
    scalar["q_bh"] = core.adjust_by_family(scalar.p, scalar.family)
    draws, ci = core.cluster_bootstrap(sums, counts, clusters.dataset.to_numpy(), weights, repetitions=10000, seed=20261104)
    scalar["bootstrap_ci_low"], scalar["bootstrap_ci_high"] = ci
    checks["scalar_values"] = compare(scalar.to_dict("records"), read(HERE / "results/all_scalar_contrasts.csv"),
                                       ["contrast_id", "family"], ["effect", "standard_error", "p", "q_bh", "bootstrap_ci_low", "bootstrap_ci_high"])
    omnibus = pd.DataFrame([dict(term=name, **core.omnibus_test(means, covariance, r, 334)) for name, r in core.omnibus_restrictions(cells)])
    omnibus["q_bh"] = core.adjust_by_family(omnibus.p, ["omnibus_15"]*15)
    checks["wald_values"] = compare(omnibus.to_dict("records"), read(HERE / "results/omnibus_sari.csv"), ["term"], ["F", "p", "q_bh"])
    truncation = []
    for model in ["llama", "mixtral"]:
        group = [row for row in metadata if row["model"] == model]
        capped = sum(row["token_capped"] for row in group)
        truncation.append(dict(model=model, n=len(group), capped=capped, percent=100*capped/len(group)))
    s6 = [row for row in read(HERE / "integration/S6/totals.csv") if row["dataset"] == "all"]
    checks["truncation_values"] = compare(truncation, s6, ["model"], ["n", "capped", "percent"])
    out.mkdir(parents=True)
    for name, data in [("six_metric_table_values.csv", table_metrics), ("descriptors_90_mean_sd.csv", descriptors),
                       ("input_lengths_90.csv", lengths), ("screening_90.csv", screening), ("truncation_totals.csv", truncation)]:
        write(out/name, data)
    for family, name in [("global_14", "global_sari.csv"), ("local_78", "local_sari.csv")]:
        scalar[scalar.family == family].to_csv(out/name, index=False)
    omnibus.to_csv(out/"omnibus_sari.csv", index=False)
    for name, digest in inputs.items():
        assert sha(ROOT/name) == digest
    report = dict(status="reproduced_and_matched", configurations=162, output_rows=20142,
                  source_groups=335, bootstrap_resamples=10000, checks=checks,
                  corpus_BLEU_recomputed=True, other_item_metrics_loaded_from_saved_scores=True,
                  no_inference=True, no_neural_metric_evaluation=True, published_files_unchanged=True)
    (out/"verification.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
