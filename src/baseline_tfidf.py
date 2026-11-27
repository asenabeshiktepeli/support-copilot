"""Baseline B: TF-IDF + logistic regression for intent only.

needs_human for B is a combination with baseline A:
    (B's predicted intent is a human intent) OR (A's rules found a risk flag)
"""

from src.data import HUMAN_INTENTS

SEED = 42

# Small, fixed grid. Every config is scored on DEV with 5-fold CV only.
GRID = [
    {"analyzer": "word", "ngram_range": (1, 2), "C": 1.0},
    {"analyzer": "word", "ngram_range": (1, 2), "C": 10.0},
    {"analyzer": "word", "ngram_range": (1, 2), "C": 100.0},
    {"analyzer": "char_wb", "ngram_range": (2, 5), "C": 1.0},
    {"analyzer": "char_wb", "ngram_range": (2, 5), "C": 10.0},
    {"analyzer": "char_wb", "ngram_range": (2, 5), "C": 100.0},
]


def config_name(cfg):
    lo, hi = cfg["ngram_range"]
    return f"{cfg['analyzer']} {lo}-{hi}gram, C={cfg['C']:g}"


def make_model(cfg):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    return make_pipeline(
        TfidfVectorizer(analyzer=cfg["analyzer"], ngram_range=tuple(cfg["ngram_range"]),
                        lowercase=True, sublinear_tf=True, min_df=1),
        LogisticRegression(C=cfg["C"], class_weight="balanced", max_iter=5000,
                           random_state=SEED),
    )


def cross_val_predict_intents(texts, labels, cfg, n_splits=5, seed=SEED):
    """Out-of-fold intent predictions with stratified K-fold (fixed seed)."""
    import warnings

    from sklearn.model_selection import StratifiedKFold

    preds = [None] * len(texts)
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    with warnings.catch_warnings():
        # Some intents have fewer than 5 DEV rows; sklearn warns about that.
        warnings.filterwarnings("ignore", message="The least populated class")
        for train_idx, val_idx in skf.split(texts, labels):
            model = make_model(cfg)
            model.fit([texts[i] for i in train_idx], [labels[i] for i in train_idx])
            for i, p in zip(val_idx, model.predict([texts[i] for i in val_idx])):
                preds[i] = p
    return preds


def combined_needs_human(b_intent, a_flags):
    return b_intent in HUMAN_INTENTS or bool(a_flags)
