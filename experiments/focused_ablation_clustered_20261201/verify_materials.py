"""Read-only validation of released ablation materials; no statistical execution."""
import ast
import csv
import hashlib
import json
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    out = HERE/'results'
    method = json.loads((out/'methodology.json').read_text(encoding='utf-8'))
    for name, digest in {**method['input_sha256'], **method['code_sha256']}.items():
        path = ROOT/name
        require(path.is_file() and sha(path) == digest, 'Input/code hash mismatch: '+name)
    cert = json.loads((out/'complete.json').read_text(encoding='utf-8'))
    for name, digest in cert['output_sha256'].items():
        require(sha(out/name) == digest, 'Result hash mismatch: '+name)
    contrasts = rows(out/'all_24_contrasts.csv')
    comparison = rows(out/'comparison_previous_vs_clustered.csv')
    require(len(contrasts) == len(comparison) == 24, 'Expected 24 contrasts')
    require(Counter(r['family'] for r in contrasts) == {'primary': 12, 'secondary': 12}, 'BH families')
    require(len({(r['family'], r['model'], r['dataset'], r['prompt']) for r in contrasts}) == 24, 'Duplicate contrast')
    rejections = {family: sum(r['significant_bh'] == 'True' for r in contrasts if r['family'] == family)
                  for family in ('primary', 'secondary')}
    require(rejections == {'primary': 0, 'secondary': 6}, 'Recorded rejection inventory')
    require(all(r['significance_changed'] == 'False' for r in comparison), 'Significance comparison')
    for d, n, groups, doubles in [('cochrane', 125, 125, 0), ('plaba', 148, 110, 38), ('tsar2025', 100, 100, 0)]:
        test = rows(ROOT/f'data/{d}/{d}_test.csv')
        counts = Counter(r['text_id'] for r in test)
        require((len(test), len(counts), sum(c == 2 for c in counts.values())) == (n, groups, doubles), 'Source structure: '+d)
    require(len(rows(out/'cell_estimates.csv')) == 30, 'Expected 30 configuration means')
    require(len(rows(out/'clusters.csv')) == 335, 'Expected 335 source groups')
    with (out/'bootstrap_contrasts.npy').open('rb') as handle:
        require(handle.read(6) == b'\x93NUMPY', 'Invalid bootstrap array')
        major, minor = handle.read(2)
        require((major, minor) == (1, 0), 'Unexpected saved NumPy format')
        length = int.from_bytes(handle.read(2), 'little')
        header = ast.literal_eval(handle.read(length).decode('latin1'))
        require(header['shape'] == (10000, 24), 'Expected saved 10000 x 24 bootstrap array')
    for path in HERE.glob('*.py'):
        ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    print(json.dumps(dict(status='PASS', inputs_checked=len(method['input_sha256']),
         original_code_files_checked=len(method['code_sha256']), results_checked=len(cert['output_sha256']),
         configurations=30, contrasts=24, source_groups=335, plaba_pairs=148,
         plaba_sources=110, plaba_double_reference_sources=38, recorded_bootstrap_shape=[10000, 24],
         recorded_rejections=rejections, significance_changes=0,
         validation_scope='existing bytes, certificates and recorded inventories only; no tests or bootstrap executed'), indent=2))


if __name__ == '__main__':
    main()
