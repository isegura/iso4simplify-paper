"""Build isolated S3 LaTeX tables from the certified new joint analysis."""
from pathlib import Path
import hashlib
import json
import re

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = ROOT / 'experiments/joint_analysis_all_pairs'
OUT = HERE / 'integration/S3'
CAPTIONS = {
    '01_global_sari.tex': 'Global SARI comparisons.',
    '02_local_sari.tex': 'SARI comparisons within each model--dataset combination.',
    '03_omnibus_sari.tex': 'Cluster-robust Wald tests of main effects and interactions.',
}
LABELS = {
    'iso_minus_baseline': 'ISO -- Baseline',
    'iso_examples_minus_baseline': 'ISO+examples -- Baseline',
    'iso_examples_minus_iso': 'ISO+examples -- ISO',
    'one_minus_zero': 'One -- Zero',
    'few_random_minus_zero': 'Few-random -- Zero',
    'few_metric_minus_zero': 'Few-metric -- Zero',
    'few_retrieval_minus_zero': 'Retrieval -- Zero',
    'few_random_minus_one': 'Few-random -- One',
    'few_metric_minus_one': 'Few-metric -- One',
    'few_retrieval_minus_one': 'Retrieval -- One',
    'few_metric_minus_few_random': 'Few-metric -- Few-random',
    'few_retrieval_minus_few_random': 'Retrieval -- Few-random',
    'few_retrieval_minus_few_metric': 'Retrieval -- Few-metric',
    'mixtral_minus_llama': 'Mixtral -- Llama',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, text):
    if path.exists():
        assert path.read_text(encoding='utf-8') == text, f'Refusing overwrite: {path}'
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(text)


def qfmt(value):
    return r'$<0.001$' if value < .001 else f'{value:.3f}'


def scalar_fields(row):
    return [f'{row.effect:+.3f}',
            f'[{row.bootstrap_ci_low:+.3f}, {row.bootstrap_ci_high:+.3f}]', qfmt(row.q_bh)]


def omnibus_fields(row):
    return [f'{row.F:.3f}', str(int(row.df_num)), str(int(row.df_denom)), qfmt(row.q_bh)]


def term_label(term):
    return r' $\times$ '.join({'prompt': 'prompt type', 'condition': 'strategy'}.get(v, v)
                              for v in term.split('*'))


def main():
    original_hashes = {p.relative_to(ROOT).as_posix(): sha(p)
                       for p in (SOURCE / 'results').iterdir() if p.is_file()}
    new_cert = json.loads((HERE / 'results/complete.json').read_text(encoding='utf-8'))
    for filename, digest in new_cert['output_hashes'].items():
        assert sha(ROOT / filename) == digest, filename
    specs = [
        ('01_global_sari_table.tex', 'global_sari.csv', '01_global_sari.tex', 14, 'tab:unified_global_sari'),
        ('02_local_sari.tex', 'local_sari.csv', '02_local_sari.tex', 78, 'tab:unified_local_sari'),
        ('03_omnibus_sari.tex', 'omnibus_sari.csv', '03_omnibus_sari.tex', 15, 'tab:unified_omnibus_sari'),
    ]
    tables, audit = [], []
    changed_cells = 0
    for source_name, csv_name, target_name, nrows, label in specs:
        original = (SOURCE / 'supplement_ready' / source_name).read_text(encoding='utf-8-sig')
        old = pd.read_csv(SOURCE / 'results' / csv_name, float_precision='round_trip')
        new = pd.read_csv(HERE / 'results' / csv_name, float_precision='round_trip')
        assert len(old) == len(new) == nrows
        key = 'term' if csv_name == 'omnibus_sari.csv' else 'contrast_id'
        assert old[key].tolist() == new[key].tolist()
        result, row_index = [], 0
        for line in original.splitlines():
            if r'\clearpage' in line:
                continue
            if line.startswith(r'\begin{table}'):
                result.append(r'\begin{table}[H]')
                continue
            if line.startswith(r'\caption{'):
                suffix = line[line.index(r'\label{'):] if r'\label{' in line else ''
                result.append(r'\caption{' + CAPTIONS[target_name] + '}' + suffix)
                continue
            if '&' not in line or r'\\' not in line:
                result.append(line)
                continue
            prefix, suffix = line.split(r'\\', 1)
            cells = [c.strip() for c in prefix.split('&')]
            if cells[0] in ('Contrast', 'Model', 'Term'):
                result.append(line)
                continue
            before, after = old.iloc[row_index], new.iloc[row_index]
            if key == 'term':
                assert cells[0] == term_label(after.term)
                offset = 1
                previous_fields, current_fields = omnibus_fields(before), omnibus_fields(after)
            else:
                name = after.contrast_id.split('/')[0]
                offset = 3 if csv_name == 'local_sari.csv' else 1
                assert cells[offset - 1] == LABELS[name]
                if offset == 3:
                    assert cells[0] == {'llama': 'Llama', 'mixtral': 'Mixtral'}[after.model]
                    assert cells[1] == {'cochrane': 'Cochrane', 'plaba': 'PLABA', 'tsar2025': 'TSAR'}[after.dataset]
                previous_fields, current_fields = scalar_fields(before), scalar_fields(after)
            assert cells[offset:] == previous_fields, (source_name, row_index, cells[offset:], previous_fields)
            for column, (earlier, current) in enumerate(zip(previous_fields, current_fields), offset):
                changed = current != earlier
                cells[column] = current
                changed_cells += int(changed)
            result.append(' & '.join(cells) + r' \\')
            if suffix.strip():
                result.append(suffix.strip())
            audit.append(dict(table=target_name, identifier=after[key], fields=current_fields,
                              changed_at_display_precision=[a != b for a, b in zip(previous_fields, current_fields)]))
            row_index += 1
        assert row_index == nrows
        rendered = '\n'.join(result).strip() + '\n'
        assert rendered.count('\\label{' + label + '}') == 1
        assert r'\rev{' not in rendered
        write(OUT / target_name, rendered)
        tables.append(rendered)
    combined = '\n\n'.join(tables) + '\n\\clearpage\n'
    write(OUT / 'S3_tablas_actualizadas.tex', combined)
    instructions = '''S3 — tablas del nuevo analisis conjunto

Sustituir exclusivamente las tres tablas actuales de S3 por S3_tablas_actualizadas.tex.
Mantener el titulo, la etiqueta supp:statistical_analysis y los parrafos metodologicos.
Las etiquetas de las tablas se conservan. Si S2 contiene las primeras seis tablas,
estas seran S7 (global), S8 (local) y S9 (Wald).

La primera tabla usa [H], con el paquete float ya incorporado al suplemento.
Las otras dos usan longtable: aparecen donde se escriben y pueden continuar
en varias paginas. No anadir [H] a longtable ni envolverlo en otro table.
El unico clearpage del archivo va despues de la ultima tabla, antes de S4.

Las diferencias, los intervalos y los estadisticos F se muestran con tres decimales,
igual que antes. Los q menores de 0.001 se muestran como <0.001; los demas q se
redondean a tres decimales. Las tablas no incluyen marcas rev y sus leyendas
se limitan a describir el contenido. Los intervalos son los bootstrap puntuales,
no los intervalos t.

Las familias siguen siendo 14 contrastes globales, 78 locales y 15 Wald.
Esta entrega no cambia resultados antiguos, el articulo ni el repositorio publico.
'''
    write(OUT / 'LEEME.txt', instructions)
    validation = r'''\documentclass[11pt]{article}
\usepackage[a4paper,margin=1in]{geometry}
\usepackage{amsmath,booktabs,array,longtable,float,xcolor,soul}
\sethlcolor{yellow}
\newcommand{\rev}[1]{\hl{#1}}
\renewcommand{\thetable}{S\arabic{table}}
\begin{document}
\setcounter{table}{6}
\input{../S3_tablas_actualizadas.tex}
\end{document}
'''
    write(OUT / 'latex_validation/main.tex', validation)
    for filename, digest in original_hashes.items():
        assert sha(ROOT / filename) == digest, filename
    assert len(audit) == 107
    proof = dict(status='numeric_values_and_labels_verified', rows=dict(global_contrasts=14, local_contrasts=78, Wald_tests=15),
                 displayed_numeric_cells=336, changed_display_cells=changed_cells,
                 intervals='pointwise percentile source-group bootstrap',
                 preserved_labels=[spec[-1] for spec in specs], original_results_unchanged=True,
                 original_results_sha256=original_hashes,
                 new_completion_sha256=sha(HERE / 'results/complete.json'),
                 table_checks=audit,
                 output_sha256={p.name: sha(p) for p in OUT.iterdir() if p.is_file() and p.name != 'verification.json'})
    proof['revision_markup'] = 'none'
    proof['captions'] = CAPTIONS
    write(OUT / 'verification.json', json.dumps(proof, indent=2, ensure_ascii=False) + '\n')
    print('Prepared 3 complete S3 tables: 14 + 78 + 15 rows; no revision markup; concise captions.')
    print('Labels preserved; original results unchanged. File:', OUT / 'S3_tablas_actualizadas.tex')


if __name__ == '__main__':
    main()
