"""Prepare six complete LaTeX tables without changing the supplied supplement."""
from pathlib import Path
import hashlib
import json
import re

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = Path(r'C:\Users\isegu\Downloads\supplementary_material.tex')
if not SOURCE.exists():
    # The retained review copy has the identical S2 tables.
    SOURCE = ROOT / 'experiments/final_review_20261126/latex_validation_refs/main.tex'
OUT = HERE / 'integration/S2'
METRICS = ['BLEU', 'SARI', 'BERTScore-F1', 'MeaningBERT', 'FKGL', 'FRE']
PROMPTS = ['minimal', 'iso', 'iso_examples']
STRATEGIES = ['zero', 'one', 'few_random', 'few_metric', 'few_retrieval']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def braced(text, opening):
    depth = 0
    for i in range(opening, len(text)):
        if text[i] not in '{}':
            continue
        j = i - 1
        while j >= 0 and text[j] == '\\':
            j -= 1
        if (i - 1 - j) % 2:
            continue
        depth += 1 if text[i] == '{' else -1
        if depth == 0:
            return text[opening + 1:i], i + 1
    raise ValueError('Unclosed brace')


def unwrap(text, command):
    prefix = '\\' + command + '{'
    while prefix in text:
        start = text.index(prefix)
        body, end = braced(text, start + len(prefix) - 1)
        text = text[:start] + body + text[end:]
    return text


def plain(text):
    return unwrap(unwrap(text, 'textbf'), 'rev')


def write(path, text):
    if path.exists():
        assert path.read_text(encoding='utf-8') == text, f'Existing delivery differs: {path}'
        return
    with path.open('x', encoding='utf-8', newline='\n') as handle:
        handle.write(text)


def main():
    source_sha = sha(SOURCE)
    text = SOURCE.read_text(encoding='utf-8-sig')
    start = text.index(r'\section{Detailed Results}')
    end = text.index(r'\section[Statistical Analysis]', start)
    original_tables = re.findall(r'\\begin\{table\}(?:\[[^]]*\])?[\s\S]*?\\end\{table\}', text[start:end])
    assert len(original_tables) == 6
    values = pd.read_csv(HERE / 'results/six_metric_table_values.csv', float_precision='round_trip')
    old = pd.read_csv(ROOT / 'experiments/updated_result_tables/delivery/table_values_full_precision.csv', float_precision='round_trip')
    tables = []
    checks = []
    highlights = []
    changed_values = 0
    for index, original in enumerate(original_tables):
        dataset = ['cochrane', 'plaba', 'tsar2025'][index // 2]
        model = ['llama', 'mixtral'][index % 2]
        subset = values[values.dataset.eq(dataset) & values.model.eq(model)].copy()
        subset['display'] = (subset['mean'] * subset.display_scale).map(lambda x: f'{x:.2f}')
        best = {m: (subset[subset.metric.eq(m)]['display'].astype(float).min() if m == 'FKGL'
                    else subset[subset.metric.eq(m)]['display'].astype(float).max()) for m in METRICS}
        updated = []
        row = 0
        for line in original.splitlines():
            if line.strip() == r'\\':
                continue  # redundant empty row, no data
            if '&' not in line or r'\\' not in line:
                updated.append(line)
                continue
            prefix, suffix = line.split(r'\\', 1)
            columns = [c.strip() for c in prefix.split('&')]
            if len(columns) != 8 or plain(columns[1]) == 'Strategy':
                updated.append(line)
                continue
            prompt = PROMPTS[row // 5]
            strategy = STRATEGIES[row % 5]
            assert plain(columns[1]).split('$')[0].replace('-', '_') == strategy
            for col, metric in enumerate(METRICS, 2):
                rec = subset[subset.prompt.eq(prompt) & subset.strategy.eq(strategy) & subset.metric.eq(metric)].iloc[0]
                previous = old[old.dataset.eq(dataset) & old.model.eq(model) & old.prompt.eq(prompt) &
                               old.strategy.eq(strategy) & old.metric.eq(metric)].iloc[0]
                old_numbers = re.findall(r'\d+(?:\.\d+)?', plain(columns[col]))
                assert old_numbers[0] == f"{previous['mean'] * previous['display_scale']:.2f}"
                is_best = bool(float(rec['display']) == best[metric])
                if strategy == 'few_metric':
                    displayed = rec['display']
                    is_changed = displayed != old_numbers[0]
                    cell = '\\rev{' + displayed + '}' if is_changed else displayed
                    changed_values += int(is_changed)
                    if is_best:
                        cell = '\\textbf{' + cell + '}'
                    columns[col] = cell
                else:
                    assert rec['display'] == old_numbers[0]
                    if pd.notna(rec.sample_sd):
                        assert old_numbers[1] == f'{rec.sample_sd * rec.display_scale:.2f}'
                    was_bold = r'\textbf{' in columns[col]
                    if was_bold and not is_best:
                        columns[col] = unwrap(columns[col], 'textbf')
                    elif is_best and not was_bold:
                        raise AssertionError('Unexpected new best value outside few-metric')
                shown = re.findall(r'\d+(?:\.\d+)?', plain(columns[col]))
                assert shown[0] == rec['display']
                assert (r'\textbf{' in columns[col]) == is_best
                checks.append(dict(dataset=dataset, model=model, prompt=prompt, strategy=strategy, metric=metric,
                                   display=shown[0], bold=is_best))
                if is_best:
                    highlights.append(checks[-1])
            updated.append(' & '.join(columns) + r' \\')
            if suffix.strip():
                updated.append(suffix.strip())
            row += 1
        assert row == 15
        updated[0] = r'\begin{table}[p]'
        result = '\n'.join(updated) + '\n\\clearpage\n'
        label = re.search(r'\\label\{([^}]+)\}', result)[1]
        assert label == f"tab:{'tsar' if dataset == 'tsar2025' else dataset}_{model}"
        tables.append((f'{index+1:02d}_{dataset}_{model}.tex', result))
    assert len(checks) == 540 and changed_values == 106
    OUT.mkdir(parents=True, exist_ok=True)
    for name, table in tables:
        write(OUT / name, table)
    write(OUT / 'S2_tablas_completas.tex', '\n'.join(table for _, table in tables))
    validation = OUT / 'latex_validation'
    validation.mkdir(exist_ok=True)
    preamble = r'''\documentclass[11pt]{article}
\usepackage[a4paper,margin=1in]{geometry}
\usepackage{booktabs,array,multirow,graphicx,xcolor,soul}
\sethlcolor{yellow}
\newcommand{\rev}[1]{\hl{#1}}
\renewcommand{\thetable}{S\arabic{table}}
\begin{document}
'''
    write(validation / 'main.tex', preamble + '\n'.join(table for _, table in tables) + '\n\\end{document}\n')
    assert sha(SOURCE) == source_sha
    proof = dict(tables=6, configurations=90, numeric_mean_cells_verified=540,
                 replacement_metric_rows=18, mean_cells_changed_at_display_precision=106,
                 unchanged_displayed_metric_cells=['llama/cochrane/iso_examples/few_metric/FKGL',
                                                  'llama/plaba/iso_examples/few_metric/FKGL'],
                 random_standard_deviations_unchanged=True, labels_preserved=True,
                 bold_policy='best displayed mean; minimum FKGL; maximum others; visible ties retained',
                 source_supplement_unchanged=True, source_supplement_path=str(SOURCE),
                 source_supplement_sha256=source_sha,
                 new_results_sha256=sha(HERE / 'results/six_metric_table_values.csv'),
                 highlights=highlights,
                 output_sha256={p.name: sha(p) for p in OUT.iterdir() if p.is_file() and p.name != 'verification.json'})
    write(OUT / 'verification.json', json.dumps(proof, indent=2, ensure_ascii=False) + '\n')
    print('Prepared 6 complete tables; all 540 means, unchanged SDs and best-value boldface verified.')
    print('Combined file:', OUT / 'S2_tablas_completas.tex')
    print('Original supplement and historical results unchanged.')


if __name__ == '__main__':
    main()
