"""Run notebook selector functions unchanged through a retrieval chunk adapter."""
import ast
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / 'plaba'
NOTEBOOK = Path(r'C:\Users\isegu\Downloads\select-flesch-sem-lex-examples.ipynb')
os.environ['HF_HUB_OFFLINE'] = '1'
os.environ['TRANSFORMERS_OFFLINE'] = '1'
sys.path.insert(0, str(ROOT / 'experiments/reviewer2_concern5'))
sys.path.insert(0, str(ROOT / 'experiments/reviewer2_concern2'))
from retrieval_engine import encode_full_sources
from inspect_original_selection import extract, normalized
import numpy as np
import pandas as pd
import textstat
import torch
from sentence_transformers import SentenceTransformer, util
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dataset', choices=['plaba', 'cochrane', 'tsar2025'], default='plaba')
    dataset = parser.parse_args().dataset
    OUT = Path(__file__).resolve().parent / dataset
    if OUT.exists():
        raise FileExistsError('Preserve existing results; use a new output directory.')
    prompts = sorted((ROOT / 'prompts').glob(f'{dataset}*few_metric.md'))
    before = {str(p): sha(p) for p in prompts}
    assert len(prompts) == 3
    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.manual_seed(42)
    torch.use_deterministic_algorithms(True)
    revision = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
    snapshot = Path.home()/'.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots'/revision
    encoder = SentenceTransformer(str(snapshot), device='cpu', local_files_only=True)
    assert encoder.max_seq_length == 256
    class ChunkAdapter:
        def __init__(self):
            self.cache = {}
        def encode(self, texts, convert_to_tensor=True, normalize_embeddings=True):
            missing = list(dict.fromkeys(t for t in texts if t not in self.cache))
            if missing:
                vectors, _, _ = encode_full_sources(encoder, missing)
                self.cache.update(zip(missing, vectors))
            return torch.from_numpy(np.stack([self.cache[t] for t in texts]))
    notebook = json.loads(NOTEBOOK.read_text(encoding='utf-8-sig'))
    functions = []
    for cell in notebook['cells']:
        if cell['cell_type'] != 'code':
            continue
        source = ''.join(cell.get('source', []))
        if source.lstrip().startswith('!'):
            continue
        for node in ast.parse(source).body:
            if isinstance(node, ast.FunctionDef):
                functions.append(ast.get_source_segment(source, node))
    namespace = dict(pd=pd, np=np, textstat=textstat, util=util,
                     TfidfVectorizer=TfidfVectorizer, cosine_similarity=cosine_similarity,
                     COL_ID='text_id', COL_COMPLEX='original', COL_REF='reference', LANG='en')
    code = '\n\n'.join(functions)
    exec(compile(code, str(NOTEBOOK), 'exec'), namespace)
    train_path = ROOT/'data'/dataset/f'{dataset}_train.csv'
    train = pd.read_csv(train_path)
    # Preserve notebook CSV types, sort defaults, filters, normalization and fallbacks.
    train['training_row_index'] = np.arange(len(train))
    print(f'Running {dataset} with notebook rules and chunk adapter.', flush=True)
    selected, pool = namespace['select_few_shot_examples'](train, model=ChunkAdapter(), n_examples=3)
    assert len(selected) == 3
    OUT.mkdir(parents=True)
    (OUT/'notebook_functions.py').write_text(code, encoding='utf-8')
    selected.to_csv(OUT/'selected_examples.csv', index=False)
    pool.to_csv(OUT/'scored_candidates.csv', index=False)
    key = lambda source, ref: (normalized(str(source)), normalized(str(ref)))
    chosen = [key(r.original, r.reference) for r in selected.itertuples()]
    comparisons = []
    historical = []
    for prompt in prompts:
        old = extract(prompt.read_text(encoding='utf-8'))
        assert len(old) == 3
        old_keys = [key(e['original'], e['reference']) for e in old]
        for rank, e in enumerate(old, 1):
            historical.append(dict(prompt=prompt.name, rank=rank, **e))
        comparisons.append(dict(prompt=prompt.name, exact_pair_overlap=len(set(chosen)&set(old_keys)),
            source_overlap=len({x[0] for x in chosen}&{x[0] for x in old_keys}),
            same_order=chosen == old_keys, historical_ids=[e['displayed_id'] for e in old]))
    pd.DataFrame(historical).to_csv(OUT/'historical_prompt_examples.csv', index=False)
    after = {str(p): sha(p) for p in prompts}
    assert before == after
    result = dict(dataset=dataset, training_rows=len(train), scored_candidates=len(pool),
        selected_ids=[str(x) for x in selected.text_id], comparisons=comparisons,
        notebook_sha256=sha(NOTEBOOK), training_sha256=sha(train_path), prompt_sha256=before,
        encoder='sentence-transformers/all-MiniLM-L6-v2', encoder_revision=revision,
        chunking='Exact retrieval_engine.encode_full_sources; 224-token chunks; token-weighted unit vectors',
        retrieval_engine_sha256=sha(ROOT/'experiments/reviewer2_concern5/retrieval_engine.py'),
        packages={p:importlib.metadata.version(p) for p in ['numpy','pandas','textstat','sentence-transformers','scikit-learn','torch']},
        prompts_unchanged=True, note='Exploratory modified selector, not historical replication; notebook functions executed unchanged with encode adapter.')
    (OUT/'comparison.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2), flush=True)


if __name__ == '__main__':
    main()
