"""Plot the certified final contrasts in a separate folder; preserve earlier figures."""
from pathlib import Path
import csv
import hashlib
import json
import math
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = HERE / 'results/local_sari.csv'
PROOF = HERE / 'results/complete.json'
OUT = HERE / 'integration/figure/output/pdf'
TMP = HERE / 'tmp/pdfs'
OLD = ROOT / 'experiments/reviewer2_concern11/output/pdf'
DATASETS = ['cochrane', 'plaba', 'tsar2025']
MODELS = ['llama', 'mixtral']
CONTRASTS = ['iso_minus_baseline', 'iso_examples_minus_baseline']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def q_label(value):
    return '<0.001' if value < .001 else f'{value:.3f}'


def main():
    source_hash, proof_hash = sha(SOURCE), sha(PROOF)
    proof = json.loads(PROOF.read_text(encoding='utf-8'))
    assert proof['status'] == 'complete'
    assert source_hash == proof['output_hashes'][SOURCE.relative_to(ROOT).as_posix()]
    with SOURCE.open(encoding='utf-8-sig', newline='') as stream:
        all_rows = list(csv.DictReader(stream))
    assert len(all_rows) == 78
    assert all(row['family'] == 'local_78' for row in all_rows)
    rows = [row for row in all_rows if row['contrast_id'].split('/')[0] in CONTRASTS]
    lookup = {row['contrast_id']: row for row in rows}
    expected = {f'{contrast}/{model}/{dataset}' for contrast in CONTRASTS
                for model in MODELS for dataset in DATASETS}
    assert len(rows) == len(lookup) == 12 and set(lookup) == expected
    historical = {p: sha(p) for p in OLD.iterdir() if p.is_file()}
    targets = ['sari_differences_from_baseline.png', 'sari_differences_from_baseline.pdf',
               'sari_differences_data.csv', 'verification.json', 'LEEME.txt']
    if any((OUT / name).exists() for name in targets):
        raise FileExistsError('Figure files already exist; inspect before replacing.')
    OUT.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    os.environ['MPLCONFIGDIR'] = str(TMP / 'matplotlib')

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MultipleLocator
    from PIL import Image

    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 9,
                         'axes.titlesize': 10, 'axes.labelsize': 9,
                         'xtick.labelsize': 8, 'ytick.labelsize': 8.5,
                         'pdf.fonttype': 42, 'ps.fonttype': 42,
                         'axes.linewidth': .65})
    fig, axes = plt.subplots(3, 2, figsize=(8.0, 5.8), sharex=True)
    fig.subplots_adjust(left=.14, right=.89, top=.91, bottom=.13, wspace=.86, hspace=.66)
    dataset_names = {'cochrane': 'Cochrane', 'plaba': 'PLABA', 'tsar2025': 'TSAR 2025'}
    model_names = {'llama': 'Llama 3.1 8B', 'mixtral': 'Mixtral 8x7B'}
    colors = ['#17618A', '#B74B13']
    checked, errors = [], []
    for row_index, dataset in enumerate(DATASETS):
        for column_index, model in enumerate(MODELS):
            ax = axes[row_index, column_index]
            panel = chr(97 + row_index * 2 + column_index)
            ax.set_title(f'({panel}) {model_names[model]} / {dataset_names[dataset]}',
                         loc='left', pad=16, fontweight='medium')
            ax.axvline(0, color='#515151', lw=.9, ls=(0, (3, 3)), zorder=1)
            ax.set_xlim(-2.7, 3.7)
            ax.set_ylim(-.6, 1.6)
            ax.set_yticks([1, 0], labels=['ISO', 'ISO+examples'])
            ax.xaxis.set_major_locator(MultipleLocator(1))
            ax.grid(axis='x', color='#E7E7E7', lw=.6, zorder=0)
            ax.set_axisbelow(True)
            for spine in ['top', 'right', 'left']:
                ax.spines[spine].set_visible(False)
            ax.tick_params(axis='y', length=0, pad=7)
            ax.tick_params(axis='x', length=3, labelbottom=True)
            ax.text(1.045, 1.095, 'Adjusted q', transform=ax.transAxes,
                    fontsize=8, color='#444444', ha='left')
            for index, contrast in enumerate(CONTRASTS):
                row = lookup[f'{contrast}/{model}/{dataset}']
                effect = float(row['effect'])
                low, high = float(row['bootstrap_ci_low']), float(row['bootstrap_ci_high'])
                q = float(row['q_bh'])
                assert all(math.isfinite(x) for x in [effect, low, high, q])
                assert -2.7 < low <= effect <= high < 3.7 and 0 <= q <= 1
                y = 1 - index
                plotted = ax.errorbar(effect, y, xerr=[[effect-low], [high-effect]],
                                     fmt=['o', 's'][index], color=colors[index],
                                     ecolor=colors[index], markersize=5.1, elinewidth=1.3,
                                     capsize=3, capthick=1.1, zorder=3)
                actual_effect = float(plotted.lines[0].get_xdata()[0])
                segment = plotted.lines[2][0].get_segments()[0]
                actual_low, actual_high = float(segment[0, 0]), float(segment[1, 0])
                errors.extend([abs(actual_effect-effect), abs(actual_low-low), abs(actual_high-high)])
                label = q_label(q)
                text = ax.text(1.045, y, label, transform=ax.get_yaxis_transform(),
                               va='center', ha='left', fontsize=8.5)
                assert text.get_text() == label
                checked.append(dict(contrast_id=row['contrast_id'], effect=effect,
                                    bootstrap_ci_low=low, bootstrap_ci_high=high,
                                    q_bh=q, displayed_q=label))
    assert len(checked) == 12 and max(errors) < 1e-12
    fig.supxlabel('SARI difference from baseline (points)', x=.515, y=.055, fontsize=10)
    pdf = OUT / targets[1]
    png = OUT / targets[0]
    fig.savefig(pdf, bbox_inches='tight', pad_inches=.12,
                metadata={'Title': 'SARI differences from baseline by model and dataset',
                          'Subject': 'Equal-strategy contrasts; pointwise 95% source-group bootstrap intervals; q adjusted over 78 model-dataset comparisons'})
    fig.savefig(png, dpi=600, bbox_inches='tight', pad_inches=.12)
    plt.close(fig)
    with Image.open(png) as saved:
        image_size = list(saved.size)
        saved.verify()
    with (OUT / targets[2]).open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    instructions = '''Figura actualizada para Joint Analysis of Prompting Strategies.

El PNG tiene 600 dpi; el PDF es vectorial.
Ambos conservan el diseno de seis paneles de la figura anterior.
Los 12 puntos y sus intervalos se toman de los resultados finales.
Los q corresponden a la correccion BH de los 78 contrastes locales;
no se han recalculado para los 12 contrastes mostrados.
Los intervalos son los bootstrap puntuales del 95%.

La figura anterior sigue intacta en experiments/reviewer2_concern11/output/pdf/.
Para el articulo, utilizar el PNG o el PDF de esta carpeta.
'''
    with (OUT / targets[4]).open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(instructions)
    assert sha(SOURCE) == source_hash and sha(PROOF) == proof_hash
    for path, digest in historical.items():
        assert sha(path) == digest, f'Historical file changed: {path}'
    verification = dict(status='figure_values_verified', source=SOURCE.relative_to(ROOT).as_posix(),
                        source_sha256=source_hash, completion_sha256=proof_hash,
                        plotted_contrasts=12, adjustment_family_size=78,
                        q_values_recalculated=False, new_statistical_tests=0,
                        intervals='pointwise 95% source-group percentile bootstrap',
                        max_plot_value_error=max(errors), png_dpi=600,
                        png_size=image_size, matplotlib_version=matplotlib.__version__,
                        python_version=sys.version.split()[0], checked_points=checked,
                        historical_files_unchanged=True,
                        historical_sha256={p.relative_to(ROOT).as_posix(): v for p, v in historical.items()},
                        output_sha256={name: sha(OUT/name) for name in targets if name != 'verification.json'})
    with (OUT / targets[3]).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(verification, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(f'Generated 12 verified points, intervals and q labels; PNG {image_size[0]}x{image_size[1]} at 600 dpi.')
    print('Historical figures and source results unchanged.')
    print('Output:', OUT)


if __name__ == '__main__':
    main()
