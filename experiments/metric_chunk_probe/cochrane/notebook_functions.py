def load_dataset(dataset_name, col_id, col_complex, col_ref):
    path = f"data/{dataset_name}/{dataset_name}_train.csv"
    df = pd.read_csv(path)
    print(f"{dataset_name} train size:", df.shape)
    df = df[[col_id, col_complex, col_ref]]
    return df

def compute_flesch_scores(df, lang="en"):
    df = df.copy()

    if lang == "en":
        readability_func = textstat.flesch_reading_ease
    elif lang == "es":
        readability_func = textstat.fernandez_huerta
    elif lang == "fr":
        readability_func = textstat.flesch_reading_ease
    else:
        raise ValueError("lang must be 'en', 'es', or 'fr'")

    df["flesch_complex"] = df[COL_COMPLEX].apply(readability_func)
    df["flesch_ref"] = df[COL_REF].apply(readability_func)
    df["flesch_diff"] = df["flesch_ref"] - df["flesch_complex"]

    print("Mean readability (original):", df["flesch_complex"].mean())
    print("Mean readability (simplified):", df["flesch_ref"].mean())

    # print(df[["flesch_complex", "flesch_ref", "flesch_diff"]].describe())

    return df

def compute_semantic_similarity(df, model=None):
    df = df.copy()

    complex_emb = model.encode(df[COL_COMPLEX].tolist(), convert_to_tensor=True, normalize_embeddings=True)
    simple_emb = model.encode(df[COL_REF].tolist(), convert_to_tensor=True, normalize_embeddings=True)

    sem_sims = util.cos_sim(complex_emb, simple_emb).diagonal().cpu().numpy()
    df["sem_sim"] = sem_sims

    return df

def compute_tfidf_similarity(df):
    df = df.copy()
    tfidf_sims = []

    for c_text, s_text in zip(df[COL_COMPLEX].tolist(), df[COL_REF].tolist()):
        vectorizer = TfidfVectorizer()
        X = vectorizer.fit_transform([c_text, s_text])
        sim = cosine_similarity(X[0:1], X[1:2])[0][0]
        tfidf_sims.append(sim)

    df["tfidf_sim"] = tfidf_sims

    return df

def minmax_normalize(series):
    s_min = series.min()
    s_max = series.max()

    if s_max == s_min:
        return pd.Series([0.0] * len(series), index=series.index)

    return (series - s_min) / (s_max - s_min)

def compute_all_features(df, model=None):
    df = df.copy()

    df = compute_flesch_scores(df, LANG)
    df = compute_semantic_similarity(df, model=model)
    df = compute_tfidf_similarity(df)

    df["flesch_diff_norm"] = minmax_normalize(df["flesch_diff"])
    df["sem_sim_norm"] = minmax_normalize(df["sem_sim"])
    df["tfidf_sim_norm"] = minmax_normalize(df["tfidf_sim"])

    return df

def filter_candidates(
    df,
    flesch_quantile=0.75,
    sem_min=0.70,
    sem_max=0.98,
    tfidf_min=0.10,
    tfidf_max=0.90
):
    df = df.copy()

    flesch_threshold = df["flesch_diff"].quantile(flesch_quantile)

    filtered = df[
        (df["flesch_diff"] >= flesch_threshold) &
        (df["sem_sim"] >= sem_min) &
        (df["sem_sim"] <= sem_max) &
        (df["tfidf_sim"] >= tfidf_min) &
        (df["tfidf_sim"] <= tfidf_max)
    ].copy()

    return filtered

def compute_selection_score(df, w_read=0.5, w_sem=0.35, w_lex=0.15, ideal_tfidf=0.5):
    df = df.copy()

    # preferimos tfidf intermedio, no demasiado alto ni demasiado bajo
    df["tfidf_mid_score"] = 1 - (df["tfidf_sim"] - ideal_tfidf).abs()
    df["tfidf_mid_score_norm"] = minmax_normalize(df["tfidf_mid_score"])

    df["selection_score"] = (
        w_read * df["flesch_diff_norm"] +
        w_sem * df["sem_sim_norm"] +
        w_lex * df["tfidf_mid_score_norm"]
    )

    return df

def select_diverse_examples(df, model, n_examples=3, text_col=COL_COMPLEX, max_sim_between_examples=0.85):
    df = df.copy()
    df = df.sort_values("selection_score", ascending=False).reset_index(drop=True)

    selected_rows = []
    selected_indices = []

    candidate_texts = df[text_col].tolist()
    candidate_emb = model.encode(candidate_texts, convert_to_tensor=True, normalize_embeddings=True)

    for i in range(len(df)):
        if len(selected_rows) == 0:
            selected_rows.append(df.iloc[i])
            selected_indices.append(i)
        else:
            sims = util.cos_sim(candidate_emb[i], candidate_emb[selected_indices]).cpu().numpy()[0]
            if sims.max() < max_sim_between_examples:
                selected_rows.append(df.iloc[i])
                selected_indices.append(i)

        if len(selected_rows) == n_examples:
            break

    if len(selected_rows) < n_examples:
        already_selected = set(selected_indices)
        for i in range(len(df)):
            if i not in already_selected:
                selected_rows.append(df.iloc[i])
            if len(selected_rows) == n_examples:
                break

    selected_df = pd.DataFrame(selected_rows)
    return selected_df

def select_few_shot_examples(
    df,
    model,
    n_examples=3,
    flesch_quantile=0.75,
    sem_min=0.70,
    sem_max=0.98,
    tfidf_min=0.10,
    tfidf_max=0.90,
    w_read=0.5,
    w_sem=0.35,
    w_lex=0.15,
    ideal_tfidf=0.5,
    max_sim_between_examples=0.85
):
    # 1) features
    df_feat = compute_all_features(
        df,
        model=model
    )

    # 2) filtros
    df_filt = filter_candidates(
        df_feat,
        flesch_quantile=flesch_quantile,
        sem_min=sem_min,
        sem_max=sem_max,
        tfidf_min=tfidf_min,
        tfidf_max=tfidf_max
    )

    # fallback si el filtro deja muy pocos ejemplos
    if len(df_filt) < n_examples:
        df_filt = df_feat[df_feat["flesch_diff"] > 0].copy()

    # 3) score
    df_scored = compute_selection_score(
        df_filt,
        w_read=w_read,
        w_sem=w_sem,
        w_lex=w_lex,
        ideal_tfidf=ideal_tfidf
    )

    # 4) diversidad
    selected = select_diverse_examples(
        df_scored,
        model=model,
        n_examples=n_examples,
        text_col=COL_COMPLEX,
        max_sim_between_examples=max_sim_between_examples
    )

    return selected, df_scored