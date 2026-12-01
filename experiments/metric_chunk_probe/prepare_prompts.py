"""Create isolated prompt variants; never overwrite originals or run inference."""
import ast
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / 'new_prompts'
sys.path.insert(0, str(ROOT/'experiments/reviewer2_concern2'))
from inspect_original_selection import extract, normalized


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    if OUT.exists():
        raise FileExistsError('Output exists; refusing overwrite.')
    helper = ROOT/'experiments/reviewer2_concern2/study.py'
    tree = ast.parse(helper.read_text(encoding='utf-8'))
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ['slot', 'substitute']]
    namespace = {'re': re}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(helper), 'exec'), namespace)
    originals = {p: sha(p) for p in (ROOT/'prompts').glob('*.md')}
    plans = []
    records = []
    diffs = []
    selections = []
    for dataset, size in [('cochrane',125), ('plaba',148), ('tsar2025',100)]:
        selected_path = HERE/dataset/'selected_examples.csv'
        selected = pd.read_csv(selected_path, keep_default_na=False, dtype={'text_id': str})
        assert len(selected) == 3
        selected['dataset'] = dataset
        selected['position'] = range(1,4)
        selections.append(selected)
        for prompt in ['minimal', 'iso', 'iso_examples']:
            original = ROOT/'prompts'/f'{dataset}_{prompt}_few_metric.md'
            template = original.read_text(encoding='utf-8')
            text = namespace['substitute'](template, selected)
            parsed = extract(text)
            assert len(parsed) == 3
            for e, row in zip(parsed, selected.itertuples()):
                assert (e['original'],e['reference'],e['displayed_id']) == (normalized(row.original),normalized(row.reference),row.text_id)
            # Mask demonstration payloads to compare instructions and slot formatting exactly.
            mask = pd.DataFrame([dict(text_id=f'ID{i}',original='SOURCE',reference='REFERENCE') for i in range(3)])
            assert namespace['substitute'](text,mask) == namespace['substitute'](template,mask)
            output = OUT/original.name
            OUT.mkdir(exist_ok=True)
            output.write_text(text,encoding='utf-8')
            records.append(dict(dataset=dataset,prompt_type=prompt,
                original_path=str(original.relative_to(ROOT)),original_sha256=sha(original),
                new_path=str(output.relative_to(ROOT)),new_sha256=sha(output),
                selection_path=str(selected_path.relative_to(ROOT)),selection_sha256=sha(selected_path),
                example_ids=selected.text_id.tolist(),instructions_and_slot_format_verified=True))
            diffs.extend(difflib.unified_diff(template.splitlines(True),text.splitlines(True),
                fromfile=str(original.relative_to(ROOT)),tofile=str(output.relative_to(ROOT))))
            for model in ['llama','mixtral']:
                plans.append(dict(dataset=dataset,model=model,prompt_type=prompt,test_items=size,
                    prompt_path=str(output.relative_to(ROOT)),status='prepared_not_executed'))
    assert len(records) == 9 and len(plans) == 18 and sum(x['test_items'] for x in plans) == 2238
    assert all(sha(p)==digest for p,digest in originals.items())
    pd.concat(selections,ignore_index=True).to_csv(OUT/'selected_examples_all.csv',index=False)
    pd.DataFrame(plans).to_csv(OUT/'planned_runs.csv',index=False)
    (OUT/'changes.diff').write_text(''.join(diffs),encoding='utf-8')
    manifest=dict(variant='Notebook selector with all-MiniLM-L6-v2 and retrieval chunking',
        prompt_files=9,planned_model_runs=18,planned_outputs=2238,inference_executed=False,
        all_original_prompts_unchanged=True,context_preflight_performed=False,
        note='New demonstration lengths require context preflight before generation.',
        files=records)
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in manifest.items() if k!='files'},indent=2))


if __name__ == '__main__':
    main()
