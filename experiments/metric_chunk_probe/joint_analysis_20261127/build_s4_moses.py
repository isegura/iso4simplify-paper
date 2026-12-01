"""Update S4 lexical overlap with Moses; preserve all previous results.

Only copy_rate changes. Word counts/compression retain whitespace splitting.
Moses settings are fixed before examining results, and every run is included.
Run from the repository root with .venv/Scripts/python.exe -B <this file>.
"""

from __future__ import annotations

import functools
import importlib.metadata
import itertools
import json
from pathlib import Path
import re
import statistics
import subprocess
import zipfile

from sacremoses import MosesTokenizer

import build_s4_descriptors as base


ROOT = base.ROOT
HERE = Path(__file__).resolve().parent
PREVIOUS = HERE / "integration/S4"
OUT = HERE / "integration/S4_moses"
KEYS = ["model", "dataset", "prompt", "strategy"]
RUN_KEYS = KEYS + ["selection_seed"]
TOKENIZER = MosesTokenizer(lang="en")
VERSION = importlib.metadata.version("sacremoses")


def word_tokens(text: str) -> tuple[str, ...]:
    """Exclude tokens consisting solely of punctuation, symbols or whitespace."""
    return tuple(
        token for token in TOKENIZER.tokenize(
            text, aggressive_dash_splits=False, escape=False, return_str=False
        )
        if any(char.isalnum() for char in token)
    )


@functools.lru_cache(maxsize=1024)
def source_vocabularies(text: str):
    tokens = word_tokens(text)
    return frozenset(tokens), frozenset(token.casefold() for token in tokens)


def copy_measures(source: str, output: str):
    original = output.split()
    source_split = set(source.split())
    whitespace = sum(t in source_split for t in original) / len(original) if original else 0.0
    tokens = word_tokens(output)
    vocabulary, folded_vocabulary = source_vocabularies(source)
    n = len(tokens)
    cased = sum(t in vocabulary for t in tokens) / n if n else 0.0
    folded = sum(t.casefold() in folded_vocabulary for t in tokens) / n if n else 0.0
    return whitespace, cased, folded, n


def snapshot(folder: Path):
    return {p.relative_to(ROOT).as_posix(): base.sha(p)
            for p in sorted(folder.rglob("*")) if p.is_file()}


def repository_state():
    repo = ROOT / "publication/iso4simplify-paper"
    prefix = ["git", "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo)]
    return {
        name: subprocess.check_output(prefix + args, text=True, encoding="utf-8").strip()
        for name, args in [("head", ["rev-parse", "HEAD"]),
                           ("status", ["status", "--porcelain=v1"])]
    }


def key(row, names=KEYS):
    return tuple(str(row[k]) for k in names)


def main():
    if OUT.exists():
        raise FileExistsError(f"Previous delivery is preserved: {OUT}")
    assert OUT.resolve().is_relative_to((HERE / "integration").resolve())
    assert VERSION == "0.1.1", f"Verify a different tokenizer version explicitly: {VERSION}"
    # Fixtures exercise the measurement's intended behavior, not just its formula.
    assert base.close(copy_measures("Study, trial.", "trial STUDY! new trial")[2], 0.75)
    assert base.close(copy_measures("Study, trial.", "trial STUDY! new trial")[1], 0.5)
    assert copy_measures("Study.", "... ! %")[2:] == (0.0, 0)
    assert copy_measures("Study.", "")[2:] == (0.0, 0)
    assert copy_measures("COVID-19 3.5", "COVID-19, 3.5.")[2] == 1.0
    assert copy_measures("3.5 trial", "3.7 trials")[2] == 0.0

    protected = snapshot(PREVIOUS)
    protected.update(snapshot(ROOT / "experiments/reviewer2_concern3/integration_20261112"))
    protected.update(snapshot(HERE / "results"))
    public_before = repository_state()
    supplement = base.SUPPLEMENT
    supplement_before = base.sha(supplement) if supplement.exists() else None
    proof_old = json.loads((PREVIOUS / "verification.json").read_text(encoding="utf-8"))
    expected_hashes = proof_old["source_hashes"]
    input_hashes = {}

    def checked(path):
        path = Path(path)
        relative = path.relative_to(ROOT).as_posix()
        digest = base.sha(path)
        assert digest == expected_hashes[relative], relative
        input_hashes[relative] = digest
        return path

    previous_runs = base.read(PREVIOUS / "per_selection_descriptors_162.csv")
    previous_cells = base.read(PREVIOUS / "descriptors_90_mean_sd.csv")
    previous_items = base.read(PREVIOUS / "per_item_descriptors_20142.csv")
    old_item_index = {
        key(r, RUN_KEYS + ["row_index"]): r for r in previous_items
    }
    assert len(previous_runs) == 162 and len(previous_cells) == 90
    assert len(previous_items) == len(old_item_index) == 20142
    tests = {d: base.read(checked(ROOT / f"data/{d}/{d}_test.csv")) for d in base.SIZES}
    new_runs, new_items = [], []
    method_rows = []
    for run_number, prior in enumerate(previous_runs, 1):
        model, dataset, prompt, strategy = key(prior)
        seed = "fixed" if prior["selection_seed"] == "fixed" else int(prior["selection_seed"])
        if strategy == "few_metric":
            raw_path = ROOT / f"experiments/metric_chunk_probe/runs_context/{model}/{dataset}_{prompt}_few_metric.csv"
        else:
            raw_path, _ = base.source_paths(model, dataset, prompt, strategy, seed)
        raw = base.read(checked(raw_path))
        assert len(raw) == len(tests[dataset]) == base.SIZES[dataset]
        values, cased_values, whitespace_values = [], [], []
        for index, (row, test) in enumerate(zip(raw, tests[dataset])):
            lookup = key(prior, RUN_KEYS) + (str(index),)
            old = old_item_index[lookup]
            assert row["text_id"] == test["text_id"] == old["text_id"]
            assert row["original"] == test["original"] and row["reference"] == test["reference"]
            whitespace, cased, folded, retained = copy_measures(row["original"], row["prediction"])
            assert base.close(whitespace, old["copy_rate"]), (lookup, "baseline copy rate")
            assert len(row["prediction"].split()) == int(old["LEN_PRED"])
            assert len(row["original"].split()) == int(old["LEN_COMPLEX"])
            assert base.close(len(row["prediction"].split()) / len(row["original"].split()),
                              old["compression_ratio"])
            updated = dict(old)
            updated["copy_rate"] = folded
            updated["copy_rate_whitespace"] = whitespace
            updated["copy_rate_moses_case_sensitive"] = cased
            updated["output_tokens_for_overlap"] = retained
            new_items.append(updated)
            values.append(folded)
            cased_values.append(cased)
            whitespace_values.append(whitespace)
        updated_run = dict(prior)
        updated_run["copy_rate"] = statistics.mean(values)
        updated_run["copy_rate_whitespace"] = statistics.mean(whitespace_values)
        updated_run["copy_rate_moses_case_sensitive"] = statistics.mean(cased_values)
        assert base.close(updated_run["copy_rate_whitespace"], prior["copy_rate"])
        new_runs.append(updated_run)
        if run_number % 18 == 0:
            print(f"Processed {run_number}/162 configurations ({len(new_items)}/20142 rows).", flush=True)

    assert len(new_items) == 20142 and len(new_runs) == 162
    new_run_index = {key(r, RUN_KEYS): r for r in new_runs}
    assert len(new_run_index) == 162
    by_key, new_cells = {}, []
    for prior in previous_cells:
        group = [r for r in new_runs if key(r) == key(prior)]
        n = 3 if prior["strategy"] in ["one", "few_random"] else 1
        assert len(group) == n == int(prior["selections"])
        updated = dict(prior)
        updated["copy_rate_mean"] = statistics.mean(float(r["copy_rate"]) for r in group)
        updated["copy_rate_seed_sd"] = statistics.stdev(float(r["copy_rate"]) for r in group) if n == 3 else ""
        cased = statistics.mean(float(r["copy_rate_moses_case_sensitive"]) for r in group)
        method_rows.append({
            **{k: prior[k] for k in KEYS},
            "whitespace_mean": float(prior["copy_rate_mean"]),
            "moses_case_sensitive_mean": cased,
            "moses_casefold_mean": updated["copy_rate_mean"],
            "change_percentage_points": 100 * (updated["copy_rate_mean"] - float(prior["copy_rate_mean"])),
        })
        for name in prior:
            if not name.startswith("copy_rate"):
                assert updated[name] == prior[name], (key(prior), name)
        new_cells.append(updated)
        by_key[key(prior)] = updated
    assert len(new_cells) == len(by_key) == 90
    contrasts = []
    for model, dataset, strategy in itertools.product(["llama", "mixtral"], base.SIZES, base.STRATEGIES):
        a = float(by_key[(model, dataset, "iso_examples", strategy)]["copy_rate_mean"])
        b = float(by_key[(model, dataset, "minimal", strategy)]["copy_rate_mean"])
        contrasts.append(dict(model=model, dataset=dataset, strategy=strategy,
                              iso_examples=a, baseline=b, difference=a-b,
                              iso_examples_higher=a > b))
    assert len(contrasts) == 30

    OUT.mkdir(parents=True)
    base.write_csv(OUT / "per_item_descriptors_20142.csv", new_items)
    base.write_csv(OUT / "per_selection_descriptors_162.csv", new_runs)
    base.write_csv(OUT / "descriptors_90_mean_sd.csv", new_cells)
    base.write_csv(OUT / "tokenization_comparison_90.csv", method_rows)
    base.write_csv(OUT / "lexical_copy_comparisons.csv", contrasts)

    table_files, blocks, display_checks = [], [], []
    for number, (model, dataset) in enumerate(itertools.product(["llama", "mixtral"], base.SIZES), 1):
        name = f"{number:02d}_{dataset}_{model}.tex"
        old_table = (PREVIOUS / name).read_text(encoding="utf-8")
        indices = iter(itertools.product(base.PROMPTS, base.STRATEGIES))
        lines = []
        for line in old_table.splitlines():
            if "&" in line and "Prompt &" not in line:
                prompt, strategy = next(indices)
                row = by_key[(model, dataset, prompt, strategy)]
                fields = line.split(r"\\")[0].split("&")
                assert len(fields) == 5
                copy = f"{float(row['copy_rate_mean']) * 100:.1f}"
                if int(row["selections"]) == 3:
                    copy += r" $\pm$ " + f"{float(row['copy_rate_seed_sd']) * 100:.1f}"
                # Retain both previous word-count/compression columns byte-for-byte.
                line = "&".join(fields[:4]) + "& " + copy + r" \\"
                display_checks.append(dict(model=model, dataset=dataset, prompt=prompt,
                                           strategy=strategy, copy_rate_display=copy))
            lines.append(line)
        assert next(indices, None) is None
        block = "\n".join(lines).rstrip() + "\n"
        assert r"\rev{" not in block
        base.write_text(OUT / name, block)
        blocks.append(block)
        table_files.append(name)
    assert len(display_checks) == 90
    base.write_csv(OUT / "table_value_verification.csv", display_checks)
    combined = "\n".join(blocks)
    base.write_text(OUT / "S4_tablas_actualizadas.tex", combined)

    old_definition = (
        r"\rev{Lexical overlap (copy rate) is the proportion of output tokens that also occur "
        r"in the source. Each output token is checked against the set of source tokens, "
        r"with repeated output tokens counted separately. Token matching preserves case "
        r"and punctuation; no lowercasing or punctuation removal is applied. Empty outputs "
        r"receive an overlap value of zero.}"
    )
    new_definition = (
        r"\rev{For lexical overlap (copy rate), we tokenize source and output texts using "
        r"the English Moses tokenizer (\texttt{sacremoses}, version 0.1.1). We ignore case "
        r"and exclude tokens containing no letters or numbers. Copy rate is the proportion "
        r"of retained output tokens that also occur in the source, counting repeated output "
        r"tokens separately. Outputs with no retained tokens receive a value of zero.}"
    )
    prior_section = (PREVIOUS / "S4_seccion_actualizada.tex").read_text(encoding="utf-8")
    tail = prior_section[prior_section.rindex(r"\end{table}") + len(r"\end{table}"):].strip()
    original_copy_summary = re.search(r"\\rev\{ISO\+examples has[\s\S]*?\}", tail).group(0)
    higher_count = sum(r["iso_examples_higher"] for r in contrasts)
    if higher_count == 30:
        copy_summary = original_copy_summary
    else:
        copy_summary = (
            r"\rev{ISO+examples has a higher lexical copy rate than Baseline in "
            f"{higher_count} of the 30 matched comparisons across prompting strategies, "
            r"models, and datasets.}"
        )
        tail = tail.replace(original_copy_summary, copy_summary)
    methods = (
        r"\section[Output Characteristics]{\rev{Output Characteristics}}" + "\n"
        r"\label{supp:output_characteristics}" + "\n\n"
        r"\rev{We report output word count, compression ratio, and lexical overlap with the "
        r"source for all main-study configurations. Words are counted by splitting on "
        r"whitespace. Compression is the number of output words divided by the number "
        r"of source words, calculated separately for each test item and then averaged. "
        r"Values below 1 indicate shorter outputs than sources; values above 1 indicate "
        r"longer outputs.}" + "\n\n" + new_definition + "\n\n"
        r"\rev{For each configuration and selection, the three measures are averaged over "
        r"all test rows. For one-shot and random few-shot, we report the mean and sample "
        r"standard deviation of these averages across seeds 42, 44, and 46. The other "
        r"strategies are evaluated once per dataset--model--prompt combination. All "
        r"outputs are retained, including empty responses and outputs reaching the "
        r"generation limit.}" + "\n\n"
    )
    base.write_text(OUT / "S4_seccion_actualizada.tex", methods + combined + "\n" + tail + "\n")
    base.write_text(OUT / "cambios_texto.txt",
                    "S4: CALCULO CON MOSES\n\n"
                    "ANTIGUO (buscar el parrafo):\n" + old_definition + "\n\n"
                    "NUEVO:\n" + new_definition + "\n\n"
                    "Sustituir las seis tablas: solo cambia Lexical overlap, tanto sus medias "
                    "como sus desviaciones entre semillas. Words y Compression no cambian.\n"
                    f"ISO+examples supera a Baseline en {higher_count}/30 comparaciones de copia.\n"
                    "No se modifica el suplemento de Downloads ni se publica ningun archivo.\n")

    # Read back the actual .tex files and verify all displayed means/SDs, including
    # the unchanged columns. This also checks the order and labels of the six tables.
    parsed_means = parsed_sd = 0
    for name, (model, dataset) in zip(table_files, itertools.product(["llama", "mixtral"], base.SIZES)):
        text = (OUT / name).read_text(encoding="utf-8")
        assert re.search(r"\\label\{([^}]+)\}", text).group(1) == f"tab:descriptors_{dataset}_{model}"
        records = [l for l in text.splitlines() if "&" in l and "Prompt &" not in l]
        assert len(records) == 15
        for line, (prompt, strategy) in zip(records, itertools.product(base.PROMPTS, base.STRATEGIES)):
            row = by_key[(model, dataset, prompt, strategy)]
            cells = line.split(r"\\")[0].split("&")
            for field, (measure, digits, scale) in zip(cells[2:], base.FORMATS):
                numbers = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", field)
                assert numbers[0] == f"{float(row[measure + '_mean']) * scale:,.{digits}f}"
                parsed_means += 1
                if int(row["selections"]) == 3:
                    assert numbers[1] == f"{float(row[measure + '_seed_sd']) * scale:,.{digits}f}"
                    parsed_sd += 1
    assert parsed_means == 270 and parsed_sd == 108

    validation = OUT / "latex_validation"
    validation.mkdir()
    base.write_text(validation / "main.tex",
                    "\\documentclass[11pt]{article}\n"
                    "\\usepackage[a4paper,margin=1in]{geometry}\n"
                    "\\usepackage[T1]{fontenc}\n\\usepackage[utf8]{inputenc}\n"
                    "\\usepackage{booktabs,float}\n\\newcommand{\\rev}[1]{#1}\n"
                    "\\setcounter{section}{3}\n\\begin{document}\n"
                    "\\input{../S4_seccion_actualizada.tex}\n\\end{document}\n")
    for path, digest in input_hashes.items():
        assert base.sha(ROOT / path) == digest, path
    for path, digest in protected.items():
        assert base.sha(ROOT / path) == digest, path
    assert repository_state() == public_before
    if supplement_before:
        assert base.sha(supplement) == supplement_before
    changes = [row["change_percentage_points"] for row in method_rows]
    result = dict(
        status="complete", configurations=162, evaluated_rows=20142, reported_rows=90,
        tokenizer="English MosesTokenizer", library="sacremoses", version=VERSION,
        tokenizer_options=dict(lang="en", escape=False, aggressive_dash_splits=False),
        matching="Unicode casefold after tokenization; exclude tokens with no alphanumeric character",
        formula="Retained output-token occurrences present in source-token set / retained output tokens; zero if no retained output tokens",
        no_stemming=True, no_lemmatization=True, no_stopword_removal=True,
        baseline_item_copy_values_verified=20142,
        words_and_compression_unchanged=True, previous_s4_preserved=True,
        joint_results_preserved=True, public_repository_unchanged=True,
        supplied_supplement_unchanged=True,
        displayed_means_verified=parsed_means, displayed_standard_deviations_verified=parsed_sd,
        iso_examples_higher_than_baseline=higher_count, matched_comparisons=30,
        min_change_percentage_points=min(changes), max_change_percentage_points=max(changes),
        mean_change_percentage_points=statistics.mean(changes),
        new_inference_calls=0, new_six_metric_evaluations=0,
        generator_file=Path(__file__).relative_to(ROOT).as_posix(), generator_sha256=base.sha(__file__),
        source_hashes=input_hashes, protected_hashes=protected,
        output_hashes={p.relative_to(OUT).as_posix(): base.sha(p)
                       for p in sorted(OUT.rglob("*")) if p.is_file()},
    )
    base.dump(OUT / "verification.json", result)
    base.write_text(OUT / "LEEME.txt",
                    "S4 - MOSES, SIN DISTINCION DE MAYUSCULAS Y SIN TOKENS SOLO DE PUNTUACION\n\n"
                    "Tablas: S4_tablas_actualizadas.tex\n"
                    "Seccion completa: S4_seccion_actualizada.tex\n"
                    "Parrafo antiguo y nuevo: cambios_texto.txt\n"
                    "Comparacion con el calculo anterior: tokenization_comparison_90.csv\n\n"
                    "Se usan las 162 configuraciones actuales, incluyendo los 18 few-metric nuevos.\n"
                    "Solo cambia el solapamiento lexico. Se conserva el conteo por espacios "
                    "para Words y Compression. La copia se calcula por item y luego se promedia; "
                    "para one-shot y few-random se conserva la media y SD muestral entre semillas.\n"
                    "Los calculos anteriores siguen en la carpeta S4; no se borran ni sobrescriben.\n"
                    "El analisis estadistico de SARI no cambia. No se publica ningun archivo.\n")
    archive = OUT / "S4_moses.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for path in sorted(OUT.rglob("*")):
            if path.is_file() and path != archive:
                z.write(path, path.relative_to(OUT).as_posix())
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
    print(json.dumps({k: v for k, v in result.items()
                      if k not in ["source_hashes", "protected_hashes", "output_hashes"]}, indent=2))


if __name__ == "__main__":
    main()
