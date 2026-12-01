"""Recompute the complete joint analysis in isolation; historical files are read-only."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS', '2')
os.environ.setdefault('OMP_NUM_THREADS', '2')
os.environ.setdefault('MKL_NUM_THREADS', '2')

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = ROOT / 'experiments/joint_analysis_final'
PAIRS = ROOT / 'experiments/joint_analysis_all_pairs'
PROBE = HERE.parent
OUT = HERE / 'results'
COMPARISON = HERE / 'comparison'
sys.path.insert(0, str(BASE))
import run_analysis as core
spec = importlib.util.spec_from_file_location('complete_pairwise_design', PAIRS / 'run_analysis.py')
pairs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pairs)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def exclusive_json(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False)


def verify_files(hashes):
    for name, digest in hashes.items():
        assert sha(ROOT / name) == digest, f'File changed: {name}'


def verified_base():
    core.validate_design()
    pairs.validate()
    inputs = {}
    for folder in (BASE, PAIRS):
        cert_path = folder / 'results/complete.json'
        cert = json.loads(cert_path.read_text(encoding='utf-8'))
        for field in ('input_hashes', 'output_hashes', 'code_hashes', 'code_plan_hashes'):
            entries = cert.get(field, {})
            verify_files(entries)
            inputs.update(entries)
        inputs[relative(cert_path)] = sha(cert_path)
    protected = {relative(p): sha(p) for folder in (BASE, PAIRS)
                 for p in folder.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    cells = core.configurations()
    saved = pd.read_csv(BASE / 'results/cell_estimates.csv')
    assert cells.cell_id.tolist() == saved.cell_id.tolist()
    arrays = np.load(BASE / 'results/sufficient_statistics.npz')
    sums, counts = arrays['sums'].copy(), arrays['counts'].copy()
    clusters = pd.read_csv(BASE / 'results/clusters.csv', dtype={'cluster_id': str})
    assert sums.shape == counts.shape == (335, 162)
    assert counts.sum() == 20142 and clusters.cluster_id.is_unique
    records, weights = pairs.design(cells)
    np.testing.assert_array_equal(weights, np.load(PAIRS / 'design/contrast_weights.npy'))
    pd.testing.assert_frame_equal(records, pd.read_csv(PAIRS / 'design/contrasts.csv'))
    means, cov = core.fit_clustered(sums, counts)
    np.testing.assert_allclose(cov, arrays['covariance'], atol=1e-13)
    np.testing.assert_allclose(means, saved.SARI, atol=1e-12)
    degrees = [int(clusters.dataset.isin(cells.loc[w != 0, 'dataset'].unique()).sum()) - 1 for w in weights]
    replay = core.test_contrasts(means, cov, weights, degrees)
    old = pd.read_csv(PAIRS / 'results/all_scalar_contrasts.csv')
    assert old.contrast_id.tolist() == records.contrast_id.tolist()
    for name, values in replay.items():
        np.testing.assert_allclose(values, old[name], atol=1e-12)
    np.testing.assert_allclose(core.adjust_by_family(replay['p'], records.family), old.q_bh, atol=1e-12)
    return cells, clusters, sums, counts, records, weights, degrees, old, inputs, protected


def replace_metric_cells(cells, clusters, sums, counts, inputs):
    changes = []
    lookup = dict(zip(clusters.cluster_id, clusters.index))
    columns = []
    for model in core.LEVELS['model']:
        folder = PROBE / 'evaluation_six_metrics' / model
        assert not (folder / 'evaluation.lock').exists(), 'Evaluation is still running'
        summary = pd.read_csv(folder / 'summary.csv', float_precision='round_trip')
        assert len(summary) == 9 and summary['items'].sum() == 1119
        inputs[relative(folder / 'summary.csv')] = sha(folder / 'summary.csv')
        for rec in summary.to_dict('records'):
            d, prompt = rec['dataset'], rec['prompt_type']
            key = f'{d}_{prompt}_few_metric'
            meta_path = folder / (key + '.json')
            item_path = folder / (key + '_items.csv')
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            assert sha(item_path) == meta['items_sha256']
            verify_files(meta['fingerprint']['inputs'])
            inputs.update(meta['fingerprint']['inputs'])
            for name, digest in meta['fingerprint']['code'].items():
                if name != 'standard_sari_module':
                    assert sha(ROOT / name) == digest, name
                    inputs[name] = digest
            inputs[relative(meta_path)] = sha(meta_path)
            inputs[relative(item_path)] = sha(item_path)
            table = pd.read_csv(item_path, keep_default_na=False, dtype={'text_id': str})
            test = pd.read_csv(ROOT / f'data/{d}/{d}_test.csv', keep_default_na=False, dtype={'text_id': str})
            assert len(table) == len(test) == rec['items']
            assert table.row_index.tolist() == list(range(len(test)))
            assert table.text_id.tolist() == test.text_id.tolist()
            old_path = next(ROOT / name for name in meta['fingerprint']['inputs'] if name.startswith('outputs'))
            historical = pd.read_csv(old_path, keep_default_na=False, dtype={'text_id': str})
            assert historical[['text_id', 'original', 'reference']].equals(test[['text_id', 'original', 'reference']])
            expected_refs = [[str(r)] for r in test.reference]
            if d == 'tsar2025':
                gold_path = ROOT / 'data/tsar2025/tsar2025_test_200.csv'
                gold = pd.read_csv(gold_path, keep_default_na=False, dtype={'text_id': str})
                gold['base_id'] = gold.text_id.str.extract(r'^(\d+)')
                expected_refs = []
                for row in test.itertuples():
                    refs = gold[gold.base_id == row.text_id]
                    assert len(refs) == 2 and set(refs.original) == {row.original}
                    expected_refs.append(refs.reference.tolist())
                inputs[relative(gold_path)] = sha(gold_path)
            assert [sorted(json.loads(r)) for r in table.references_json] == [sorted(r) for r in expected_refs]
            column = int(cells.index[cells.cell_id.eq(f'{d}/{model}/{prompt}/few_metric/fixed')].item())
            groups = np.array([lookup[d + '/' + tid] for tid in table.text_id])
            values = pd.to_numeric(table.SARI).to_numpy(float)
            assert np.isfinite(values).all() and ((0 <= values) & (values <= 100)).all()
            np.testing.assert_allclose(values * 100, np.round(values * 100), atol=1e-8)
            old_group_sums = np.bincount(groups, weights=pd.to_numeric(historical.SARI), minlength=len(clusters))
            group_counts = np.bincount(groups, minlength=len(clusters))
            np.testing.assert_allclose(old_group_sums, sums[:, column], atol=1e-10)
            np.testing.assert_array_equal(group_counts, counts[:, column])
            np.testing.assert_allclose(values.mean(), rec['new_SARI'], atol=1e-12)
            np.testing.assert_allclose(pd.to_numeric(historical.SARI).mean(), rec['old_SARI'], atol=1e-12)
            sums[:, column] = np.bincount(groups, weights=values, minlength=len(clusters))
            columns.append(column)
            changes.append(dict(model=model, dataset=d, prompt=prompt, cell_id=cells.iloc[column].cell_id,
                                rows=len(table), old_SARI=rec['old_SARI'], new_SARI=rec['new_SARI'],
                                delta_SARI=rec['delta_SARI'], old_capped=rec['old_capped'], new_capped=rec['new_capped']))
    assert len(set(columns)) == 18 and sum(r['rows'] for r in changes) == 2238
    return np.array(columns), pd.DataFrame(changes)


def compare(old, new, keys, quantities):
    merged = old.merge(new, on=keys, suffixes=('_old', '_new'), validate='one_to_one')
    assert len(merged) == len(old) == len(new)
    merged['significance_changed'] = merged.reject_bh_005_old != merged.reject_bh_005_new
    for quantity in quantities:
        merged['change_' + quantity] = merged[quantity + '_new'] - merged[quantity + '_old']
    return merged


def execute(run):
    if (OUT / 'complete.json').exists():
        cert = json.loads((OUT / 'complete.json').read_text(encoding='utf-8'))
        for field in ('input_hashes', 'output_hashes', 'protected_historical_hashes'):
            verify_files(cert[field])
        print('Completed isolated analysis verified; no files overwritten.', flush=True)
        return
    assert not OUT.exists() and not COMPARISON.exists(), 'Partial outputs exist; inspect instead of overwriting'
    print('Validating the original analysis and completed evaluations...', flush=True)
    cells, clusters, sums, counts, records, weights, degrees, old, inputs, protected = verified_base()
    original_sums = sums.copy()
    columns, changes = replace_metric_cells(cells, clusters, sums, counts, inputs)
    untouched = np.setdiff1d(np.arange(162), columns)
    np.testing.assert_array_equal(sums[:, untouched], original_sums[:, untouched])
    assert counts.sum() == 20142
    print('Validated: 18 replacement cells / 2238 responses; 144 cells preserved; original fit replayed.', flush=True)
    if not run:
        print('Validation only; --execute computes the isolated reanalysis.', flush=True)
        return
    started = time.perf_counter()
    means, covariance = core.fit_clustered(sums, counts)
    scalar = records.copy()
    for name, values in core.test_contrasts(means, covariance, weights, degrees).items():
        scalar[name] = values
    scalar['df'] = degrees
    scalar['q_bh'] = core.adjust_by_family(scalar.p, scalar.family)
    scalar['reject_bh_005'] = scalar.q_bh < .05
    print('Refitted CR1 model. Computing 10000 source-group bootstrap draws...', flush=True)
    draws, intervals = core.cluster_bootstrap(sums, counts, clusters.dataset.to_numpy(), weights,
                                              repetitions=10000, seed=20261104)
    scalar['bootstrap_ci_low'], scalar['bootstrap_ci_high'] = intervals
    unaffected = ~(weights[:, columns] != 0).any(axis=1)
    assert unaffected.sum() == 42
    for name in ('effect', 'standard_error', 'p', 'bootstrap_ci_low', 'bootstrap_ci_high'):
        np.testing.assert_allclose(scalar.loc[unaffected, name], old.loc[unaffected, name], atol=1e-12)
    omnibus = pd.DataFrame([dict(term=name, order=len(name.split('*')),
                                **core.omnibus_test(means, covariance, r, len(clusters) - 1))
                             for name, r in core.omnibus_restrictions(cells)])
    omnibus['q_bh'] = core.adjust_by_family(omnibus.p, ['omnibus_15'] * len(omnibus))
    omnibus['reject_bh_005'] = omnibus.q_bh < .05
    scalar_comparison = compare(old, scalar, ['family', 'contrast_id', 'model', 'dataset'], ['effect', 'q_bh'])
    omnibus_comparison = compare(pd.read_csv(PAIRS / 'results/omnibus_sari.csv'), omnibus,
                                ['term', 'order', 'df_num', 'df_denom'], ['F', 'q_bh'])
    inputs.update({relative(p): sha(p) for p in (Path(__file__), HERE / 'ANALYSIS_PLAN.md')})
    verify_files(inputs)
    verify_files(protected)
    OUT.mkdir()
    COMPARISON.mkdir()
    estimates = cells.assign(n=counts.sum(axis=0).astype(int), SARI=means)
    estimates.to_csv(OUT / 'cell_estimates.csv', index=False, mode='x')
    estimates.groupby(list(core.LEVELS), sort=False).SARI.mean().reset_index().to_csv(OUT / 'structural_means.csv', index=False, mode='x')
    scalar.to_csv(OUT / 'all_scalar_contrasts.csv', index=False, mode='x')
    for family, filename in [('global_14', 'global_sari.csv'), ('local_78', 'local_sari.csv')]:
        scalar[scalar.family.eq(family)].to_csv(OUT / filename, index=False, mode='x')
        scalar_comparison[scalar_comparison.family.eq(family)].to_csv(COMPARISON / filename.replace('.csv', '_old_vs_new.csv'), index=False, mode='x')
    omnibus.to_csv(OUT / 'omnibus_sari.csv', index=False, mode='x')
    omnibus_comparison.to_csv(COMPARISON / 'omnibus_old_vs_new.csv', index=False, mode='x')
    scalar_comparison[scalar_comparison.significance_changed].to_csv(COMPARISON / 'changed_scalar_decisions.csv', index=False, mode='x')
    omnibus_comparison[omnibus_comparison.significance_changed].to_csv(COMPARISON / 'changed_omnibus_decisions.csv', index=False, mode='x')
    changes.to_csv(COMPARISON / 'replaced_metric_cells.csv', index=False, mode='x')
    clusters.to_csv(OUT / 'clusters.csv', index=False, mode='x')
    records.to_csv(OUT / 'contrasts.csv', index=False, mode='x')
    np.save(OUT / 'contrast_weights.npy', weights)
    np.save(OUT / 'bootstrap_contrasts.npy', draws)
    np.savez_compressed(OUT / 'sufficient_statistics.npz', sums=sums, counts=counts, covariance=covariance)
    old_table = pd.read_csv(ROOT / 'experiments/updated_result_tables/delivery/table_values_full_precision.csv')
    new_table = old_table.copy()
    for model in core.LEVELS['model']:
        summary = pd.read_csv(PROBE / 'evaluation_six_metrics' / model / 'summary.csv')
        for row in summary.to_dict('records'):
            for metric in ['SARI', 'BLEU', 'BERTScore-F1', 'MeaningBERT', 'FKGL', 'FRE']:
                mask = (new_table.model.eq(model) & new_table.dataset.eq(row['dataset']) &
                        new_table.prompt.eq(row['prompt_type']) & new_table.strategy.eq('few_metric') & new_table.metric.eq(metric))
                assert mask.sum() == 1
                np.testing.assert_allclose(new_table.loc[mask, 'mean'], row['old_' + metric], atol=1e-10)
                new_table.loc[mask, 'mean'] = row['new_' + metric]
    new_table.to_csv(OUT / 'six_metric_table_values.csv', index=False, mode='x')
    verify_files(protected)
    proof = dict(status='complete', configurations=162, structural_cells=90, responses=20142,
                 evaluation_rows=373, source_groups=335, replaced_metric_configurations=18,
                 replaced_responses=2238, unchanged_configurations=144, original_fit_replayed=True,
                 unaffected_scalar_results_verified=42, bootstrap_replicates=10000, bootstrap_seed=20261104,
                 families=dict(global_scalar=14, local_scalar=78, omnibus=15),
                 primary_metric='SARI', other_metrics='descriptive only',
                 new_inference_calls=0, new_metric_evaluations=0, manuscript_modified=False,
                 publicly_uploaded=False, preregistered=False, conditional_on_evaluated_demonstrations=True,
                 elapsed_seconds=time.perf_counter() - started,
                 versions={name: importlib.metadata.version(name) for name in ['numpy', 'pandas', 'scipy']},
                 input_hashes=inputs, protected_historical_hashes=protected,
                 output_hashes={relative(p): sha(p) for folder in (OUT, COMPARISON) for p in folder.iterdir() if p.is_file()})
    exclusive_json(OUT / 'complete.json', proof)
    print(scalar[scalar.family.eq('global_14')][['contrast_id', 'effect', 'q_bh']].to_string(index=False), flush=True)
    print('Changed scalar decisions:', int(scalar_comparison.significance_changed.sum()), flush=True)
    print('Changed omnibus decisions:', int(omnibus_comparison.significance_changed.sum()), flush=True)
    print('Historical files verified unchanged. Saved:', HERE, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    execute(parser.parse_args().execute)
