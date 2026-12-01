"""Isolated ablation reanalysis using existing SARI only; never generates or scores text."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import sys

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / 'experiments/focused_ablation'
CORE = ROOT / 'experiments/reviewer2_concern2/statistics_core.py'
sys.path.insert(0, str(CORE.parent))
from statistics_core import fit_clustered, test_contrasts, adjust_by_family, cluster_bootstrap

SEED = 20261104  # Same seed as the current unified main-study analysis.
REPETITIONS = 10000
EXPECTED = {'cochrane': (125, 125, 0), 'plaba': (148, 110, 38), 'tsar2025': (100, 100, 0)}
MODELS = {'Llama 3.1 8B': ('llama3_1_8b', 'llama', BASE),
          'Mixtral 8x7B': ('mixtral_latest', 'mixtral', BASE / 'mixtral')}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path, hashes):
    hashes[path.relative_to(ROOT).as_posix()] = sha(path)
    return pd.read_csv(path, keep_default_na=False, dtype={'text_id': str}, float_precision='round_trip')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def assemble():
    hashes = {}
    tests, references, cluster_rows = {}, {}, []
    for d, expected in EXPECTED.items():
        test = read(ROOT / f'data/{d}/{d}_test.csv', hashes)
        sizes = test.groupby('text_id', sort=False).size()
        require((len(test), len(sizes), int((sizes == 2).sum())) == expected, f'Counts: {d}')
        require(int(sizes.max()) <= 2, f'Unexpected reference multiplicity: {d}')
        require(test.groupby('text_id').original.nunique().max() == 1, f'Source ID collision: {d}')
        tests[d] = test
        references[d] = [[r] for r in test.reference]
        cluster_rows.extend(dict(dataset=d, text_id=key, cluster_id=d+'/'+key, n_pairs=int(n))
                            for key, n in sizes.items())
    gold = read(ROOT / 'data/tsar2025/tsar2025_test_200.csv', hashes)
    tsar = {}
    for r in gold.itertuples():
        tsar.setdefault(re.match(r'\d+', r.text_id).group(), []).append(r.reference)
    references['tsar2025'] = [tsar[key] for key in tests['tsar2025'].text_id]
    require(all(len(r) == 2 for r in references['tsar2025']), 'TSAR references')
    clusters = pd.DataFrame(cluster_rows)
    lookup = dict(zip(clusters.cluster_id, clusters.index))
    cells, values, raw_values = [], [], []
    original_pairs = {}
    for model, (short, family, folder) in MODELS.items():
        for d in EXPECTED:
            test = tests[d]
            saved = {}
            for prompt in ('minimal', 'iso', 'iso_examples'):
                path = ROOT / f'outputs/{family}_512/predictions_{short}_{d}_{prompt}_zero.csv'
                frame = read(path, hashes)
                require(frame[['text_id', 'original', 'reference']].equals(test[['text_id', 'original', 'reference']]), f'Comparator alignment: {path}')
                saved[prompt] = frame
            loaded = {}
            for prompt in ('iso', 'iso_examples'):
                pairs = read(folder / f'statistics/{d}_{prompt}_paired_items.csv', hashes)
                ablated = read(folder / f'predictions/{family}/predictions_{short}_{d}_{prompt}_ablated_zero.csv', hashes)
                require(ablated[['text_id', 'original', 'reference']].equals(test[['text_id', 'original', 'reference']]), 'Ablated alignment')
                require(pairs.text_id.tolist() == test.text_id.tolist(), 'Pair IDs')
                require(pairs.row_index.astype(int).tolist() == list(range(len(test))), 'Pair row indexes')
                require(pairs.source.tolist() == test.original.tolist(), 'Pair sources')
                require([json.loads(r) for r in pairs.references_json] == references[d], 'Pair references')
                require(pairs.original_output.tolist() == saved[prompt].prediction.tolist(), 'Full outputs')
                require(pairs.ablated_output.tolist() == ablated.prediction.tolist(), 'Ablated outputs')
                np.testing.assert_array_equal(np.round(pairs.original_SARI.to_numpy(float), 2), saved[prompt].SARI.to_numpy(float))
                loaded[prompt] = pairs
                original_pairs[(model, d, prompt)] = pairs
                secondary = read(BASE / f'combined/baseline_comparisons/{short}_{d}_{prompt}_paired_items.csv', hashes)
                for col in ('row_index', 'text_id', 'source', 'references_json', 'ablated_output', 'ablated_SARI'):
                    require(secondary[col].tolist() == pairs[col].tolist(), f'Secondary alignment: {col}')
                require(secondary.baseline_output.tolist() == saved['minimal'].prediction.tolist(), 'Baseline outputs')
                np.testing.assert_array_equal(np.round(secondary.baseline_SARI.to_numpy(float), 2), saved['minimal'].SARI.to_numpy(float))
                loaded['minimal'] = secondary
            for prompt in ('minimal', 'iso', 'iso_examples', 'iso_ablated', 'iso_examples_ablated'):
                if prompt.endswith('_ablated'):
                    raw = loaded[prompt.removesuffix('_ablated')].ablated_SARI.to_numpy(float)
                    score = np.round(raw, 2)
                else:
                    raw = loaded[prompt]['baseline_SARI' if prompt == 'minimal' else 'original_SARI'].to_numpy(float)
                    score = saved[prompt].SARI.to_numpy(float)
                require(np.isfinite(score).all() and np.isfinite(raw).all(), 'Nonfinite scores')
                np.testing.assert_allclose(score*100, np.round(score*100), atol=1e-8, rtol=0)
                cells.append(dict(model=model, dataset=d, configuration=prompt, n_pairs=len(test), n_sources=test.text_id.nunique()))
                values.append(score)
                raw_values.append(raw)
    cells = pd.DataFrame(cells)
    sums = np.zeros((len(clusters), len(cells)))
    counts = np.zeros_like(sums, dtype=int)
    for i, cell in cells.iterrows():
        groups = np.array([lookup[cell.dataset+'/'+key] for key in tests[cell.dataset].text_id])
        sums[:, i] = np.bincount(groups, weights=values[i], minlength=len(clusters))
        counts[:, i] = np.bincount(groups, minlength=len(clusters))
    old = read(BASE / 'combined/wilcoxon_bh/all_24_comparisons.csv', hashes)
    records, weights = [], []
    for family in ('primary', 'secondary'):
        for model in MODELS:
            for d in EXPECTED:
                for prompt in ('iso', 'iso_examples'):
                    comparator = prompt if family == 'primary' else 'minimal'
                    select = (cells.model == model) & (cells.dataset == d)
                    a = cells.index[select & (cells.configuration == prompt+'_ablated')].item()
                    b = cells.index[select & (cells.configuration == comparator)].item()
                    w = np.zeros(len(cells)); w[a] = 1; w[b] = -1
                    weights.append(w)
                    previous = old[(old.family == family) & (old.model == model) & (old.dataset == d) & (old.prompt == prompt)]
                    require(len(previous) == 1, 'Old contrast inventory')
                    previous = previous.iloc[0]
                    raw_delta = float((raw_values[a]-raw_values[b]).mean())
                    np.testing.assert_allclose(raw_delta, previous.delta_SARI, atol=1e-10, rtol=0)
                    records.append(dict(family=family, model=model, dataset=d, prompt=prompt,
                        comparison='ablated_minus_full' if family == 'primary' else 'ablated_minus_baseline',
                        n_pairs=len(values[a]), n_sources=EXPECTED[d][1],
                        ablated_SARI=float(values[a].mean()), comparator_SARI=float(values[b].mean()),
                        raw_delta_SARI=raw_delta, direct_pair_delta=float((values[a]-values[b]).mean()),
                        old_delta_SARI=float(previous.delta_SARI), old_ci95_low=float(previous.ci95_low),
                        old_ci95_high=float(previous.ci95_high), old_p_wilcoxon=float(previous.p_wilcoxon),
                        old_q_bh=float(previous.q_bh_family12), old_significant=bool(previous.significant_bh_family12)))
    require(len(records) == len(old) == 24 and len(cells) == 30, '24 contrasts / 30 cells')
    require(len(clusters) == 335 and counts.sum() == 3730, 'Joint dimensions')
    return cells, clusters, sums, counts, pd.DataFrame(records), np.array(weights), hashes


def independent_bh(p):
    order = np.argsort(p)
    adjusted = np.minimum.accumulate((np.asarray(p)[order]*len(p)/np.arange(1, len(p)+1))[::-1])[::-1]
    out = np.empty(len(p)); out[order] = np.minimum(adjusted, 1)
    return out


def verify_bootstrap(sums, counts, datasets, weights, draws):
    """Independent expanded-pair oracle for every draw, with the core's RNG order."""
    rng = np.random.default_rng(SEED)
    strata = [np.flatnonzero(datasets == d) for d in sorted(set(datasets))]
    for start in range(0, REPETITIONS, 128):
        size = min(128, REPETITIONS-start)
        multiplicities = np.zeros((size, len(datasets)), dtype=int)
        for group in strata:
            multiplicities[:, group] = rng.multinomial(len(group), np.full(len(group), 1/len(group)), size=size)
        require(all(np.all(multiplicities[:, g].sum(axis=1) == len(g)) for g in strata), 'Bootstrap source count')
        expanded_means = np.zeros((size, sums.shape[1]))
        for j in range(sums.shape[1]):
            rows = np.flatnonzero(counts[:, j])
            # Each source's complete count is multiplied by one shared integer.
            denominator = (multiplicities[:, rows]*counts[rows, j]).sum(axis=1)
            numerator = (multiplicities[:, rows]*sums[rows, j]).sum(axis=1)
            expanded_means[:, j] = numerator / denominator
        np.testing.assert_allclose(draws[start:start+size], expanded_means @ weights.T, atol=1e-12, rtol=0)


def tables(results, dest):
    for family in ('primary', 'secondary'):
        caption = ('Ablated minus full prompt' if family == 'primary' else 'Ablated minus baseline prompt')
        lines = [r'% Standalone replacement statistical table for S6; requires booktabs, longtable, pdflscape.',
                 r'\begin{landscape}',
                 r'\begingroup\scriptsize\setlength{\tabcolsep}{2.5pt}',
                 r'\begin{longtable}{@{}lllrrrrrrrlrrl@{}}',
                 '\\caption{'+caption+r'. Pair-weighted SARI means; source-cluster CR1 two-sided t tests and pointwise 95\% paired source-group percentile bootstrap intervals (10,000 draws). BH within the 12-test '+family+r' family.}\label{tab:supp_org_'+family+r'}\\',
                 r'\toprule Model & Data & Prompt & $n$ & $G$ & Abl. & Comp. & $\Delta$ & SE & $t$ & 95\% CI & $p$ & $q$ & Sig. \\ \midrule',
                 r'\endfirsthead',
                 r'\toprule Model & Data & Prompt & $n$ & $G$ & Abl. & Comp. & $\Delta$ & SE & $t$ & 95\% CI & $p$ & $q$ & Sig. \\ \midrule',
                 r'\endhead\bottomrule\endfoot']
        for r in results[results.family == family].itertuples():
            model = 'Llama' if r.model.startswith('Llama') else 'Mixtral'
            data = {'cochrane': 'Cochrane', 'plaba': 'PLABA', 'tsar2025': 'TSAR~2025'}[r.dataset]
            prompt = 'ISO' if r.prompt == 'iso' else 'ISO+ex.'
            lines.append(f'{model} & {data} & {prompt} & {r.n_pairs} & {r.n_sources} & {r.ablated_SARI:.3f} & {r.comparator_SARI:.3f} & {r.delta_SARI:+.3f} & {r.standard_error:.3f} & {r.t_statistic:.3f} & [{r.ci95_low:.3f}, {r.ci95_high:.3f}] & {r.p:.3g} & {r.q_bh:.3g} & '+('Yes' if r.significant_bh else 'No')+r' \\')
        lines.extend([r'\end{longtable}', r'\endgroup', r'\end{landscape}'])
        (dest / f'S6_{family}.tex').write_text('\n'.join(lines)+'\n', encoding='utf-8')


def execute(output):
    require(not output.exists(), 'Refusing to overwrite an existing output directory')
    protected = {p.relative_to(ROOT).as_posix(): sha(p) for p in BASE.rglob('*') if p.is_file()}
    cells, clusters, sums, counts, meta, weights, hashes = assemble()
    means, covariance = fit_clustered(sums, counts)
    df = meta.n_sources.to_numpy()-1
    result = test_contrasts(means, covariance, weights, df)
    draws, intervals = cluster_bootstrap(sums, counts, clusters.dataset.to_numpy(), weights,
                                         repetitions=REPETITIONS, seed=SEED)
    verify_bootstrap(sums, counts, clusters.dataset.to_numpy(), weights, draws)
    repeated, _ = cluster_bootstrap(sums, counts, clusters.dataset.to_numpy(), weights,
                                    repetitions=REPETITIONS, seed=SEED)
    np.testing.assert_array_equal(draws, repeated)
    out = meta[['family', 'model', 'dataset', 'prompt', 'comparison', 'n_pairs', 'n_sources', 'ablated_SARI', 'comparator_SARI']].copy()
    out['delta_SARI'] = result['effect']
    np.testing.assert_allclose(out.delta_SARI, meta.direct_pair_delta, atol=1e-12, rtol=0)
    out['standard_error'] = result['standard_error']
    out['ci95_low'], out['ci95_high'] = intervals
    out['t_statistic'] = out.delta_SARI/out.standard_error
    out['df'] = df
    out['p'] = result['p']
    out['q_bh'] = adjust_by_family(out.p, out.family)
    out['significant_bh'] = out.q_bh < .05
    out['t_ci95_low'], out['t_ci95_high'] = result['t_ci_low'], result['t_ci_high']
    for family in ('primary', 'secondary'):
        mask = out.family == family
        require(mask.sum() == 12, 'BH family size')
        np.testing.assert_allclose(out.loc[mask, 'q_bh'], independent_bh(out.loc[mask, 'p']), atol=1e-15, rtol=0)
    comparison = out.merge(meta[['family', 'model', 'dataset', 'prompt']+[c for c in meta if c.startswith('old_')]],
                           on=['family', 'model', 'dataset', 'prompt'], validate='one_to_one')
    comparison['delta_change_due_to_precision'] = comparison.delta_SARI-comparison.old_delta_SARI
    comparison['significance_changed'] = comparison.significant_bh != comparison.old_significant
    # Verify original input/results bytes immediately before any delivery is written.
    for name, digest in {**protected, **hashes}.items():
        require(sha(ROOT/name) == digest, f'Protected file changed: {name}')
    output.mkdir(parents=True)
    out.to_csv(output/'all_24_contrasts.csv', index=False)
    comparison.to_csv(output/'comparison_previous_vs_clustered.csv', index=False)
    cells.assign(SARI=means).to_csv(output/'cell_estimates.csv', index=False)
    clusters.to_csv(output/'clusters.csv', index=False)
    np.savez_compressed(output/'sufficient_statistics.npz', sums=sums, counts=counts, covariance=covariance, weights=weights)
    np.save(output/'bootstrap_contrasts.npy', draws)
    tables(out, output)
    (output/'S6_tables_preview.tex').write_text(
        '\\documentclass[a4paper,10pt]{article}\n\\usepackage[margin=18mm]{geometry}\n'
        '\\usepackage{booktabs,longtable,pdflscape}\n\\begin{document}\n'
        '\\input{S6_primary.tex}\n\\input{S6_secondary.tex}\n\\end{document}\n', encoding='utf-8')
    methodology = dict(status='complete', estimand='mean SARI(ablated)-SARI(comparator) across source-reference pairs; not equal-source means',
        design='one separate saturated 30-cell ablation model: 2 models x 3 datasets x 5 configurations; shared baseline included once',
        configurations=['minimal', 'iso', 'iso_examples', 'iso_ablated', 'iso_examples_ablated'],
        groups=335, response_instances=3730, parameters=30,
        clustering='dataset/text_id; all references, models and configurations for a source share a group',
        covariance='CR1 sandwich, same fit_clustered as main study; G/(G-1)*(N-1)/(N-p)',
        CR1_factor=335/334*3729/3700,
        test='two-sided t test of mean contrast using clustered SE; df=dataset source count minus 1 (124/109/99)',
        bootstrap=dict(repetitions=REPETITIONS, seed=SEED, method='percentile 2.5/97.5; pointwise, not simultaneous',
            resampling='multinomial source multiplicities, stratified by dataset; same draws across all configurations/models',
            estimator='sum(multiplicity * source SARI sum) / sum(multiplicity * source pair count), separately for each configuration; then subtract',
            preservation='each source multiplicity applies to all of its references and configurations; pair total can vary in PLABA'),
        multiplicity='BH separately within primary 12 and secondary 12; alpha 0.05; no all-24 replacement family',
        precision='Zero-shot main study uses stored per-instance SARI with two decimals. Comparators read saved SARI; existing raw ablated_SARI rounded to two decimals. No metric evaluated.',
        previous_precision='Old Wilcoxon used two decimals too; old displayed mean deltas and item-bootstrap CIs used unrounded scores. New descriptive means are for inference only, leaving original descriptive files unchanged.',
        precision_max_abs_delta_change=float(comparison.delta_change_due_to_precision.abs().max()),
        interpretation='Changes in p/q also reflect mean-vs-rank target and CR1 t inference, not solely clustering. Bootstrap changes reflect clustering, precision and fixed seed.',
        provenance='Correction after inspection of previous outcomes; not a preregistered analysis. Separate from main model, using its same statistical core and conventions.',
        limitations=['conditional on observed runs and test sources', 'no equivalence test or causal isolation of ISO', 'SARI does not directly measure organization or comprehension', 'historical runtime, prompt-length and capped-output limitations remain'],
        generation_calls=0, metric_evaluations=0, input_sha256=hashes,
        code_sha256={p.relative_to(ROOT).as_posix(): sha(p) for p in [Path(__file__), HERE/'test_analysis.py', CORE]},
        versions={name: importlib.metadata.version(name) for name in ['numpy', 'pandas', 'scipy']})
    (output/'methodology.json').write_text(json.dumps(methodology, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    qa = dict(alignment_all_24=True, plaba_pairs=148, plaba_sources=110, plaba_double_reference_sources=38,
        whole_source_multiplicities_all_10000_draws_verified=True, pair_weighted_estimand_verified=True,
        contrasts=24, families={'primary': 12, 'secondary': 12}, independent_BH_check=True,
        fixed_seed_full_bootstrap_repeat_exact=True, protected_file_count=len(protected), protected_sha256=protected,
        predictions_and_original_descriptives_unchanged=True)
    (output/'verification.json').write_text(json.dumps(qa, indent=2)+'\n', encoding='utf-8')
    changes = comparison[comparison.significance_changed]
    lines = ['# Corrección de la inferencia estadística de la ablación', '',
        'Análisis independiente de 24 contrastes: CR1 por fuente, t bilateral y BH en dos familias de 12. Intervalos percentiles puntuales del 95 % con 10 000 bootstrap por fuentes. No se generó ni puntuó texto; no se modificaron manuscritos, predicciones, descriptivos ni análisis anteriores.', '',
        '## Resultados', '']
    for family in ('primary', 'secondary'):
        subset = out[out.family == family]
        lines.append(f'- {family}: {int(subset.significant_bh.sum())}/12 contrastes con q < 0.05; rango de diferencias [{subset.delta_SARI.min():+.4f}, {subset.delta_SARI.max():+.4f}] SARI.')
    lines += ['', '## Cambios de significación', '']
    if changes.empty:
        lines.append('No cambia la significación de ningún contraste respecto de Wilcoxon/BH por familia de 12.')
    for r in changes.itertuples():
        lines.append(f'- {r.family}: {r.model}, {r.dataset}, {r.prompt}: q anterior={r.old_q_bh:.6g}; q nuevo={r.q_bh:.6g}; significativo anterior={r.old_significant}, nuevo={r.significant_bh}; delta={r.delta_SARI:+.4f}, IC=[{r.ci95_low:.4f}, {r.ci95_high:.4f}].')
    lines += ['', '## Contrastes secundarios significativos', '',
              '| Modelo | Dataset | Prompt | Delta SARI | IC bootstrap 95 % | q BH |',
              '|---|---|---|---:|---|---:|']
    for r in out[(out.family == 'secondary') & out.significant_bh].itertuples():
        lines.append(f'| {r.model} | {r.dataset} | {r.prompt} | {r.delta_SARI:+.4f} | [{r.ci95_low:.4f}, {r.ci95_high:.4f}] | {r.q_bh:.6g} |')
    lines += ['', '## Precisión y comparación', '',
        f'Puntuaciones individuales a dos decimales, como las celdas zero-shot del análisis principal. El Wilcoxon anterior usaba esa precisión, pero sus diferencias medias e intervalos publicados usaban puntuaciones sin redondear. Cambio absoluto máximo de delta debido exclusivamente a precisión: {methodology["precision_max_abs_delta_change"]:.8f} SARI. Los CSV descriptivos originales permanecen intactos.',
        'La tabla comparativa conserva los p de Wilcoxon, q BH por familia, deltas e intervalos anteriores. El cambio inferencial combina corrección por dependencia, contraste de medias en lugar de rangos y convenciones CR1/t. No atribuir todo cambio exclusivamente al agrupamiento.', '',
        '## Consecuencias científicas', '',
        'Se mantiene la conclusión estadística de la ablación: no se detecta un cambio de SARI al retirar el bloque en ninguna de las 12 comparaciones primarias. Tampoco cambia ninguna decisión secundaria. La ausencia de rechazo no demuestra equivalencia ni ausencia de efectos; SARI no mide directamente organización, jerarquía o comprensión. Los contrastes secundarios describen diferencias frente al baseline y no aíslan el efecto del bloque eliminado.', '',
        'Los resultados siguen condicionados a las ejecuciones y fuentes observadas. Se conservan las limitaciones de comparación histórica, longitud de prompt y salidas truncadas. La corrección por fuente resuelve la dependencia de PLABA, no estas otras limitaciones.', '',
        '## Verificación de alineación', '', 'Correcta por fila, identificador, fuente, referencias y salida en todas las configuraciones.', '',
        '## Verificación de PLABA', '', '148 pares, 110 fuentes, 38 con dos referencias; cada identificador corresponde a un único texto fuente.', '',
        '## Verificación del bootstrap', '', 'Una multiplicidad compartida por todas las filas y configuraciones de cada fuente. Comprobadas las 10 000 réplicas contra cálculo alternativo de numeradores y denominadores. Pruebas sintéticas con expansión explícita a filas en test_analysis.py.', '',
        '## Verificación del estimando', '', 'Las diferencias coinciden con la media directa por par. Cada réplica divide por el número de pares incluidos, que puede variar en PLABA; no promedia medias de fuente con igual peso.', '',
        '## Verificación de los contrastes', '', 'Exactamente 24: 12 primarios y 12 secundarios; ambas configuraciones de prompt, modelos y tres datasets.', '',
        '## Verificación de BH', '', 'Dos familias separadas de 12, comprobadas contra implementación independiente por ordenación y mínimos acumulados.', '',
        '## Verificación de reproducibilidad', '', 'Semilla 20261104, igual al análisis principal unificado actual. Las 10 000 réplicas se repiten con igualdad exacta; versiones y hashes registrados.', '',
        '## Verificación de conservación', '', 'Hashes de todos los archivos previos de ablación y de los inputs comprobados antes de escribir resultados. Las únicas escrituras se dirigen a la carpeta independiente de entrega.', '',
        '## Uso de las tablas S6', '',
        'S6_primary.tex y S6_secondary.tex son propuestas independientes para reemplazar únicamente las tablas estadísticas correspondientes. Requieren longtable, booktabs y pdflscape. S6_tables_preview.tex permite compilar ambas aparte. No insertar además la antigua tabla de sensibilidad como si fuera el nuevo análisis principal. La prosa antigua sobre Wilcoxon, bootstrap por filas y dependencia no modelada necesitará actualización posterior; aquí no se ha modificado ningún documento.']
    (output/'REPORT.md').write_text('\n'.join(lines)+'\n', encoding='utf-8')
    output_hashes = {p.name: sha(p) for p in output.iterdir() if p.is_file()}
    (output/'complete.json').write_text(json.dumps(dict(status='complete', output_sha256=output_hashes), indent=2)+'\n', encoding='utf-8')
    print(out[['family', 'model', 'dataset', 'prompt', 'delta_SARI', 'p', 'q_bh', 'significant_bh']].to_string(index=False))
    print(f'Significance changes: {len(changes)}. Output: {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=HERE/'results')
    args = parser.parse_args()
    require(args.output.resolve().is_relative_to(HERE), 'Output must stay inside isolated delivery directory')
    execute(args.output.resolve())
