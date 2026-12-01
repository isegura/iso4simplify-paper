"""Audit current runtime input lengths and regenerate S5 without overwriting inputs."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
import statistics
import subprocess
import zipfile

import build_s4_descriptors as base


ROOT = base.ROOT
HERE = Path(__file__).resolve().parent
OLD = ROOT / "experiments/reviewer2_concern4/updated_scope_20261110"
OUT = HERE / "integration/S5"
RETRIEVAL = ROOT / "experiments/reviewer2_concern5/prepared_retrieval_20261102"
PREFLIGHT = ROOT / "experiments/metric_chunk_probe/new_prompts_context/context_check_calibrated"
KEYS = ["model", "dataset", "prompt", "strategy"]
RUN_KEYS = KEYS + ["selection_seed"]


def key(row, fields=KEYS):
    return tuple(str(row[field]) for field in fields)


def snapshot(folder):
    return {p.relative_to(ROOT).as_posix(): base.sha(p)
            for p in sorted(folder.rglob("*")) if p.is_file()}


def public_state():
    folder = ROOT / "publication/iso4simplify-paper"
    prefix = ["git", "-c", f"safe.directory={folder.as_posix()}", "-C", str(folder)]
    return {name: subprocess.check_output(prefix + args, text=True, encoding="utf-8").strip()
            for name, args in [("head", ["rev-parse", "HEAD"]), ("status", ["status", "--porcelain=v1"])]}


def summary(items):
    result = []
    for dataset, model, prompt, strategy in itertools.product(
            base.SIZES, ["llama", "mixtral"], base.PROMPTS, base.STRATEGIES):
        group = [r for r in items if key(r) == (model, dataset, prompt, strategy)]
        values = [int(row["prompt_eval_count"]) for row in group]
        seeds = {str(row["selection_seed"]) for row in group}
        assert seeds == ({"42", "44", "46"} if strategy in ["one", "few_random"] else {"fixed"})
        assert len(values) == base.SIZES[dataset] * len(seeds)
        result.append(dict(dataset=dataset, model=model, prompt=prompt, strategy=strategy,
                           n=len(values), minimum=min(values), median=statistics.median(values),
                           maximum=max(values), headroom=8192 - 512 - max(values)))
    assert len(result) == 90 and sum(r["n"] for r in result) == 20142
    return result


def number(value):
    value = float(value)
    return f"{value:,.0f}" if value.is_integer() else f"{value:,.1f}"


def main():
    if OUT.exists():
        raise FileExistsError(f"Preserve the earlier delivery: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    protected = snapshot(OLD)
    protected.update(snapshot(HERE / "results"))
    for name in ["S4", "S4_moses", "S4_moses_all"]:
        protected.update(snapshot(HERE / "integration" / name))
    public_before = public_state()
    supplement_sha = base.sha(base.SUPPLEMENT)
    source_text = base.SUPPLEMENT.read_text(encoding="utf-8-sig")
    anchor = source_text.index(r"\label{supp:observed_prompt_lengths}")
    section_start = source_text.rfind(r"\section", 0, anchor)
    section_end = source_text.index(r"\section", anchor)
    original_section = source_text[section_start:section_end]
    table_pattern = r"\\begin\{table\}(?:\[[^]]*\])?[\s\S]*?\\end\{table\}"
    original_tables = re.findall(table_pattern, original_section)
    assert len(original_tables) == 2
    labels = [re.search(r"\\label\{([^}]+)\}", table).group(1) for table in original_tables]
    assert labels == ["tab:supp_observed_prompt_lengths", "tab:supp_observed_prompt_lengths_mixtral"]
    old_proof = json.loads((OLD / "verification.json").read_text(encoding="utf-8"))
    old_hashes = {Path(path).as_posix().replace("\\", "/"): digest
                  for path, digest in old_proof["input_sha256"].items()}
    current_proof = json.loads((HERE / "integration/S4/verification.json").read_text(encoding="utf-8"))
    current_hashes = current_proof["source_hashes"]
    inputs = {}

    def checked(path, expected=None):
        path = Path(path)
        relative = path.relative_to(ROOT).as_posix()
        digest = base.sha(path)
        if expected is not None:
            assert digest == expected[relative], relative
        inputs[relative] = digest
        return path

    old_items = base.read(checked(OLD / "per_output_metadata.csv"))
    old_cells = base.read(checked(OLD / "all_input_lengths_90.csv"))
    old_runs = base.read(checked(OLD / "per_run_summary.csv"))
    index_old = {key(row, RUN_KEYS + ["row_index"]): row for row in old_items}
    assert len(old_items) == len(index_old) == 20142 and len(old_runs) == 162
    recalculated_old = summary(old_items)
    assert len(old_cells) == 90
    old_by_key = {key(row): row for row in old_cells}
    for row in recalculated_old:
        prior = old_by_key[key(row)]
        for field in ["n", "minimum", "median", "maximum", "headroom"]:
            assert base.close(row[field], prior[field]), (key(row), field)
    tests = {d: base.read(checked(ROOT / f"data/{d}/{d}_test.csv", current_hashes)) for d in base.SIZES}
    metric_native_rows = base.read(checked(PREFLIGHT / "per_input_token_counts.csv"))
    metric_native = {(r["model"], r["dataset"], r["prompt_type"], int(r["row_index"])): r
                     for r in metric_native_rows}
    assert len(metric_native) == len(metric_native_rows) == 2238
    retrieval_rows = base.read(checked(RETRIEVAL / "token_counts.csv", old_hashes))
    retrieval_native = {(r["model"], r["dataset"], r["prompt"], int(r["row_index"])): r
                        for r in retrieval_rows}
    assert len(retrieval_native) == len(retrieval_rows) == 2238
    items, run_rows, preflight_checks = [], [], []
    replaced_inputs = unchanged_inputs = old_values_verified = 0
    for prior in old_runs:
        model, dataset, prompt, strategy = key(prior)
        seed = "fixed" if prior["selection_seed"] == "fixed" else int(prior["selection_seed"])
        old_path, _ = base.source_paths(model, dataset, prompt, strategy, seed)
        old_raw = base.read(checked(old_path, old_hashes))
        assert len(old_raw) == len(tests[dataset]) == base.SIZES[dataset]
        for i, (raw, test) in enumerate(zip(old_raw, tests[dataset])):
            saved = index_old[key(prior, RUN_KEYS) + (str(i),)]
            assert raw["text_id"] == test["text_id"] == saved["text_id"]
            assert raw["original"] == test["original"] and raw["reference"] == test["reference"]
            assert int(raw["prompt_eval_count"]) == int(saved["prompt_eval_count"])
            assert int(raw["eval_count"]) == int(saved["generated_tokens"])
            assert raw["done_reason"] == saved["done_reason"]
            old_values_verified += 1
        raw_path, current_raw = old_path, old_raw
        if strategy == "few_metric":
            raw_path = ROOT / f"experiments/metric_chunk_probe/runs_context/{model}/{dataset}_{prompt}_few_metric.csv"
            current_raw = base.read(checked(raw_path, current_hashes))
            completion_path = checked(raw_path.with_suffix(".complete.json"), current_hashes)
            completion = json.loads(completion_path.read_text(encoding="utf-8"))
            assert completion["rows"] == base.SIZES[dataset] and completion["csv_sha256"] == base.sha(raw_path)
            assert completion["sha256"] == base.sha(checked(raw_path.with_suffix(".jsonl"), current_hashes))
            replaced_inputs += len(current_raw)
        else:
            checked(raw_path, current_hashes)
            unchanged_inputs += len(current_raw)
        assert len(current_raw) == base.SIZES[dataset]
        current = []
        for i, (raw, test) in enumerate(zip(current_raw, tests[dataset])):
            assert raw["text_id"] == test["text_id"]
            assert raw["original"] == test["original"] and raw["reference"] == test["reference"]
            assert int(raw["row_index"]) == i if "row_index" in raw else True
            tokens = int(raw["prompt_eval_count"])
            assert tokens > 0 and int(raw["num_ctx"]) == 8192 and int(raw["num_predict"]) == 512
            assert raw["done_reason"] in ["length", "stop"]
            if strategy in ["few_metric", "few_retrieval"]:
                native = metric_native[model, dataset, prompt, i] if strategy == "few_metric" else retrieval_native[model, dataset, prompt, i]
                native_count = int(native["input_tokens"] if strategy == "few_metric" else native["prompt_tokens"])
                assert raw["text_id"] == native["text_id"]
                assert tokens == native_count and tokens <= 7616
                if strategy == "few_retrieval":
                    assert tokens == int(raw["preflight_prompt_tokens"])
                preflight_checks.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                             row_index=i, text_id=raw["text_id"], runtime_count=tokens,
                                             native_count=native_count, matched=True))
            updated = dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy, selection_seed=seed,
                           row_index=i, text_id=raw["text_id"], done_reason=raw["done_reason"],
                           generated_tokens=int(raw["eval_count"]), prompt_eval_count=tokens,
                           token_capped=int(raw["done_reason"] == "length"),
                           empty_output=int(not raw["prediction"].strip()), headroom_after_512=8192-512-tokens,
                           prediction_path=raw_path.relative_to(ROOT).as_posix())
            if strategy != "few_metric":
                saved = index_old[key(prior, RUN_KEYS) + (str(i),)]
                for field in ["text_id", "done_reason", "generated_tokens", "prompt_eval_count", "token_capped",
                              "empty_output", "headroom_after_512"]:
                    assert str(updated[field]) == str(saved[field]), (key(prior), i, field)
            items.append(updated)
            current.append(updated)
        values = [r["prompt_eval_count"] for r in current]
        run_rows.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy, selection_seed=seed,
                             n=len(current), prompt_min=min(values), prompt_median=statistics.median(values),
                             prompt_max=max(values), min_headroom_after_512=8192-512-max(values)))
    assert len(items) == old_values_verified == 20142 and len(run_rows) == 162
    assert replaced_inputs == 2238 and unchanged_inputs == 17904
    assert len(preflight_checks) == 4476 and all(r["matched"] for r in preflight_checks)
    rows = summary(items)
    changes = []
    for row in rows:
        prior = old_by_key[key(row)]
        differences = {field: [float(prior[field]), row[field]]
                       for field in ["minimum", "median", "maximum", "headroom"]
                       if not base.close(prior[field], row[field])}
        if row["strategy"] != "few_metric":
            assert not differences
        else:
            changes.append({**{field: row[field] for field in KEYS},
                            **{field + suffix: prior[field] if suffix == "_old" else row[field]
                               for field in ["minimum", "median", "maximum", "headroom"] for suffix in ["_old", "_new"]},
                            "changed_fields": ",".join(differences)})
    assert len(changes) == 18
    maxima = {}
    for model in ["llama", "mixtral"]:
        group = [row for row in rows if row["model"] == model]
        maximum = max(row["maximum"] for row in group)
        maxima[model] = dict(maximum_input_tokens=maximum, minimum_headroom_after_512=8192-512-maximum,
                             previous_maximum=max(int(row["maximum"]) for row in old_cells if row["model"] == model))
    over_budget = sum(row["headroom_after_512"] < 0 for row in items)
    assert over_budget == 0
    OUT.mkdir(parents=True)
    base.write_csv(OUT / "per_output_metadata_20142.csv", items)
    base.write_csv(OUT / "per_run_input_lengths_162.csv", run_rows)
    base.write_csv(OUT / "all_input_lengths_90.csv", rows)
    base.write_csv(OUT / "changed_few_metric_rows.csv", changes)
    base.write_csv(OUT / "runtime_native_comparison_4476.csv", preflight_checks)
    table_blocks, table_checks = [], []
    for model, label in zip(["llama", "mixtral"], labels):
        lines = [r"\begin{table}[!htbp]", r"\centering", r"\scriptsize", r"\setlength{\tabcolsep}{3pt}",
                 r"\caption{Input lengths in tokens for " + base.LABEL[model] + ".}",
                 r"\label{" + label + "}", r"\begin{tabular}{llrrrr}", r"\toprule",
                 r"Prompt & Strategy & Min & Median & Max & Headroom \\", r"\midrule"]
        for dataset_index, dataset in enumerate(base.SIZES):
            if dataset_index:
                lines.append(r"\midrule")
            lines.append(r"\multicolumn{6}{l}{\textbf{" + base.LABEL[dataset] + r"}}\\")
            for prompt, strategy in itertools.product(base.PROMPTS, base.STRATEGIES):
                row = next(r for r in rows if key(r) == (model, dataset, prompt, strategy))
                fields = [base.LABEL[prompt], base.LABEL[strategy]] + [number(row[name]) for name in ["minimum", "median", "maximum", "headroom"]]
                lines.append(" & ".join(fields) + r" \\")
                table_checks.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                         **{name: number(row[name]) for name in ["minimum", "median", "maximum", "headroom"]}))
        lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
        table = "\n".join(lines) + "\n"
        assert r"\rev{" not in table
        base.write_text(OUT / f"S5_tabla_{model}.tex", table)
        table_blocks.append(table)
    all_tables = "\n".join(table_blocks)
    base.write_text(OUT / "S5_tablas_actualizadas.tex", all_tables)
    base.write_csv(OUT / "table_value_verification.csv", table_checks)
    original_summary = re.search(r"\\rev\{All inputs fit[\s\S]*?\}", original_section).group(0)
    new_summary = (
        r"\rev{All inputs fit within this budget according to the token counts reported by Ollama. "
        f"The maximum input length was {maxima['llama']['maximum_input_tokens']:,} tokens for Llama~3.1~8B "
        f"and {maxima['mixtral']['maximum_input_tokens']:,} for Mixtral~8x7B, leaving at least "
        f"{maxima['llama']['minimum_headroom_after_512']:,} and {maxima['mixtral']['minimum_headroom_after_512']:,} "
        r"tokens, respectively, after reserving 512 tokens for generation. Fitting within the context "
        r"budget does not prevent a response from reaching the separate 512-token generation limit.}"
    )
    cursor = iter(table_blocks)
    new_section = re.sub(table_pattern, lambda _: next(cursor), original_section)
    new_section = new_section.replace(original_summary, new_summary, 1).rstrip() + "\n"
    base.write_text(OUT / "S5_seccion_actualizada.tex", new_section)
    displayed = 0
    for model in ["llama", "mixtral"]:
        table = (OUT / f"S5_tabla_{model}.tex").read_text(encoding="utf-8")
        records = [line for line in table.splitlines() if " & " in line and "Prompt &" not in line]
        assert len(records) == 45
        for line, (dataset, prompt, strategy) in zip(records, itertools.product(base.SIZES, base.PROMPTS, base.STRATEGIES)):
            row = next(r for r in rows if key(r) == (model, dataset, prompt, strategy))
            actual = [cell.strip() for cell in line.split(r"\\")[0].split("&")][2:]
            expected = [number(row[name]) for name in ["minimum", "median", "maximum", "headroom"]]
            assert actual == expected
            displayed += len(actual)
    assert displayed == 360
    maximum_unchanged = all(value["maximum_input_tokens"] == value["previous_maximum"] for value in maxima.values())
    base.write_text(OUT / "cambios_texto.txt",
                    "S5 - INPUT LENGTH ANALYSIS\n\n"
                    "Sustituir las dos tablas. Solo cambian las 18 filas few-metric; las otras "
                    "72 filas conservan sus valores. Las tablas no llevan rev en celdas ni titulos.\n\n"
                    + ("Los maximos por modelo y sus margenes NO cambian; el parrafo final puede mantenerse.\n"
                       if maximum_unchanged else "Cambian los maximos por modelo: sustituir el parrafo siguiente.\n")
                    + "\nTEXTO ANTIGUO:\n" + original_summary + "\n\nTEXTO VIGENTE:\n" + new_summary + "\n\n"
                    "Estas longitudes usan los tokens nativos de cada modelo reportados por Ollama. "
                    "El uso de Moses para los descriptores de S4 no afecta a S5.\n"
                    "Se verifican los 2,238 nuevos conteos few-metric y los 2,238 retrieval "
                    "frente a sus conteos nativos anteriores a la generacion.\n")
    validation = OUT / "latex_validation"
    validation.mkdir()
    base.write_text(validation / "main.tex",
                    "\\documentclass[11pt]{article}\n\\usepackage[a4paper,margin=1in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n\\usepackage{booktabs}\n"
                    "\\newcommand{\\rev}[1]{#1}\n\\setcounter{section}{4}\n\\begin{document}\n"
                    "\\input{../S5_seccion_actualizada.tex}\n\\end{document}\n")
    for path, digest in inputs.items():
        assert base.sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert base.sha(ROOT / path) == digest, path
    assert base.sha(base.SUPPLEMENT) == supplement_sha
    assert public_state() == public_before
    proof = dict(status="complete", configurations=162, input_rows=20142, summary_rows=90,
                 replaced_metric_configurations=18, replaced_input_rows=2238,
                 original_metadata_rows_reproduced=old_values_verified, unchanged_input_rows=17904,
                 unchanged_summary_rows=72, runtime_native_matches=4476,
                 metric_runtime_native_matches=2238, retrieval_runtime_native_matches=2238,
                 inputs_exceeding_context_after_output_reserve=over_budget, model_maxima=maxima,
                 maxima_and_minimum_headroom_unchanged=maximum_unchanged,
                 displayed_numeric_cells_verified=displayed,
                 previous_artifacts_preserved=True, public_repository_unchanged=True,
                 supplied_supplement_unchanged=True, new_inference_calls=0,
                 generator_file=Path(__file__).relative_to(ROOT).as_posix(), generator_sha256=base.sha(__file__),
                 source_supplement=str(base.SUPPLEMENT), source_supplement_sha256=supplement_sha,
                 source_hashes=inputs, protected_hashes=protected,
                 output_hashes={p.relative_to(OUT).as_posix(): base.sha(p)
                                for p in sorted(OUT.rglob("*")) if p.is_file()})
    base.dump(OUT / "verification.json", proof)
    base.write_text(OUT / "LEEME.txt",
                    "S5 - LONGITUDES DE ENTRADA ACTUALES\n\n"
                    "Tablas: S5_tablas_actualizadas.tex\nSeccion: S5_seccion_actualizada.tex\n"
                    "Cambios de texto: cambios_texto.txt\n\n"
                    "Solo se sustituyen las 18 configuraciones few-metric por las ejecuciones nuevas.\n"
                    "Para one-shot y random few-shot se agrupan los conteos individuales de las tres "
                    "semillas antes de obtener minimos, medianas y maximos.\n"
                    "Se conservan las tablas con 45 filas por modelo y las etiquetas existentes.\n"
                    "No se modifica el suplemento suministrado ni el repositorio publico.\n")
    archive = OUT / "S5_actualizado.zip"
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
