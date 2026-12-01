"""Apply unchanged screening rules to current outputs; regenerate S7 separately."""

from __future__ import annotations

import importlib.util
import itertools
import json
from pathlib import Path
import re
import statistics
import zipfile

import build_s5_input_lengths as audit


base = audit.base
ROOT = base.ROOT
HERE = Path(__file__).resolve().parent
OLD = ROOT / "experiments/reviewer2_concern7/integration_20261112"
SOURCE = HERE / "integration/S5"
OUT = HERE / "integration/S7"
KEYS = audit.KEYS
RUN_KEYS = audit.RUN_KEYS
FLAGS = ["empty_prediction", "reached_generation_limit", "ended_abruptly",
         "stop_no_terminal_punctuation_candidate", "endpoint_screen_union", "preamble_candidate",
         "list_markers_present", "two_or_more_list_markers", "acronym_without_detected_expansion_candidate",
         "new_acronym_without_detected_expansion_candidate", "source_copied_verbatim"]
DISPLAY = [("preamble_candidate", "Preamble"), ("list_markers_present", "Lists"),
           ("acronym_without_detected_expansion_candidate", "Acronyms"), ("endpoint_screen_union", "Endings")]
DETECTORS = ROOT / "experiments/reviewer2_concern7/detectors.py"
LEGACY = ROOT / "generate_systematic_error_analysis_512.py"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def aggregate(items):
    groups = {}
    for row in items:
        groups.setdefault(audit.key(row, RUN_KEYS), []).append(row)
    runs = []
    for key, group in groups.items():
        row = dict(zip(RUN_KEYS, key), n=len(group))
        assert len(group) == base.SIZES[row["dataset"]]
        for flag in FLAGS:
            row[flag + "_n"] = sum(int(r[flag]) for r in group)
            row[flag + "_pct"] = 100 * row[flag + "_n"] / len(group)
        runs.append(row)
    assert len(runs) == 162 and sum(r["n"] for r in runs) == 20142
    cells = []
    for model, dataset, prompt, strategy in itertools.product(
            ["llama", "mixtral"], base.SIZES, base.PROMPTS, base.STRATEGIES):
        group = [r for r in runs if audit.key(r) == (model, dataset, prompt, strategy)]
        assert len(group) == (3 if strategy in ["one", "few_random"] else 1)
        row = dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy, selections=len(group))
        for flag in FLAGS:
            row[flag + "_mean_pct"] = statistics.mean(r[flag + "_pct"] for r in group)
            row[flag + "_seed_sd_pct"] = statistics.stdev(r[flag + "_pct"] for r in group) if len(group) == 3 else ""
        cells.append(row)
    totals = []
    for model in ["llama", "mixtral"]:
        group = [row for row in items if row["model"] == model]
        assert len(group) == 10071
        total = dict(model=model, n=len(group))
        for flag in FLAGS:
            total[flag + "_n"] = sum(int(r[flag]) for r in group)
            total[flag + "_pct"] = 100 * total[flag + "_n"] / len(group)
        totals.append(total)
    return runs, cells, totals


def display(row, flag):
    text = f"{float(row[flag + '_mean_pct']):.1f}"
    if int(row["selections"]) == 3:
        text += r" $\pm$ " + f"{float(row[flag + '_seed_sd_pct']):.1f}"
    return text


def main():
    if OUT.exists():
        raise FileExistsError(f"Preserve the earlier delivery: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    protected = audit.snapshot(OLD)
    protected.update(audit.snapshot(HERE / "results"))
    for name in ["S4", "S4_moses", "S4_moses_all", "S5", "S6"]:
        protected.update(audit.snapshot(HERE / "integration" / name))
    public_before = audit.public_state()
    supplement_hash = base.sha(base.SUPPLEMENT)
    source_text = base.SUPPLEMENT.read_text(encoding="utf-8-sig")
    anchor = source_text.index(r"\label{supp:automatic_screening}")
    begin = source_text.rfind(r"\section", 0, anchor)
    end = source_text.index(r"\section", anchor)
    old_section = source_text[begin:end]
    table_pattern = r"\\begin\{table\}(?:\[[^]]*\])?[\s\S]*?\\end\{table\}"
    old_tables = re.findall(table_pattern, old_section)
    order = list(itertools.product(["llama", "mixtral"], base.SIZES))
    assert len(old_tables) == len(order) == 6
    assert [re.search(r"\\label\{([^}]+)\}", table).group(1) for table in old_tables] == [
        f"tab:screening_{dataset}_{model}" for model, dataset in order]
    source_proof = json.loads((SOURCE / "verification.json").read_text(encoding="utf-8"))
    old_proof = json.loads((OLD / "verification.json").read_text(encoding="utf-8"))
    assert base.sha(DETECTORS) == old_proof["detector_sha256"]
    assert base.sha(LEGACY) == old_proof["legacy_rule_sha256"]
    detectors = load_module("current_screening_detectors", DETECTORS)
    legacy = load_module("current_legacy_screening", LEGACY)
    inputs = {}

    def checked(path, expected=None):
        path = Path(path)
        relative = path.relative_to(ROOT).as_posix()
        digest = base.sha(path)
        if expected is not None:
            assert digest == expected[relative], relative
        inputs[relative] = digest
        return path

    metadata_path = checked(SOURCE / "per_output_metadata_20142.csv")
    assert base.sha(metadata_path) == source_proof["output_hashes"][metadata_path.name]
    for name, digest in source_proof["source_hashes"].items():
        assert base.sha(ROOT / name) == digest, name
        inputs[name] = digest
    for path in [SOURCE / "verification.json", OLD / "verification.json", DETECTORS, LEGACY]:
        checked(path)
    metadata = base.read(metadata_path)
    old_items = base.read(checked(OLD / "all_20142_flags.csv"))
    old_runs = base.read(checked(OLD / "by_configuration_seed_162.csv"))
    old_cells = base.read(checked(OLD / "by_strategy_mean_sd_90.csv"))
    old_totals = base.read(checked(OLD / "by_model.csv"))
    old_index = {audit.key(r, RUN_KEYS + ["row_index"]): r for r in old_items}
    assert len(metadata) == len(old_items) == len(old_index) == 20142
    replay_runs, replay_cells, replay_totals = aggregate(old_items)
    for replay, saved in [(replay_runs, old_runs), (replay_cells, old_cells), (replay_totals, old_totals)]:
        fields = RUN_KEYS if len(saved) == 162 else KEYS if len(saved) == 90 else ["model"]
        saved_index = {audit.key(row, fields): row for row in saved}
        assert len(replay) == len(saved_index)
        for row in replay:
            expected = saved_index[audit.key(row, fields)]
            for name, value in row.items():
                if name in fields:
                    assert str(value) == str(expected[name])
                elif value != "":
                    assert base.close(value, expected[name]), (fields, name)
                else:
                    assert expected[name] == ""
    by_old_key = {audit.key(row): row for row in old_cells}
    # Verify the supplied table values against the older artifact before replacing it.
    for (model, dataset), table in zip(order, old_tables):
        data_lines = [line for line in table.splitlines() if " & " in line and "Prompt &" not in line]
        assert len(data_lines) == 15
        for line, (prompt, strategy) in zip(data_lines, itertools.product(base.PROMPTS, base.STRATEGIES)):
            row = by_old_key[model, dataset, prompt, strategy]
            clean = re.sub(r"\\rev\{([^{}]*)\}", r"\1", line)
            columns = [field.strip() for field in clean.split(r"\\")[0].split("&")]
            assert len(columns) == 6
            for cell, (flag, _) in zip(columns[2:], DISPLAY):
                assert cell == display(row, flag), (model, dataset, prompt, strategy, flag)

    cache, items = {}, []
    unchanged_items = replaced_items = 0
    for index, meta in enumerate(metadata, 1):
        path = ROOT / meta["prediction_path"]
        relative = path.relative_to(ROOT).as_posix()
        if relative not in cache:
            cache[relative] = base.read(checked(path, source_proof["source_hashes"]))
        raw = cache[relative][int(meta["row_index"])]
        assert raw["text_id"] == meta["text_id"] and raw["done_reason"] == meta["done_reason"]
        assert int(raw["prompt_eval_count"]) == int(meta["prompt_eval_count"])
        # Preserve the pre-existing short-ending heuristic exactly. Moses changes
        # the S4 descriptors, not the definition of these S7 screening rules.
        original = legacy.classify_row(dict(dataset=meta["dataset"]),
                                       dict(raw, LEN_PRED=len(raw["prediction"].split())))
        extra = detectors.extra_flags(raw["original"], raw["prediction"], raw["done_reason"])
        flags = {name: int(original[name]) for name in ["empty_prediction", "reached_generation_limit", "ended_abruptly"]}
        flags.update({name: int(extra[name]) for name in FLAGS if name in extra})
        flags["endpoint_screen_union"] = int(flags["ended_abruptly"] or flags["stop_no_terminal_punctuation_candidate"])
        assert set(flags) == set(FLAGS)
        assert flags["reached_generation_limit"] == int(meta["token_capped"])
        assert not (flags["reached_generation_limit"] and flags["endpoint_screen_union"])
        row = {name: meta[name] for name in RUN_KEYS + ["row_index", "text_id"]}
        row.update({name: flags[name] for name in FLAGS})
        if row["strategy"] != "few_metric":
            previous = old_index[audit.key(row, RUN_KEYS + ["row_index"])]
            assert row["text_id"] == previous["text_id"]
            assert all(row[name] == int(previous[name]) for name in FLAGS)
            unchanged_items += 1
        else:
            replaced_items += 1
        items.append(row)
        if index % 5000 == 0:
            print(f"Screened {index}/20142 outputs.", flush=True)
    assert len(items) == 20142 and len(cache) == 162
    assert unchanged_items == 17904 and replaced_items == 2238
    runs, cells, totals = aggregate(items)
    by_key = {audit.key(row): row for row in cells}
    for row in cells:
        if row["strategy"] != "few_metric":
            prior = by_old_key[audit.key(row)]
            for flag in FLAGS:
                assert base.close(row[flag + "_mean_pct"], prior[flag + "_mean_pct"])
                if int(row["selections"]) == 3:
                    assert base.close(row[flag + "_seed_sd_pct"], prior[flag + "_seed_sd_pct"])
    s6_path = checked(HERE / "integration/S6/totals.csv")
    s6 = base.read(s6_path)
    for row in totals:
        truncation = next(r for r in s6 if r["model"] == row["model"] and r["dataset"] == "all")
        assert row["reached_generation_limit_n"] == int(truncation["capped"])
        assert row["n"] == int(truncation["n"])

    OUT.mkdir(parents=True)
    base.write_csv(OUT / "all_20142_flags.csv", items)
    base.write_csv(OUT / "by_configuration_seed_162.csv", runs)
    base.write_csv(OUT / "by_strategy_mean_sd_90.csv", cells)
    base.write_csv(OUT / "by_model.csv", totals)
    blocks, checks, changed = [], [], []
    for table_number, (model, dataset) in enumerate(order, 1):
        lines = [r"\begin{table}[htbp]", r"\centering", r"\small",
                 r"\caption{Automatic screening indicators for " + base.LABEL[model] + " on " + base.LABEL[dataset] + ".}",
                 r"\label{tab:screening_" + dataset + "_" + model + "}", r"\begin{tabular}{llrrrr}",
                 r"\toprule", r"Prompt & Strategy & Preamble & Lists & Acronyms & Endings \\", r"\midrule"]
        for row_number, (prompt, strategy) in enumerate(itertools.product(base.PROMPTS, base.STRATEGIES)):
            if row_number and row_number % 5 == 0:
                lines.append(r"\midrule")
            row = by_key[model, dataset, prompt, strategy]
            prior = by_old_key[model, dataset, prompt, strategy]
            columns = [base.LABEL[prompt], base.LABEL[strategy]]
            for flag, label in DISPLAY:
                value = display(row, flag)
                columns.append(value)
                checks.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                   indicator=flag, display=value))
                if strategy == "few_metric":
                    changed.append(dict(model=model, dataset=dataset, prompt=prompt, indicator=flag,
                                        old=display(prior, flag), new=value, changed=display(prior, flag) != value))
            lines.append(" & ".join(columns) + r" \\")
        lines.extend([r"\bottomrule", r"\end{tabular}", r"\end{table}"])
        block = "\n".join(lines) + "\n"
        assert r"\rev{" not in block
        base.write_text(OUT / f"{table_number:02d}_{dataset}_{model}.tex", block)
        blocks.append(block)
    assert len(checks) == 360 and len(changed) == 72
    base.write_csv(OUT / "table_value_verification.csv", checks)
    base.write_csv(OUT / "few_metric_display_changes.csv", changed)
    base.write_text(OUT / "S7_tablas_actualizadas.tex", "\n".join(blocks))
    summary_old = re.search(r"\\rev\{Across the recorded runs,[\s\S]*?\}", old_section).group(0)
    model_totals = {row["model"]: row for row in totals}
    llama, mixtral = model_totals["llama"], model_totals["mixtral"]
    assert llama["preamble_candidate_n"] > mixtral["preamble_candidate_n"]
    assert mixtral["endpoint_screen_union_n"] > llama["endpoint_screen_union_n"]
    summary_new = (
        r"\rev{Across the recorded runs, preamble candidates were more frequent for Llama~3.1~8B ("
        + f"{llama['preamble_candidate_n']:,}/{llama['n']:,} outputs, {llama['preamble_candidate_pct']:.2f}"
        + r"\%) than for Mixtral~8x7B ("
        + f"{mixtral['preamble_candidate_n']:,}/{mixtral['n']:,}, {mixtral['preamble_candidate_pct']:.2f}"
        + r"\%). Conversely, the ending screen flagged more Mixtral outputs ("
        + f"{mixtral['endpoint_screen_union_n']:,}/{mixtral['n']:,}, {mixtral['endpoint_screen_union_pct']:.2f}"
        + r"\%) than Llama outputs ("
        + f"{llama['endpoint_screen_union_n']:,}/{llama['n']:,}, {llama['endpoint_screen_union_pct']:.2f}"
        + r"\%). These percentages describe output instances across the evaluated runs, not independent source texts.}"
    )
    iterator = iter(blocks)
    new_section = re.sub(table_pattern, lambda _: next(iterator), old_section)
    assert new_section.count(summary_old) == 1
    new_section = new_section.replace(summary_old, summary_new, 1).rstrip() + "\n"
    base.write_text(OUT / "S7_seccion_actualizada.tex", new_section)
    base.write_text(OUT / "cambios_texto.txt",
                    "S7 - CAMBIOS NECESARIOS\n\n"
                    "Sustituir las seis tablas. Las reglas de deteccion se mantienen, "
                    "sin usar SARI para seleccionar salidas. Solo cambian valores few-metric.\n\n"
                    "ANTIGUO (buscar el parrafo):\n" + summary_old + "\n\nNUEVO:\n" + summary_new + "\n\n"
                    "Los otros parrafos pueden mantenerse. Las tablas no llevan rev en titulos ni celdas.\n"
                    "El cambio de tokenizacion de S4 no modifica las reglas fijas de S7.\n")

    means_checked = deviations_checked = 0
    for number, (model, dataset) in enumerate(order, 1):
        table = (OUT / f"{number:02d}_{dataset}_{model}.tex").read_text(encoding="utf-8")
        assert re.search(r"\\label\{([^}]+)\}", table).group(1) == f"tab:screening_{dataset}_{model}"
        lines = [line for line in table.splitlines() if " & " in line and "Prompt &" not in line]
        assert len(lines) == 15
        for line, (prompt, strategy) in zip(lines, itertools.product(base.PROMPTS, base.STRATEGIES)):
            row = by_key[model, dataset, prompt, strategy]
            fields = [field.strip() for field in line.split(r"\\")[0].split("&")]
            for field, (flag, _) in zip(fields[2:], DISPLAY):
                parts = re.findall(r"\d+(?:\.\d+)?", field)
                assert parts[0] == f"{row[flag + '_mean_pct']:.1f}"
                means_checked += 1
                if int(row["selections"]) == 3:
                    assert parts[1] == f"{row[flag + '_seed_sd_pct']:.1f}"
                    deviations_checked += 1
    assert means_checked == 360 and deviations_checked == 144
    validation = OUT / "latex_validation"
    validation.mkdir()
    base.write_text(validation / "main.tex",
                    "\\documentclass[11pt]{article}\n\\usepackage[a4paper,margin=1in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n\\usepackage{booktabs}\n"
                    "\\newcommand{\\rev}[1]{#1}\n\\setcounter{section}{6}\n\\begin{document}\n"
                    "\\input{../S7_seccion_actualizada.tex}\n\\end{document}\n")
    for path, digest in inputs.items():
        assert base.sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert base.sha(ROOT / path) == digest, path
    assert base.sha(base.SUPPLEMENT) == supplement_hash
    assert audit.public_state() == public_before
    proof = dict(status="complete", configurations=162, output_rows=20142, reported_rows=90,
                 replaced_metric_configurations=18, replaced_output_rows=replaced_items,
                 unchanged_output_flag_vectors_verified=unchanged_items,
                 unchanged_configurations=144, unchanged_reported_rows=72,
                 rules_unchanged=True, detector_sha256=base.sha(DETECTORS), legacy_rule_sha256=base.sha(LEGACY),
                 short_ending_word_count="Original whitespace rule preserved; S4 Moses descriptors are separate",
                 displayed_means_verified=means_checked, displayed_standard_deviations_verified=deviations_checked,
                 changed_few_metric_display_cells=sum(row["changed"] for row in changed),
                 few_metric_display_cells=72, model_totals=totals, s6_cap_counts_match=True,
                 previous_artifacts_preserved=True, supplied_supplement_unchanged=True,
                 public_repository_unchanged=True, new_inference_calls=0,
                 generator_file=Path(__file__).relative_to(ROOT).as_posix(), generator_sha256=base.sha(__file__),
                 source_supplement=str(base.SUPPLEMENT), source_supplement_sha256=supplement_hash,
                 source_hashes=inputs, protected_hashes=protected,
                 output_hashes={p.relative_to(OUT).as_posix(): base.sha(p)
                                for p in sorted(OUT.rglob("*")) if p.is_file()})
    base.dump(OUT / "verification.json", proof)
    base.write_text(OUT / "LEEME.txt",
                    "S7 - AUTOMATIC OUTPUT SCREENING\n\nTablas: S7_tablas_actualizadas.tex\n"
                    "Seccion completa: S7_seccion_actualizada.tex\n"
                    "Parrafo antiguo y nuevo: cambios_texto.txt\n\n"
                    "Se examinan las 20,142 salidas actuales con las mismas reglas existentes.\n"
                    "Los indicadores no son errores confirmados ni evaluaciones humanas.\n"
                    "Se comprueban las 17,904 salidas sin cambios contra todos sus indicadores anteriores.\n"
                    "Solo se sustituyen las 2,238 salidas de los 18 few-metric.\n"
                    "No se modifica el suplemento suministrado ni el repositorio publico.\n")
    archive = OUT / "S7_actualizado.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as handle:
        for path in sorted(OUT.rglob("*")):
            if path.is_file() and path != archive:
                handle.write(path, path.relative_to(OUT).as_posix())
    with zipfile.ZipFile(archive) as handle:
        assert handle.testzip() is None
    print(json.dumps({k: v for k, v in proof.items()
                      if k not in ["source_hashes", "protected_hashes", "output_hashes"]}, indent=2))


if __name__ == "__main__":
    main()
