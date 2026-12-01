"""Rebuild S6 from the current audited metadata; preserve previous reports."""

from __future__ import annotations

import itertools
import json
from pathlib import Path
import re
import zipfile

import build_s5_input_lengths as audit


base = audit.base
ROOT = base.ROOT
HERE = Path(__file__).resolve().parent
SOURCE = HERE / "integration/S5"
OLD = audit.OLD
OUT = HERE / "integration/S6"
KEYS = audit.KEYS
RUN_KEYS = audit.RUN_KEYS


def aggregate(items):
    result = []
    for model, dataset, prompt, strategy in itertools.product(
            ["llama", "mixtral"], base.SIZES, base.PROMPTS, base.STRATEGIES):
        seeds = ["42", "44", "46"] if strategy in ["one", "few_random"] else ["fixed"]
        for seed in seeds:
            group = [r for r in items if audit.key(r, RUN_KEYS) == (model, dataset, prompt, strategy, seed)]
            assert len(group) == base.SIZES[dataset]
            assert len({int(r["row_index"]) for r in group}) == len(group)
            assert all(r["done_reason"] in ["stop", "length"] for r in group)
            assert all(int(r["token_capped"]) == int(r["done_reason"] == "length") for r in group)
            capped = sum(r["done_reason"] == "length" for r in group)
            result.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                               selection_seed=seed, n=len(group), capped=capped,
                               capped_percent=100*capped/len(group),
                               prompt_max=max(int(r["prompt_eval_count"]) for r in group)))
    assert len(result) == 162 and sum(r["n"] for r in result) == 20142
    return result


def main():
    if OUT.exists():
        raise FileExistsError(f"Keep the earlier delivery: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    protected = audit.snapshot(OLD)
    protected.update(audit.snapshot(HERE / "results"))
    for name in ["S4", "S4_moses", "S4_moses_all", "S5"]:
        protected.update(audit.snapshot(HERE / "integration" / name))
    public_before = audit.public_state()
    supplement_hash = base.sha(base.SUPPLEMENT)
    source_text = base.SUPPLEMENT.read_text(encoding="utf-8-sig")
    anchor = source_text.index(r"\label{supp:truncation}")
    begin = source_text.rfind(r"\section", 0, anchor)
    end = source_text.index(r"\section", anchor)
    old_section = source_text[begin:end]
    pattern = r"\\begin\{table\}(?:\[[^]]*\])?[\s\S]*?\\end\{table\}"
    old_tables = re.findall(pattern, old_section)
    assert len(old_tables) == 2
    assert [re.search(r"\\label\{([^}]+)\}", t).group(1) for t in old_tables] == [
        "tab:supp_truncation_llama_nonzero", "tab:supp_truncation_mixtral_nonzero"]
    source_proof = json.loads((SOURCE / "verification.json").read_text(encoding="utf-8"))
    metadata_path = SOURCE / "per_output_metadata_20142.csv"
    assert base.sha(metadata_path) == source_proof["output_hashes"][metadata_path.name]
    inputs = {}
    for name, digest in source_proof["source_hashes"].items():
        assert base.sha(ROOT / name) == digest, name
        inputs[name] = digest
    for path in [metadata_path, SOURCE / "verification.json", OLD / "totals.csv"]:
        inputs[path.relative_to(ROOT).as_posix()] = base.sha(path)
    items = base.read(metadata_path)
    old_items = base.read(OLD / "per_output_metadata.csv")
    assert len(items) == len(old_items) == 20142
    runs = aggregate(items)
    old_runs = aggregate(old_items)
    prior_index = {audit.key(r, RUN_KEYS): r for r in old_runs}
    totals, prompt_totals = [], []
    for model in ["llama", "mixtral"]:
        for dataset in ["all", *base.SIZES]:
            group = [r for r in runs if r["model"] == model and (dataset == "all" or r["dataset"] == dataset)]
            capped, n = sum(r["capped"] for r in group), sum(r["n"] for r in group)
            totals.append(dict(model=model, dataset=dataset, runs=len(group), n=n, capped=capped,
                               percent=100*capped/n))
        for prompt in base.PROMPTS:
            group = [r for r in runs if r["model"] == model and r["prompt"] == prompt]
            capped, n = sum(r["capped"] for r in group), sum(r["n"] for r in group)
            prompt_totals.append(dict(model=model, prompt=prompt, capped=capped, n=n, percent=100*capped/n))
    old_totals = base.read(OLD / "totals.csv")
    for model in ["llama", "mixtral"]:
        for dataset in ["all", *base.SIZES]:
            group = [r for r in old_runs if r["model"] == model and (dataset == "all" or r["dataset"] == dataset)]
            prior = next(r for r in old_totals if r["model"] == model and r["dataset"] == dataset)
            assert sum(r["capped"] for r in group) == int(prior["capped"])
            assert sum(r["n"] for r in group) == int(prior["n"])
    # Validate every row and total of the supplied old tables against saved runs.
    for model, table in zip(["llama", "mixtral"], old_tables):
        parsed = {}
        for line in table.splitlines():
            if "&" not in line or "/" not in line or "outputs /" in line.lower():
                continue
            clean = re.sub(r"\\rev\{([^{}]*)\}", r"\1", line)
            fields = [field.strip() for field in clean.split(r"\\")[0].split("&")]
            match = re.search(r"(\d+)/([\d,]+)", fields[-1])
            if not match:
                continue
            capped, n = int(match[1]), int(match[2].replace(",", ""))
            if fields[0] == "Total":
                group = [r for r in old_runs if r["model"] == model]
                assert (capped, n) == (sum(r["capped"] for r in group), sum(r["n"] for r in group))
                continue
            dataset = next(k for k in base.SIZES if base.LABEL[k].replace("~", " ") == fields[0].replace("~", " "))
            prompt = next(k for k in base.PROMPTS if base.LABEL[k].lower() == fields[1].lower())
            strategy = next(k for k in base.STRATEGIES if base.LABEL[k] == fields[2].split(" ")[0])
            seed_match = re.search(r"seed=(\d+)", fields[2])
            seed = seed_match[1] if seed_match else "fixed"
            row_key = (model, dataset, prompt, strategy, seed)
            assert row_key not in parsed
            expected = prior_index[row_key]
            assert (capped, n) == (expected["capped"], expected["n"])
            parsed[row_key] = (capped, n)
        assert len(parsed) == sum(r["model"] == model and r["capped"] > 0 for r in old_runs)
    changes = []
    unchanged = 0
    for run in runs:
        prior = prior_index[audit.key(run, RUN_KEYS)]
        if run["strategy"] != "few_metric":
            assert run["capped"] == prior["capped"] and run["n"] == prior["n"]
            unchanged += 1
        else:
            changes.append(dict(**{k: run[k] for k in KEYS}, old_capped=prior["capped"],
                                new_capped=run["capped"], n=run["n"], delta=run["capped"]-prior["capped"]))
    assert unchanged == 144 and len(changes) == 18
    assert all(r["capped"] == 0 for r in runs if r["dataset"] == "tsar2025")
    focus = next(r for r in runs if audit.key(r, RUN_KEYS) == ("mixtral", "cochrane", "iso_examples", "zero", "fixed"))
    retrieval = next(r for r in runs if audit.key(r, RUN_KEYS) == ("mixtral", "cochrane", "iso_examples", "few_retrieval", "fixed"))
    assert (focus["capped"], focus["n"], focus["prompt_max"]) == (29, 125, 4950)
    assert (retrieval["capped"], retrieval["n"], retrieval["prompt_max"]) == (13, 125, 7615)
    assert focus["capped_percent"] == max(r["capped_percent"] for r in runs)
    OUT.mkdir(parents=True)
    base.write_csv(OUT / "per_configuration_truncation_162.csv", runs)
    base.write_csv(OUT / "totals.csv", totals)
    base.write_csv(OUT / "prompt_totals.csv", prompt_totals)
    base.write_csv(OUT / "few_metric_comparison_18.csv", changes)
    blocks, table_checks = [], []
    for model in ["llama", "mixtral"]:
        lines = [r"\begin{table}[!htbp]", r"\centering",
                 r"\caption{Outputs reaching the 512-token generation limit for " + base.LABEL[model] + ".}",
                 r"\label{tab:supp_truncation_" + model + "_nonzero}",
                 r"\small" if model == "llama" else r"\scriptsize", r"\setlength{\tabcolsep}{4pt}",
                 r"\begin{tabular}{|l|l|l|c|}", r"\hline",
                 r"Dataset & Prompt type & Configuration & Truncated outputs / total \\", r"\hline"]
        current_dataset = None
        for run in [r for r in runs if r["model"] == model and r["capped"] > 0]:
            if current_dataset is not None and run["dataset"] != current_dataset:
                lines.append(r"\hline")
            current_dataset = run["dataset"]
            configuration = base.LABEL[run["strategy"]]
            if run["selection_seed"] != "fixed":
                configuration += f" (seed={run['selection_seed']})"
            fields = [base.LABEL[run["dataset"]], base.LABEL[run["prompt"]], configuration,
                      f"{run['capped']}/{run['n']}"]
            lines.append(" & ".join(fields) + r" \\")
            table_checks.append(dict(**{k: run[k] for k in RUN_KEYS}, capped=run["capped"], n=run["n"]))
        total = next(r for r in totals if r["model"] == model and r["dataset"] == "all")
        lines.extend([r"\hline", f"Total & -- & -- & {total['capped']}/{total['n']:,}" + r" \\",
                      r"\hline", r"\end{tabular}", r"\end{table}"])
        block = "\n".join(lines) + "\n"
        assert r"\rev{" not in block
        base.write_text(OUT / f"S6_tabla_{model}.tex", block)
        blocks.append(block)
    base.write_csv(OUT / "table_value_verification.csv", table_checks)
    base.write_text(OUT / "S6_tablas_actualizadas.tex", "\n".join(blocks))
    old_llama = re.search(r"For Llama~3\.1~8B, truncation was rare[\s\S]*?No truncation was observed for TSAR~2025\.", old_section).group(0)
    old_mixtral = re.search(r"For Mixtral~8x7B, truncation was more frequent[\s\S]*?No truncation was observed for TSAR~2025\.", old_section).group(0)
    old_prompt = re.search(r"Across prompt types, truncation was more frequent[\s\S]*?For Mixtral~8x7B,[\s\S]*?truncated outputs occurred with \\textit\{ISO\+examples\}\.", old_section).group(0)
    values = {(r["model"], r["dataset"]): r for r in totals}
    llama, mixtral = values["llama", "all"], values["mixtral", "all"]
    new_llama = (
        r"For Llama~3.1~8B, truncation was rare with the 512-token generation limit. "
        r"\rev{Overall, " + f"{llama['capped']} of {llama['n']:,} outputs ({llama['percent']:.2f}"
        + r"\%) reached the limit: " + f"{values['llama', 'cochrane']['capped']} on Cochrane and "
        + f"{values['llama', 'plaba']['capped']} on PLABA."
        + r"} No truncation was observed for TSAR~2025."
    )
    co, pl = values["mixtral", "cochrane"], values["mixtral", "plaba"]
    new_mixtral = (
        r"For Mixtral~8x7B, truncation was more frequent than for Llama~3.1~8B, but it remained low overall. "
        r"\rev{A total of " + f"{mixtral['capped']} of {mixtral['n']:,} outputs ({mixtral['percent']:.2f}"
        + r"\%) reached the generation limit. Most cases occurred in Cochrane ("
        + f"{co['capped']}/{co['n']:,}; {co['percent']:.2f}"
        + r"\%), particularly with the \textit{ISO+examples} prompt. In PLABA, "
        + f"{pl['capped']} of {pl['n']:,} outputs ({pl['percent']:.2f}"
        + r"\%) reached the limit.} No truncation was observed for TSAR~2025."
    )
    iso_examples_counts = {r["model"]: r["capped"] for r in prompt_totals if r["prompt"] == "iso_examples"}
    for model in ["llama", "mixtral"]:
        assert iso_examples_counts[model] > max(r["capped"] for r in prompt_totals
                                               if r["model"] == model and r["prompt"] != "iso_examples")
    new_prompt = (
        r"Across prompt types, truncation was more frequent with the \textit{ISO+examples} prompt. "
        r"For Llama~3.1~8B, \rev{" + f"{iso_examples_counts['llama']} of the {llama['capped']}"
        + r"} truncated outputs occurred with \textit{ISO+examples}. For Mixtral~8x7B, \rev{"
        + f"{iso_examples_counts['mixtral']} of the {mixtral['capped']}"
        + r"} truncated outputs occurred with \textit{ISO+examples}."
    )
    replacements = [(old_llama, new_llama), (old_mixtral, new_mixtral), (old_prompt, new_prompt)]
    cursor = iter(blocks)
    revised = re.sub(pattern, lambda _: next(cursor), old_section)
    for old, new in replacements:
        assert revised.count(old) == 1
        revised = revised.replace(old, new, 1)
    for stale in ["56/10,071", "259/10,071", "36 of the 56", "164 of the 259"]:
        assert stale not in revised
    base.write_text(OUT / "S6_seccion_actualizada.tex", revised.rstrip() + "\n")
    edit_text = ["S6 - CAMBIOS NECESARIOS\n\nSustituir las dos tablas. Cambian cuatro "
                 "configuraciones few-metric y los totales.\n"]
    for i, (old, new) in enumerate(replacements, 1):
        edit_text.extend([f"CAMBIO {i}\nANTIGUO (buscar este texto):\n{old}\n", f"NUEVO:\n{new}\n"])
    edit_text.append("El caso Mixtral ISO+examples zero-shot en Cochrane sigue en 29/125 (23.2%).\n"
                     "La comparacion retrieval de esa misma combinacion sigue en 13/125 (10.4%).\n"
                     "El diagnostico de penalizacion (S9) y la ablacion (S10) no se incluyen en los totales.\n"
                     "Las tablas no llevan rev en titulos ni celdas. El encabezado usa total, "
                     "porque en PLABA las 148 filas no representan 148 fuentes distintas.\n")
    base.write_text(OUT / "cambios_texto.txt", "\n".join(edit_text))
    parsed_rows = parsed_totals = 0
    for model in ["llama", "mixtral"]:
        table = (OUT / f"S6_tabla_{model}.tex").read_text(encoding="utf-8")
        records = [line for line in table.splitlines() if re.search(r"\d+/[\d,]+", line)]
        expected_rows = [r for r in runs if r["model"] == model and r["capped"] > 0]
        assert len(records) == len(expected_rows) + 1
        for line, run in zip(records[:-1], expected_rows):
            fields = [part.strip() for part in line.split(r"\\")[0].split("&")]
            assert fields[0] == base.LABEL[run["dataset"]] and fields[1] == base.LABEL[run["prompt"]]
            assert fields[2].split(" ")[0] == base.LABEL[run["strategy"]]
            assert fields[-1] == f"{run['capped']}/{run['n']}"
            if run["selection_seed"] != "fixed":
                assert f"seed={run['selection_seed']}" in fields[2]
            parsed_rows += 1
        total = values[model, "all"]
        assert f"{total['capped']}/{total['n']:,}" in records[-1]
        parsed_totals += 1
    assert parsed_rows == len(table_checks) and parsed_totals == 2
    validation = OUT / "latex_validation"
    validation.mkdir()
    base.write_text(validation / "main.tex",
                    "\\documentclass[11pt]{article}\n\\usepackage[a4paper,margin=1in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n"
                    "\\newcommand{\\rev}[1]{#1}\n\\setcounter{section}{5}\n\\begin{document}\n"
                    "\\input{../S6_seccion_actualizada.tex}\n"
                    "\\section{Repetition Penalization Diagnostic}\\label{supp:repeat_penalty_diagnostic}\n"
                    "\\end{document}\n")
    for path, digest in inputs.items():
        assert base.sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert base.sha(ROOT / path) == digest, path
    assert base.sha(base.SUPPLEMENT) == supplement_hash
    assert audit.public_state() == public_before
    proof = dict(status="complete", configurations=162, output_rows=20142,
                 definition="done_reason=length", unchanged_configurations_verified=144,
                 replaced_metric_configurations=18,
                 configurations_with_changed_capped_counts=sum(r["delta"] != 0 for r in changes),
                 positive_table_rows_verified=parsed_rows, totals_verified=parsed_totals,
                 totals=totals, iso_examples_capped_counts=iso_examples_counts,
                 highest_configuration=dict(model="mixtral", dataset="cochrane", prompt="iso_examples",
                                            strategy="zero", capped=29, n=125, percent=23.2),
                 previous_artifacts_preserved=True, supplied_supplement_unchanged=True,
                 public_repository_unchanged=True, new_inference_calls=0,
                 generator_file=Path(__file__).relative_to(ROOT).as_posix(), generator_sha256=base.sha(__file__),
                 source_supplement=str(base.SUPPLEMENT), source_supplement_sha256=supplement_hash,
                 source_hashes=inputs, protected_hashes=protected,
                 output_hashes={p.relative_to(OUT).as_posix(): base.sha(p)
                                for p in sorted(OUT.rglob("*")) if p.is_file()})
    base.dump(OUT / "verification.json", proof)
    base.write_text(OUT / "LEEME.txt",
                    "S6 - TRUNCATION ANALYSIS\n\nTablas: S6_tablas_actualizadas.tex\n"
                    "Seccion completa: S6_seccion_actualizada.tex\n"
                    "Parrafos antiguos y nuevos: cambios_texto.txt\n\n"
                    "Se usa la misma definicion basada en done_reason=length.\n"
                    "Los totales incluyen las 162 configuraciones principales, sin diagnosticos ni ablaciones.\n"
                    "Los nuevos few-metric cambian cuatro conteos: Llama PLABA ISO +1; "
                    "Mixtral Cochrane Baseline +2, Cochrane ISO +3 y PLABA ISO+examples +6.\n"
                    "Se conservan todos los resultados anteriores y no se publica ningun archivo.\n")
    archive = OUT / "S6_actualizado.zip"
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
