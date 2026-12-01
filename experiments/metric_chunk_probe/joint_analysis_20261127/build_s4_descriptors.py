"""Recalculate S4 with the current few-metric runs; preserve every earlier input."""

from __future__ import annotations

import ast
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import statistics
import zipfile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
OLD = ROOT / "experiments/reviewer2_concern3/integration_20261112"
OUT = HERE / "integration/S4"
SUPPLEMENT = Path(r"C:\Users\isegu\Downloads\supplementary_material.tex")
HELPER = ROOT / "experiments/reviewer2_concern2/evaluate_descriptors.py"
MEASURES = ["output_words", "compression_ratio", "copy_rate"]
SIZES = {"cochrane": 125, "plaba": 148, "tsar2025": 100}
PROMPTS = ["minimal", "iso", "iso_examples"]
STRATEGIES = ["zero", "one", "few_random", "few_metric", "few_retrieval"]
LABEL = {
    "llama": r"Llama~3.1~8B", "mixtral": r"Mixtral~8x7B",
    "cochrane": "Cochrane", "plaba": "PLABA", "tsar2025": r"TSAR~2025",
    "minimal": "Baseline", "iso": "ISO", "iso_examples": "ISO+examples",
    "zero": "zero", "one": "one", "few_random": "few-random",
    "few_metric": "few-metric", "few_retrieval": "few-retrieval",
}
FORMATS = [("output_words", 1, 1), ("compression_ratio", 3, 1), ("copy_rate", 1, 100)]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    with Path(path).open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_text(path, text):
    with Path(path).open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def dump(path, value):
    write_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def close(actual, expected):
    return math.isclose(float(actual), float(expected), rel_tol=0, abs_tol=1e-12)


def source_paths(model, dataset, prompt, strategy, seed):
    short = "llama3_1_8b" if model == "llama" else "mixtral_latest"
    name = f"predictions_{short}_{dataset}_{prompt}_{strategy}.csv"
    items = f"{dataset}_{prompt}_{strategy}_items.csv"
    if strategy == "few_retrieval":
        folder = ROOT / "experiments/reviewer2_concern5/prepared_retrieval_20261102"
        return folder / "predictions" / model / name, folder / "evaluation" / model / items
    if seed != "fixed":
        base = ROOT / "experiments/reviewer2_concern2"
        raw = ROOT / f"outputs/{model}_512" / name if seed == 42 else base / f"predictions/{model}/seed_{seed}" / name
        return raw, base / f"evaluation/descriptors/{model}/seed_{seed}" / items
    return ROOT / f"outputs/{model}_512" / name, ROOT / f"experiments/reviewer2_concern3/evaluation/historical_fixed/items/{model}" / items


def field(row, key):
    value = row.get(key, "")
    return float(value) if value != "" else None


def main():
    if OUT.exists():
        raise FileExistsError(f"Preserve existing delivery: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    protected = {p.relative_to(ROOT).as_posix(): sha(p) for p in OLD.rglob("*") if p.is_file()}
    protected.update({p.relative_to(ROOT).as_posix(): sha(p) for p in (HERE / "results").iterdir() if p.is_file()})
    for filename in ["README.md", "RESULTS_GUIDE.md", "release_manifest.json", "qualitative_revision_verification.json"]:
        p = ROOT / "publication/iso4simplify-paper" / filename
        if p.exists():
            protected[p.relative_to(ROOT).as_posix()] = sha(p)
    supplement_hash = sha(SUPPLEMENT)
    original = SUPPLEMENT.read_text(encoding="utf-8-sig")
    anchor = original.index(r"\label{supp:output_characteristics}")
    section_start = original.rfind(r"\section", 0, anchor)
    section_end = original.index(r"\section", anchor + 1)
    section = original[section_start:section_end]
    table_pattern = r"\\begin\{table\}(?:\[[^]]*\])?[\s\S]*?\\end\{table\}"
    original_tables = re.findall(table_pattern, section)
    assert len(original_tables) == 6
    expected_order = [(m, d) for m in ["llama", "mixtral"] for d in SIZES]
    assert [re.search(r"\\label\{([^}]+)\}", t).group(1) for t in original_tables] == [
        f"tab:descriptors_{d}_{m}" for m, d in expected_order]

    old_proof = json.loads((OLD / "verification.json").read_text(encoding="utf-8"))
    hashes = {}
    for name, expected in old_proof["source_sha256"].items():
        p = ROOT / name
        assert sha(p) == expected, name
        hashes[name] = expected
    for p in [HELPER, OLD / "verification.json", OLD / "per_selection_descriptors_162.csv",
              OLD / "descriptors_90_mean_sd.csv", HERE / "results/complete.json"]:
        hashes[p.relative_to(ROOT).as_posix()] = sha(p)
    certified = json.loads((HERE / "results/complete.json").read_text(encoding="utf-8"))
    expected_current = {Path(k).as_posix(): v for k, v in certified["input_hashes"].items()}

    def source(path):
        key = Path(path).relative_to(ROOT).as_posix()
        digest = sha(path)
        if key in expected_current:
            assert digest == expected_current[key], key
        hashes[key] = digest
        return Path(path)

    # Execute only the original pure measurement function, without importing its runners.
    node = next(n for n in ast.parse(HELPER.read_text(encoding="utf-8")).body
                if isinstance(n, ast.FunctionDef) and n.name == "measures")
    namespace = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(HELPER), "exec"), namespace)
    measure = namespace["measures"]
    old_runs = read(OLD / "per_selection_descriptors_162.csv")
    old_cells = read(OLD / "descriptors_90_mean_sd.csv")
    assert len(old_runs) == 162 and len(old_cells) == 90
    cell_keys = ["model", "dataset", "prompt", "strategy"]
    old_by_key = {tuple(r[k] for k in cell_keys): r for r in old_cells}
    gold = read(source(ROOT / "data/tsar2025/tsar2025_test_200.csv"))
    refs = {}
    for r in gold:
        key = re.match(r"^\d+", r["text_id"]).group(0)
        refs.setdefault(key, []).append(r["reference"])
    assert len(refs) == 100 and all(len(v) == 2 for v in refs.values())
    tests = {d: read(source(ROOT / f"data/{d}/{d}_test.csv")) for d in SIZES}
    runs, item_rows, changed_runs = [], [], []
    original_items_verified = replaced_items = retained_runs = 0

    for prior in old_runs:
        model, dataset, prompt, strategy = [prior[k] for k in cell_keys]
        seed = "fixed" if prior["selection_seed"] == "fixed" else int(prior["selection_seed"])
        raw_path, saved_path = source_paths(model, dataset, prompt, strategy, seed)
        raw = read(source(raw_path))
        saved = read(source(saved_path))
        test = tests[dataset]
        assert len(raw) == len(saved) == len(test) == SIZES[dataset]
        prior_values = []
        for index, (r, s, t) in enumerate(zip(raw, saved, test)):
            assert r["text_id"] == s["text_id"] == t["text_id"]
            assert r["original"] == t["original"] and r["reference"] == t["reference"]
            assert int(s["row_index"]) == index
            references = refs[r["text_id"]] if dataset == "tsar2025" else [t["reference"]]
            value = measure(r["original"], r["prediction"], references)
            assert int(s["LEN_COMPLEX"]) == value["LEN_COMPLEX"] and int(s["LEN_PRED"]) == value["LEN_PRED"]
            for key in ["compression_ratio", "copy_rate"]:
                assert close(value[key], s[key]), (raw_path, index, key)
            prior_values.append(dict(output_words=value["LEN_PRED"],
                                     compression_ratio=value["compression_ratio"], copy_rate=value["copy_rate"]))
        for key in MEASURES:
            assert close(statistics.mean(v[key] for v in prior_values), prior[key]), (raw_path, key)
        original_items_verified += len(raw)

        current_path = raw_path
        if strategy == "few_metric":
            current_path = source(ROOT / f"experiments/metric_chunk_probe/runs_context/{model}/{dataset}_{prompt}_few_metric.csv")
            complete_path = source(current_path.with_suffix(".complete.json"))
            completion = json.loads(complete_path.read_text(encoding="utf-8"))
            assert completion["rows"] == SIZES[dataset] and completion["csv_sha256"] == sha(current_path)
            current_jsonl = source(current_path.with_suffix(".jsonl"))
            assert completion["sha256"] == sha(current_jsonl)
            raw = read(current_path)
            evaluated_path = source(ROOT / f"experiments/metric_chunk_probe/evaluation_six_metrics/{model}/{dataset}_{prompt}_few_metric_items.csv")
            evaluated = read(evaluated_path)
            evaluation_metadata = source(evaluated_path.with_name(evaluated_path.name.replace("_items.csv", ".json")))
            metadata = json.loads(evaluation_metadata.read_text(encoding="utf-8"))
            assert metadata["items_sha256"] == sha(evaluated_path)
            assert len(raw) == len(evaluated) == SIZES[dataset]
            for index, (r, e, t) in enumerate(zip(raw, evaluated, test)):
                assert r["text_id"] == e["text_id"] == t["text_id"]
                assert int(e["row_index"]) == index and r["prediction"] == e["prediction"]
                assert r["original"] == t["original"] and r["reference"] == t["reference"]
            replaced_items += len(raw)
        else:
            retained_runs += 1

        values = []
        for index, (r, t) in enumerate(zip(raw, test)):
            references = refs[r["text_id"]] if dataset == "tsar2025" else [t["reference"]]
            value = measure(r["original"], r["prediction"], references)
            values.append(dict(output_words=value["LEN_PRED"],
                               compression_ratio=value["compression_ratio"], copy_rate=value["copy_rate"]))
            item_rows.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                  selection_seed=seed, row_index=index, text_id=r["text_id"], **value))
        current = dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy, selection_seed=seed,
                       n=len(raw), **{key: statistics.mean(v[key] for v in values) for key in MEASURES})
        if strategy != "few_metric":
            for key in MEASURES:
                assert close(current[key], prior[key]), (model, dataset, prompt, strategy, key)
        else:
            changed_runs.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                     prediction_path=current_path.relative_to(ROOT).as_posix(),
                                     **{f"{key}_{version}": float(prior[key]) if version == "old" else current[key]
                                        for key in MEASURES for version in ["old", "new"]}))
        runs.append(current)
    assert len(runs) == 162 and len(item_rows) == original_items_verified == 20142
    assert replaced_items == 2238 and retained_runs == 144 and len(changed_runs) == 18

    rows, numeric_checks, changes = [], [], []
    for model, dataset, prompt, strategy in itertools.product(["llama", "mixtral"], SIZES, PROMPTS, STRATEGIES):
        key = (model, dataset, prompt, strategy)
        group = [r for r in runs if tuple(r[k] for k in cell_keys) == key]
        assert len(group) == (3 if strategy in ["one", "few_random"] else 1)
        row = dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                   selections=len(group), n_per_selection=SIZES[dataset])
        prior = old_by_key[key]
        for metric in MEASURES:
            row[metric + "_mean"] = statistics.mean(r[metric] for r in group)
            row[metric + "_seed_sd"] = statistics.stdev(r[metric] for r in group) if len(group) == 3 else ""
            if strategy != "few_metric":
                assert close(row[metric + "_mean"], prior[metric + "_mean"]), (key, metric)
                if len(group) == 3:
                    assert close(row[metric + "_seed_sd"], prior[metric + "_seed_sd"]), (key, metric, "sd")
        rows.append(row)
    assert len(rows) == 90
    by_key = {tuple(r[k] for k in cell_keys): r for r in rows}
    ranges = {d: [min(r["compression_ratio_mean"] for r in rows if r["dataset"] == d),
                  max(r["compression_ratio_mean"] for r in rows if r["dataset"] == d)] for d in SIZES}
    assert all(r["compression_ratio_mean"] < 1 for r in rows)
    copy_comparisons = []
    for r in rows:
        if r["prompt"] != "iso_examples":
            continue
        baseline = by_key[(r["model"], r["dataset"], "minimal", r["strategy"])]
        copy_comparisons.append(dict(model=r["model"], dataset=r["dataset"], strategy=r["strategy"],
                                     iso_examples=r["copy_rate_mean"], baseline=baseline["copy_rate_mean"],
                                     iso_examples_higher=r["copy_rate_mean"] > baseline["copy_rate_mean"]))
    assert len(copy_comparisons) == 30 and all(r["iso_examples_higher"] for r in copy_comparisons)

    OUT.mkdir(parents=True)
    write_csv(OUT / "per_item_descriptors_20142.csv", item_rows)
    write_csv(OUT / "per_selection_descriptors_162.csv", runs)
    write_csv(OUT / "descriptors_90_mean_sd.csv", rows)
    write_csv(OUT / "changed_metric_rows.csv", changed_runs)
    write_csv(OUT / "lexical_copy_comparisons.csv", copy_comparisons)
    table_blocks = []
    table_files = []
    for number, ((model, dataset), original_table) in enumerate(zip(expected_order, original_tables), 1):
        table = [r"\begin{table}[H]", r"\centering", r"\small",
                 r"\caption{Output characteristics for " + LABEL[model] + " on " + LABEL[dataset] + ".}",
                 r"\label{tab:descriptors_" + dataset + "_" + model + "}",
                 r"\begin{tabular}{llrrr}", r"\toprule",
                 r"Prompt & Strategy & Words & Compression & Lexical overlap (\%) \\", r"\midrule"]
        old_lines = [line for line in original_table.splitlines() if "&" in line and "Prompt &" not in line]
        assert len(old_lines) == 15
        for index, (prompt, strategy) in enumerate(itertools.product(PROMPTS, STRATEGIES)):
            if index and index % 5 == 0:
                table.append(r"\midrule")
            key = (model, dataset, prompt, strategy)
            row, prior = by_key[key], old_by_key[key]
            old_fields = old_lines[index].split(r"\\")[0].split("&")
            assert len(old_fields) == 5
            fields = [LABEL[prompt], LABEL[strategy]]
            for col, (metric, digits, scale) in enumerate(FORMATS, 2):
                value = row[metric + "_mean"]
                shown = f"{value*scale:,.{digits}f}"
                if row["selections"] == 3:
                    shown += r" $\pm$ " + f"{row[metric+'_seed_sd']*scale:,.{digits}f}"
                old_shown = f"{float(prior[metric+'_mean'])*scale:,.{digits}f}"
                parsed = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", old_fields[col])
                assert parsed[0] == old_shown, (key, metric, parsed, old_shown)
                if row["selections"] == 3:
                    assert parsed[1] == f"{float(prior[metric+'_seed_sd'])*scale:,.{digits}f}"
                if strategy == "few_metric":
                    changes.append(dict(model=model, dataset=dataset, prompt=prompt, metric=metric,
                                        old_display=old_shown, new_display=shown,
                                        display_changed=old_shown != shown))
                fields.append(shown)
                numeric_checks.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                           metric=metric, display=shown))
            table.append(" & ".join(fields) + r" \\")
        table.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}", ""])
        block = "\n".join(table)
        assert r"\rev{" not in block
        name = f"{number:02d}_{dataset}_{model}.tex"
        write_text(OUT / name, block)
        table_files.append(name)
        table_blocks.append(block)
    assert len(numeric_checks) == 270 and len(changes) == 54
    write_csv(OUT / "displayed_value_changes.csv", changes)
    write_csv(OUT / "table_value_verification.csv", numeric_checks)
    all_tables = "\n\n".join(table_blocks) + "\n"
    write_text(OUT / "S4_tablas_actualizadas.tex", all_tables)
    prose = re.sub(table_pattern, "[TABLE]", section)
    compression_old = re.search(r"\\rev\{All configurations have mean compression ratios below 1[\s\S]*?\}", prose).group(0)
    compression_new = (
        r"\rev{All configurations have mean compression ratios below 1, indicating shorter outputs "
        r"than source texts on average. Compression is strongest on Cochrane, with ratios ranging "
        f"from {ranges['cochrane'][0]:.3f} to {ranges['cochrane'][1]:.3f} across both models, compared "
        f"with {ranges['plaba'][0]:.3f}--{ranges['plaba'][1]:.3f} on PLABA and "
        f"{ranges['tsar2025'][0]:.3f}--{ranges['tsar2025'][1]:.3f} on TSAR~2025. "
        r"These differences describe changes in length, rather than improvements in simplification quality.}")
    cursor = iter(table_blocks)
    updated_section = re.sub(table_pattern, lambda _: next(cursor), section)
    updated_section = updated_section.replace(compression_old, compression_new, 1)
    # The next section's editorial comment belongs outside this replacement.
    updated_section = re.sub(r"\s*% Concern 4\s*$", "\n", updated_section)
    write_text(OUT / "S4_seccion_actualizada.tex", updated_section.rstrip() + "\n")
    write_text(OUT / "cambios_texto.txt",
               "S4: CAMBIOS NECESARIOS\n\n"
               "Las definiciones y el procedimiento de agregacion se mantienen.\n"
               "Sustituir las seis tablas; sus etiquetas y orden se conservan.\n"
               "Las tablas nuevas no contienen rev en titulos ni celdas; los titulos se han abreviado.\n\n"
               "PARRAFO ANTIGUO (buscar este texto):\n" + compression_old + "\n\n"
               "PARRAFO NUEVO:\n" + compression_new + "\n\n"
               "El parrafo que afirma mayor copia lexica para ISO+examples que para Baseline sigue siendo cierto "
               "en las 30 comparaciones y puede mantenerse.\n")
    validation = OUT / "latex_validation"
    validation.mkdir()
    write_text(validation / "main.tex",
               "\\documentclass[11pt]{article}\n"
               "\\usepackage[a4paper,margin=1in]{geometry}\n"
               "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n"
               "\\usepackage{booktabs,float}\n"
               "\\newcommand{\\rev}[1]{#1}\n"
               "\\setcounter{section}{3}\n"
               "\\begin{document}\n\\input{../S4_seccion_actualizada.tex}\n\\end{document}\n")
    for path, digest in hashes.items():
        assert sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert sha(ROOT / path) == digest, path
    assert sha(SUPPLEMENT) == supplement_hash
    proof = dict(
        status="complete", configurations=162, evaluated_rows=20142, reported_rows=90,
        replaced_metric_configurations=18, replaced_output_rows=2238,
        original_item_descriptors_verified=original_items_verified,
        unchanged_configurations_verified=144, unchanged_reported_rows_verified=72,
        displayed_means_verified=270, displayed_standard_deviations_verified=108,
        changed_metric_display_cells=sum(r["display_changed"] for r in changes),
        compression_ranges=ranges, iso_examples_copy_rate_higher_than_baseline=30,
        lexical_copy_comparisons=30, input_files_unchanged=True,
        supplied_supplement_unchanged=True, previous_s4_preserved=True,
        public_repository_unchanged=True, new_inference_calls=0, new_semantic_metric_evaluations=0,
        word_tokenization="Whitespace splitting; case and punctuation preserved.",
        compression="Mean of item-level output/source word-count ratios.",
        copy_rate="Mean of item-level proportions; repeated output tokens count separately.",
        standard_deviation="Sample SD of three per-selection means for one-shot and random few-shot.",
        source_supplement=str(SUPPLEMENT), source_supplement_sha256=supplement_hash,
        source_hashes=hashes, protected_hashes=protected,
        output_hashes={p.relative_to(OUT).as_posix(): sha(p) for p in sorted(OUT.rglob("*")) if p.is_file()})
    dump(OUT / "verification.json", proof)
    write_text(OUT / "LEEME.txt",
               "S4 - OUTPUT CHARACTERISTICS\n\n"
               f"Tablas completas: {OUT / 'S4_tablas_actualizadas.tex'}\n"
               f"Seccion completa: {OUT / 'S4_seccion_actualizada.tex'}\n"
               f"Cambio de texto antiguo/nuevo: {OUT / 'cambios_texto.txt'}\n\n"
               "Se recalculan las 18 configuraciones few-metric con las generaciones actuales.\n"
               "Las 144 configuraciones restantes y sus 72 filas agregadas conservan sus valores.\n"
               "No se modifica el suplemento suministrado ni se publica ningun archivo.\n"
               "Los CSV incluyen los 20,142 valores por item, 162 resumenes por seleccion y 90 filas finales.\n"
               "Las tablas requieren booktabs y float, presentes en el suplemento suministrado.\n")
    archive = OUT / "S4_actualizado.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted(OUT.rglob("*")):
            if path.is_file() and path != archive:
                z.write(path, path.relative_to(OUT).as_posix())
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
    print(json.dumps({k: v for k, v in proof.items()
                      if k not in ["source_hashes", "protected_hashes", "output_hashes"]}, indent=2))


if __name__ == "__main__":
    main()
