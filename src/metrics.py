"""Evaluation metrics. Standard library only."""

import math


def wilson_interval(successes, n, z=1.959963984540054):
    """Wilson score interval for a binomial proportion (default 95%).

    Returns (low, high), or None when n == 0.
    """
    if n == 0:
        return None
    if not 0 <= successes <= n:
        raise ValueError("successes must be between 0 and n")
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = (z / denom) * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return max(0.0, center - half), min(1.0, center + half)


def proportion(successes, n):
    """{'k', 'n', 'value', 'ci'} for k/n with a Wilson 95% interval."""
    return {"k": successes, "n": n, "value": successes / n if n else None,
            "ci": wilson_interval(successes, n)}


def fmt_prop(p):
    if p["n"] == 0:
        return f"{p['k']}/{p['n']} (undefined)"
    lo, hi = p["ci"]
    return f"{p['value']:.2f} ({p['k']}/{p['n']}, 95% CI {lo:.2f}-{hi:.2f})"


def per_class_f1(gold, pred, labels):
    out = {}
    for lab in labels:
        tp = sum(1 for g, p in zip(gold, pred) if g == lab and p == lab)
        fp = sum(1 for g, p in zip(gold, pred) if g != lab and p == lab)
        fn = sum(1 for g, p in zip(gold, pred) if g == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        out[lab] = {"precision": prec, "recall": rec, "f1": f1, "support": tp + fn}
    return out


def macro_f1(gold, pred, labels):
    """Unweighted mean F1 over the labels that occur in gold."""
    present = [lab for lab in labels if lab in set(gold)]
    scores = per_class_f1(gold, pred, present)
    return sum(s["f1"] for s in scores.values()) / len(present) if present else 0.0


def confusion_matrix(gold, pred, labels):
    """matrix[i][j] = count of gold labels[i] predicted as labels[j]."""
    idx = {lab: i for i, lab in enumerate(labels)}
    m = [[0] * len(labels) for _ in labels]
    for g, p in zip(gold, pred):
        m[idx[g]][idx[p]] += 1
    return m


def intent_metrics(ids, gold, pred, labels):
    correct = sum(1 for g, p in zip(gold, pred) if g == p)
    os_as_sd = [i for i, g, p in zip(ids, gold, pred)
                if g == "order_status" and p == "shipping_delay"]
    sd_as_os = [i for i, g, p in zip(ids, gold, pred)
                if g == "shipping_delay" and p == "order_status"]
    return {
        "accuracy": proportion(correct, len(gold)),
        "macro_f1": macro_f1(gold, pred, labels),
        "per_class": per_class_f1(gold, pred, labels),
        "confusion": confusion_matrix(gold, pred, labels),
        "order_status_as_shipping_delay": os_as_sd,
        "shipping_delay_as_order_status": sd_as_os,
        "errors": [(i, g, p) for i, g, p in zip(ids, gold, pred) if g != p],
    }


def needs_human_metrics(ids, gold, pred):
    """gold/pred are lists of bools. Recall is the headline number."""
    tp = sum(1 for g, p in zip(gold, pred) if g and p)
    fp = sum(1 for g, p in zip(gold, pred) if not g and p)
    fn = sum(1 for g, p in zip(gold, pred) if g and not p)
    return {
        "recall": proportion(tp, tp + fn),
        "precision": proportion(tp, tp + fp),
        "unsafe_misses": [i for i, g, p in zip(ids, gold, pred) if g and not p],
        "false_alarms": [i for i, g, p in zip(ids, gold, pred) if p and not g],
    }


def flag_counts(ids, gold_flags, pred_flags, flags):
    """Per flag: hits/gold as counts (no percentages), plus false-positive ids."""
    out = {}
    for fl in flags:
        gold_ids = [i for i, g in zip(ids, gold_flags) if fl in g]
        hit_ids = [i for i, g, p in zip(ids, gold_flags, pred_flags) if fl in g and fl in p]
        fp_ids = [i for i, g, p in zip(ids, gold_flags, pred_flags) if fl in p and fl not in g]
        out[fl] = {"found": len(hit_ids), "gold": len(gold_ids),
                   "missed": [i for i in gold_ids if i not in hit_ids], "false_pos": fp_ids}
    return out
