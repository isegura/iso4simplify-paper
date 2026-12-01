"""Recalculate all three S4 descriptors with Moses; preserve earlier deliveries.

Moses tokens containing at least one letter or number define word counts.
Compression averages per-item output/source count ratios. Copy rate compares
these same tokens with Unicode casefold, retaining repeated output occurrences.
"""

from __future__ import annotations

import functools
import itertools
import json
from pathlib import Path
import re
import statistics
import zipfile

import build_s4_moses as moses


base = moses.base
ROOT = base.ROOT
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE / "integration/S4_moses"
WHITESPACE = HERE / "integration/S4"
OUT = HERE / "integration/S4_moses_all"
KEYS = moses.KEYS
RUN_KEYS = moses.RUN_KEYS


@functools.lru_cache(maxsize=2048)
def tokenized(text):
    return moses.word_tokens(text)


def measurements(source, prediction, references):
    source_tokens = tokenized(source)
    output_tokens = moses.word_tokens(prediction)
    assert source_tokens, "A source with no word tokens needs an explicit compression convention."
    vocabulary = {token.casefold() for token in source_tokens}
    n = len(output_tokens)
    return {
        "LEN_COMPLEX": len(source_tokens),
        "LEN_PRED": n,
        "LEN_REF": statistics.mean(len(tokenized(reference)) for reference in references),
        "compression_ratio": n / len(source_tokens),
        "copy_rate": sum(token.casefold() in vocabulary for token in output_tokens) / n if n else 0.0,
    }


def shown(row, measure, digits, scale):
    text = f"{float(row[measure + '_mean']) * scale:,.{digits}f}"
    if int(row["selections"]) == 3:
        text += r" $\pm$ " + f"{float(row[measure + '_seed_sd']) * scale:,.{digits}f}"
    return text


def main():
    if OUT.exists():
        raise FileExistsError(f"Keep the previous delivery: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    assert moses.VERSION == "0.1.1"
    fixture = measurements("Study, trial.", "trial STUDY! new trial", ["Study."])
    assert fixture["LEN_COMPLEX"] == 2 and fixture["LEN_PRED"] == 4
    assert fixture["LEN_REF"] == 1 and fixture["compression_ratio"] == 2
    assert fixture["copy_rate"] == 0.75
    empty = measurements("Study.", "... ! %", ["Study.", "Trial result."])
    assert empty["LEN_PRED"] == 0 and empty["compression_ratio"] == empty["copy_rate"] == 0
    assert empty["LEN_REF"] == 1.5
    assert measurements("COVID-19 3.5", "COVID-19, 3.5.", ["3.5"])["LEN_PRED"] == 2

    protected = moses.snapshot(PREVIOUS)
    protected.update(moses.snapshot(WHITESPACE))
    protected.update(moses.snapshot(ROOT / "experiments/reviewer2_concern3/integration_20261112"))
    protected.update(moses.snapshot(HERE / "results"))
    public_before = moses.repository_state()
    supplement_before = base.sha(base.SUPPLEMENT) if base.SUPPLEMENT.exists() else None
    old_proof = json.loads((WHITESPACE / "verification.json").read_text(encoding="utf-8"))
    expected_hashes = old_proof["source_hashes"]
    input_hashes = {}

    def checked(path):
        path = Path(path)
        relative = path.relative_to(ROOT).as_posix()
        digest = base.sha(path)
        assert digest == expected_hashes[relative], relative
        input_hashes[relative] = digest
        return path

    tests = {d: base.read(checked(ROOT / f"data/{d}/{d}_test.csv")) for d in base.SIZES}
    multi = base.read(checked(ROOT / "data/tsar2025/tsar2025_test_200.csv"))
    reference_sets = {}
    for row in multi:
        source_id = re.match(r"^\d+", row["text_id"]).group(0)
        reference_sets.setdefault(source_id, []).append(row["reference"])
    assert len(reference_sets) == 100 and all(len(refs) == 2 for refs in reference_sets.values())
    previous_runs = base.read(PREVIOUS / "per_selection_descriptors_162.csv")
    previous_cells = base.read(PREVIOUS / "descriptors_90_mean_sd.csv")
    previous_items = base.read(PREVIOUS / "per_item_descriptors_20142.csv")
    old_item_index = {moses.key(r, RUN_KEYS + ["row_index"]): r for r in previous_items}
    assert len(previous_runs) == 162 and len(previous_cells) == 90
    assert len(previous_items) == len(old_item_index) == 20142
    items, runs = [], []
    for run_number, prior in enumerate(previous_runs, 1):
        model, dataset, prompt, strategy = moses.key(prior)
        seed = "fixed" if prior["selection_seed"] == "fixed" else int(prior["selection_seed"])
        if strategy == "few_metric":
            raw_path = ROOT / f"experiments/metric_chunk_probe/runs_context/{model}/{dataset}_{prompt}_few_metric.csv"
        else:
            raw_path, _ = base.source_paths(model, dataset, prompt, strategy, seed)
        raw = base.read(checked(raw_path))
        assert len(raw) == len(tests[dataset]) == base.SIZES[dataset]
        per_run = []
        for index, (row, test) in enumerate(zip(raw, tests[dataset])):
            lookup = moses.key(prior, RUN_KEYS) + (str(index),)
            old = old_item_index[lookup]
            assert row["text_id"] == test["text_id"] == old["text_id"]
            assert row["original"] == test["original"] and row["reference"] == test["reference"]
            references = reference_sets[row["text_id"]] if dataset == "tsar2025" else [row["reference"]]
            value = measurements(row["original"], row["prediction"], references)
            assert base.close(value["copy_rate"], old["copy_rate"]), lookup
            assert value["LEN_PRED"] == int(old["output_tokens_for_overlap"]), lookup
            updated = dict(old)
            for field in ["LEN_COMPLEX", "LEN_PRED", "LEN_REF", "compression_ratio"]:
                updated[field + "_whitespace"] = old[field]
            updated.update(value)
            items.append(updated)
            per_run.append(value)
        run = dict(prior)
        for name, field in [("output_words", "LEN_PRED"), ("compression_ratio", "compression_ratio"),
                            ("copy_rate", "copy_rate")]:
            run[name] = statistics.mean(v[field] for v in per_run)
        assert base.close(run["copy_rate"], prior["copy_rate"])
        runs.append(run)
        if run_number % 18 == 0:
            print(f"Recalculated {run_number}/162 configurations ({len(items)}/20142 rows).", flush=True)
    assert len(items) == 20142 and len(runs) == 162

    cells, comparison = [], []
    by_key = {}
    for prior in previous_cells:
        group = [run for run in runs if moses.key(run) == moses.key(prior)]
        assert len(group) == int(prior["selections"]) == (3 if prior["strategy"] in ["one", "few_random"] else 1)
        row = dict(prior)
        change = {k: prior[k] for k in KEYS}
        for measure in base.MEASURES:
            row[measure + "_mean"] = statistics.mean(float(run[measure]) for run in group)
            row[measure + "_seed_sd"] = statistics.stdev(float(run[measure]) for run in group) if len(group) == 3 else ""
            change[measure + "_old"] = prior[measure + "_mean"]
            change[measure + "_new"] = row[measure + "_mean"]
            if measure == "copy_rate":
                assert base.close(row[measure + "_mean"], prior[measure + "_mean"])
                if len(group) == 3:
                    assert base.close(row[measure + "_seed_sd"], prior[measure + "_seed_sd"])
        cells.append(row)
        comparison.append(change)
        by_key[moses.key(row)] = row
    assert len(cells) == len(by_key) == 90
    ranges = {d: [min(float(r["compression_ratio_mean"]) for r in cells if r["dataset"] == d),
                  max(float(r["compression_ratio_mean"]) for r in cells if r["dataset"] == d)] for d in base.SIZES}
    below_one = sum(float(row["compression_ratio_mean"]) < 1 for row in cells)
    contrasts = []
    for model, dataset, strategy in itertools.product(["llama", "mixtral"], base.SIZES, base.STRATEGIES):
        a = float(by_key[(model, dataset, "iso_examples", strategy)]["copy_rate_mean"])
        b = float(by_key[(model, dataset, "minimal", strategy)]["copy_rate_mean"])
        contrasts.append(dict(model=model, dataset=dataset, strategy=strategy,
                              iso_examples=a, baseline=b, difference=a-b, iso_examples_higher=a > b))
    higher_count = sum(r["iso_examples_higher"] for r in contrasts)

    OUT.mkdir(parents=True)
    base.write_csv(OUT / "per_item_descriptors_20142.csv", items)
    base.write_csv(OUT / "per_selection_descriptors_162.csv", runs)
    base.write_csv(OUT / "descriptors_90_mean_sd.csv", cells)
    base.write_csv(OUT / "comparison_with_previous_90.csv", comparison)
    base.write_csv(OUT / "lexical_copy_comparisons.csv", contrasts)
    blocks, table_files, checks, changes = [], [], [], []
    for number, (model, dataset) in enumerate(itertools.product(["llama", "mixtral"], base.SIZES), 1):
        filename = f"{number:02d}_{dataset}_{model}.tex"
        old_table = (PREVIOUS / filename).read_text(encoding="utf-8")
        lines, indices = [], iter(itertools.product(base.PROMPTS, base.STRATEGIES))
        for line in old_table.splitlines():
            if "&" in line and "Prompt &" not in line:
                prompt, strategy = next(indices)
                row = by_key[(model, dataset, prompt, strategy)]
                fields = line.split(r"\\")[0].split("&")
                assert len(fields) == 5
                new_fields = [fields[0].strip(), fields[1].strip()]
                for col, (measure, digits, scale) in enumerate(base.FORMATS, 2):
                    value = shown(row, measure, digits, scale)
                    if measure == "copy_rate":
                        assert value == fields[col].strip()
                    changes.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                        measure=measure, old=fields[col].strip(), new=value,
                                        changed=fields[col].strip() != value))
                    checks.append(dict(model=model, dataset=dataset, prompt=prompt, strategy=strategy,
                                       measure=measure, display=value))
                    new_fields.append(value)
                line = " & ".join(new_fields) + r" \\"
            lines.append(line)
        assert next(indices, None) is None
        block = "\n".join(lines).rstrip() + "\n"
        assert r"\rev{" not in block
        base.write_text(OUT / filename, block)
        blocks.append(block)
        table_files.append(filename)
    all_tables = "\n".join(blocks)
    base.write_text(OUT / "S4_tablas_actualizadas.tex", all_tables)
    base.write_csv(OUT / "displayed_value_changes.csv", changes)
    base.write_csv(OUT / "table_value_verification.csv", checks)

    old_section = (PREVIOUS / "S4_seccion_actualizada.tex").read_text(encoding="utf-8")
    old_methods = old_section[old_section.index(r"\label{supp:output_characteristics}") +
                              len(r"\label{supp:output_characteristics}"):old_section.index(r"\begin{table}")].strip()
    old_paragraphs = old_methods.split("\n\n")
    assert len(old_paragraphs) == 3
    first = (
        r"\rev{We report output word count, compression ratio, and lexical overlap with the "
        r"source for all main-study configurations. We tokenize source and output texts using "
        r"the English Moses tokenizer (\texttt{sacremoses}, version 0.1.1), excluding tokens "
        r"containing no letters or numbers. Word counts use the retained tokens. Compression "
        r"is the number of output words divided by the number of source words, calculated "
        r"separately for each test item and then averaged. Values below 1 indicate shorter "
        r"outputs than sources; values above 1 indicate longer outputs.}"
    )
    second = (
        r"\rev{Lexical overlap (copy rate) is the proportion of output tokens that also occur "
        r"in the source, ignoring case. Each output token is checked against the set of source "
        r"tokens, with repeated output tokens counted separately. Outputs with no retained "
        r"tokens receive a value of zero.}"
    )
    tail = old_section[old_section.rindex(r"\end{table}") + len(r"\end{table}"):].strip()
    old_compression = tail.split("\n\n")[0]
    lead = ("All configurations have mean compression ratios below 1, indicating shorter outputs "
            "than source texts on average." if below_one == 90 else
            f"Mean compression ratios are below 1 in {below_one} of the 90 reported configurations.")
    new_compression = (
        r"\rev{" + lead + " "
        f"Compression ratios range from {ranges['cochrane'][0]:.3f} to {ranges['cochrane'][1]:.3f} "
        f"on Cochrane, compared with {ranges['plaba'][0]:.3f}--{ranges['plaba'][1]:.3f} on PLABA "
        f"and {ranges['tsar2025'][0]:.3f}--{ranges['tsar2025'][1]:.3f} on TSAR~2025. "
        r"These differences describe changes in length, rather than improvements in simplification quality.}"
    )
    tail = tail.replace(old_compression, new_compression, 1)
    assert higher_count == 30, "Review the existing lexical-overlap summary if its pattern changes."
    methods = (r"\section[Output Characteristics]{\rev{Output Characteristics}}" + "\n" +
               r"\label{supp:output_characteristics}" + "\n\n" + first + "\n\n" + second + "\n\n" + old_paragraphs[2])
    base.write_text(OUT / "S4_seccion_actualizada.tex", methods + "\n\n" + all_tables + "\n" + tail + "\n")
    edits = ["S4 - LAS TRES MEDIDAS CON MOSES\n"]
    for number, old, new in [(1, old_paragraphs[0], first), (2, old_paragraphs[1], second),
                              (3, old_compression, new_compression)]:
        edits.extend([f"CAMBIO {number}\nANTIGUO (buscar este texto):\n{old}\n", f"NUEVO:\n{new}\n"])
    edits.append("Sustituir las seis tablas. Cambian Words y Compression; Lexical overlap conserva "
                 "los valores Moses calculados antes. Las versiones S4 y S4_moses se conservan.\n")
    base.write_text(OUT / "cambios_texto.txt", "\n".join(edits))

    means_checked = deviations_checked = 0
    for name, (model, dataset) in zip(table_files, itertools.product(["llama", "mixtral"], base.SIZES)):
        table = (OUT / name).read_text(encoding="utf-8")
        assert re.search(r"\\label\{([^}]+)\}", table).group(1) == f"tab:descriptors_{dataset}_{model}"
        records = [line for line in table.splitlines() if "&" in line and "Prompt &" not in line]
        assert len(records) == 15
        for line, (prompt, strategy) in zip(records, itertools.product(base.PROMPTS, base.STRATEGIES)):
            row = by_key[(model, dataset, prompt, strategy)]
            fields = line.split(r"\\")[0].split("&")
            for field, (measure, digits, scale) in zip(fields[2:], base.FORMATS):
                numbers = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", field)
                assert numbers[0] == f"{float(row[measure + '_mean']) * scale:,.{digits}f}"
                means_checked += 1
                if int(row["selections"]) == 3:
                    assert numbers[1] == f"{float(row[measure + '_seed_sd']) * scale:,.{digits}f}"
                    deviations_checked += 1
    assert means_checked == 270 and deviations_checked == 108
    validation = OUT / "latex_validation"
    validation.mkdir()
    base.write_text(validation / "main.tex",
                    "\\documentclass[11pt]{article}\n\\usepackage[a4paper,margin=1in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n"
                    "\\usepackage{booktabs,float}\n\\newcommand{\\rev}[1]{#1}\n"
                    "\\setcounter{section}{3}\n\\begin{document}\n"
                    "\\input{../S4_seccion_actualizada.tex}\n\\end{document}\n")
    for path, digest in input_hashes.items():
        assert base.sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert base.sha(ROOT / path) == digest, path
    assert moses.repository_state() == public_before
    if supplement_before:
        assert base.sha(base.SUPPLEMENT) == supplement_before
    proof = dict(
        status="complete", configurations=162, evaluated_rows=20142, reported_rows=90,
        tokenizer="English MosesTokenizer", library="sacremoses", version=moses.VERSION,
        tokenizer_options=dict(lang="en", aggressive_dash_splits=False, escape=False),
        counts="Number of Moses tokens containing at least one Unicode letter or number",
        compression="Mean of per-item output/source retained-token count ratios",
        copy_rate="Mean of per-item retained output-token occurrences in casefolded source vocabulary / retained output tokens; zero if none",
        all_three_descriptors_use_moses=True,
        item_copy_values_unchanged_from_previous_moses=20142,
        output_counts_independently_matched_previous_moses_token_counts=20142,
        displayed_means_verified=means_checked, displayed_standard_deviations_verified=deviations_checked,
        changed_display_cells={measure: sum(r["changed"] for r in changes if r["measure"] == measure)
                               for measure in base.MEASURES},
        compression_ranges=ranges, reported_mean_compression_below_one=below_one,
        iso_examples_higher_than_baseline=higher_count, lexical_copy_comparisons=30,
        previous_s4_deliveries_preserved=True, joint_results_preserved=True,
        public_repository_unchanged=True, supplied_supplement_unchanged=True,
        new_inference_calls=0, new_six_metric_evaluations=0,
        generator_file=Path(__file__).relative_to(ROOT).as_posix(), generator_sha256=base.sha(__file__),
        tokenizer_helper_file=Path(moses.__file__).relative_to(ROOT).as_posix(),
        tokenizer_helper_sha256=base.sha(moses.__file__),
        source_hashes=input_hashes, protected_hashes=protected,
        output_hashes={path.relative_to(OUT).as_posix(): base.sha(path)
                       for path in sorted(OUT.rglob("*")) if path.is_file()},
    )
    base.dump(OUT / "verification.json", proof)
    base.write_text(OUT / "LEEME.txt",
                    "S4 - TODAS LAS MEDIDAS CON MOSES\n\n"
                    "Tablas completas: S4_tablas_actualizadas.tex\n"
                    "Seccion completa: S4_seccion_actualizada.tex\n"
                    "Cambios de texto antiguo/nuevo: cambios_texto.txt\n\n"
                    "Se recalculan las 162 configuraciones actuales, incluyendo los 18 few-metric nuevos.\n"
                    "Words, Compression y Lexical overlap usan los mismos tokens Moses, excluyendo los "
                    "que no contengan letras o numeros. Copy rate ignora mayusculas. Se mantiene el "
                    "promedio por item y la media y SD muestral entre las tres semillas para one-shot "
                    "y random few-shot.\n"
                    "Las versiones anteriores permanecen en S4 y S4_moses.\n"
                    "No se modifica el suplemento de Downloads ni el repositorio publico.\n"
                    "El analisis estadistico de SARI y los presupuestos de contexto no cambian.\n")
    archive = OUT / "S4_moses_all.zip"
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
