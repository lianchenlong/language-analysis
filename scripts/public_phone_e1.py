"""E1: compare clock abstention with uncertain-clock detection, using only development caches."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.public_phone_experiment import (
    controls,
    development_rows,
    eligible,
    exact_support,
    features,
    grouped_scores,
    key,
    load,
    weak_clock,
)

SEED = 762
DRAWS = 2000
CLOCK = {"ctc", "whole", "alignment", "alignment_score"}
WHISPER = {"asr", "asr_missing"}
REMOVALS = {
    "main": set(),
    "no_ctc": {"ctc"},
    "no_asr": {"asr"},
    "no_asr_missing": {"asr_missing"},
    "no_frames": {"frames"},
    "no_variant": {"variant_gain"},
    "no_baseline": {"baseline", "control_support"},
    "no_ctc_whisper": {"ctc"} | WHISPER,
    "no_clock_whisper": CLOCK | WHISPER,
}


def vector(row, control, soft, drop):
    data = features(row, control)
    if soft:
        # A missing character posterior is not a measured zero; whole/method
        # identify its source. No change to the actual word clock or timestamps.
        if data["ctc"] is None:
            if not row["whole"]:
                raise ValueError("Unexpected missing character posterior")
            data["ctc"] = 0.0
        data.update(
            whole=int(row["whole"]), alignment=row["alignment"], alignment_score=row["alignment_score"]
        )
    return {name: v for name, v in data.items() if name not in drop}


def clock_association(rows, target):
    # Table order: weak positive, weak negative, strong positive, strong negative.
    def odds(tables):
        a, b, c, d = np.array(list(tables), dtype=float).T
        n = a + b + c + d
        numerator, denominator = (a * d / n).sum(), (b * c / n).sum()
        return dict(
            odds_ratio=float(numerator / denominator) if denominator else None,
            informative=int(np.sum((a + b > 0) & (c + d > 0) & (a + c > 0) & (b + d > 0))),
            strata=len(n),
        )

    groups = {k: defaultdict(lambda: np.zeros(4, dtype=int)) for k in ("speaker", "utterance")}
    for row in rows:
        index = (0 if weak_clock(row) else 2) + int(row["human_score"] >= target)
        for field, tables in groups.items():
            tables[row[field]][index] += 1
    table = np.sum(list(groups["speaker"].values()), axis=0)
    return dict(
        table=table.tolist(),
        pooled=odds([table]),
        within={k: odds(g.values()) for k, g in groups.items()},
        speakers={s: v.tolist() for s, v in groups["speaker"].items()},
        utterances={s: v.tolist() for s, v in groups["utterance"].items()},
    )


def at_precision(y, prob, scored, goal):
    """Exploratory PR envelope. Thresholds include complete ties, never abstentions."""
    idx = np.flatnonzero(scored)
    idx = idx[np.argsort(-prob[idx], kind="stable")]
    ends = np.flatnonzero(np.r_[prob[idx][:-1] != prob[idx][1:], True]) if len(idx) else []
    tp = np.cumsum(y[idx])[ends]
    counts = np.asarray(ends, dtype=int) + 1
    ok = np.flatnonzero(tp >= goal * counts)
    if not len(ok):
        return None
    return float(prob[idx[ends[ok[-1]]]])


def operating_point(y, prob, scored, cutoff):
    chosen = scored & (prob >= cutoff) if cutoff is not None else np.zeros(len(y), dtype=bool)
    tp = int(y[chosen].sum())
    n = int(chosen.sum())
    pos = int(y.sum())
    return dict(
        cutoff=cutoff,
        alerts=n,
        tp=tp,
        fp=n - tp,
        fn=pos - tp,
        precision=tp / n if n else None,
        recall=tp / pos if pos else None,
    )


def evaluate(y, prob, scored, weak, locked):
    from sklearn.metrics import average_precision_score, roc_auc_score

    score = np.where(scored, prob, 0.0)
    if not np.all(np.isfinite(score)) or np.any(score[scored] <= 0):
        raise ValueError("Expected finite positive model probabilities")
    npos = int(y.sum())
    covered = int(y[scored].sum())
    out = dict(
        n=len(y),
        positive=npos,
        scored=int(scored.sum()),
        scored_positive=covered,
        ap=float(average_precision_score(y, score)) if npos else None,
        ap_abstentions_no_credit=float(average_precision_score(y[scored], score[scored]) * covered / npos)
        if covered
        else (0.0 if npos else None),
        at_fixed_half=operating_point(y, score, scored, 0.5),
        by_clock={},
    )
    for name, mask in [("weak", weak), ("strong", ~weak)]:
        valid = mask & scored
        both_classes = len(np.unique(y[mask])) == 2
        # Perfect ordering among scored phones, still strictly above every abstention.
        oracle = np.where(scored[mask], 1 + y[mask], 0)
        out["by_clock"][name] = dict(
            n=int(mask.sum()),
            positive=int(y[mask].sum()),
            scored=int(valid.sum()),
            scored_positive=int(y[valid].sum()),
            auc=float(roc_auc_score(y[valid], score[valid])) if len(np.unique(y[valid])) == 2 else None,
            auc_including_zero_abstentions=float(roc_auc_score(y[mask], score[mask]))
            if both_classes
            else None,
            auc_ceiling_with_zero_abstentions=float(roc_auc_score(y[mask], oracle)) if both_classes else None,
            fixed=operating_point(y[mask], score[mask], scored[mask], 0.5),
        )
    for k, goal in [("50", 0.5), ("70", 0.7)]:
        out["envelope_" + k] = operating_point(y, score, scored, at_precision(y, score, scored, goal))
        out["train_locked_" + k] = operating_point(y, score, scored, locked[k])
    return out


def resampled(y, prob, scored, group_ids, draws):
    """Integer frequency weights are equivalent to duplicating whole speakers."""
    scores = np.where(scored, prob, 0.0)
    order = np.argsort(-scores, kind="stable")
    ends = np.flatnonzero(np.r_[np.diff(scores[order]) != 0, True])
    can_alert = scores[order[ends]] > 0
    labels = y[order]
    groups = group_ids[order]
    batches = []
    for start in range(0, len(draws), 32):
        weights = draws[start : start + 32, groups]
        count = np.cumsum(weights, axis=1)[:, ends]
        tp = np.cumsum(weights * labels, axis=1)[:, ends]
        total = tp[:, -1]
        precision = np.divide(tp, count, out=np.zeros_like(tp, dtype=float), where=count > 0)
        contribution = np.diff(tp, axis=1, prepend=0) * precision
        values = [contribution.sum(axis=1), (contribution * can_alert).sum(axis=1)]
        for goal in (0.5, 0.7):
            values.append(np.where((precision >= goal) & can_alert, tp, 0).max(axis=1))
        with np.errstate(invalid="ignore"):
            batches.append(np.column_stack(values) / total[:, None])
    return np.vstack(batches)


def paired(y, a, b, group_ids, draws):
    # First row is the observed difference, not part of the bootstrap distribution.
    weights = np.vstack([np.ones_like(draws[0]), draws])
    samples = [resampled(y, p, mask, group_ids, weights) for p, mask in (a, b)]
    result = {}
    for name, values in zip(
        ("ap", "ap_abstentions_no_credit", "recall_p50", "recall_p70"), (samples[1] - samples[0]).T
    ):
        observed, values = values[0], values[1:]
        valid = values[np.isfinite(values)]
        result[name] = dict(
            observed=float(observed) if np.isfinite(observed) else None,
            defined=len(valid),
            mean=float(valid.mean()) if len(valid) else None,
            interval95=np.quantile(valid, [0.025, 0.975]).tolist()
            if len(valid) >= 0.95 * len(values)
            else None,
        )
    return result


def within_word(rows, y, prob, valid, ids, draws):
    """Additional diagnostic: rank low vs non-low phones within the same word occurrence."""
    words = defaultdict(list)
    for i in np.flatnonzero(valid):
        words[key(rows[i])[:2]].append(i)
    wins = np.zeros(draws.shape[1])
    totals = np.zeros_like(wins)
    mixed = 0
    for indices in words.values():
        pos = prob[indices][y[indices]]
        neg = prob[indices][~y[indices]]
        if len(pos) and len(neg):
            mixed += 1
            delta = pos[:, None] - neg
            speaker = ids[indices[0]]
            totals[speaker] += delta.size
            wins[speaker] += (delta > 0).sum() + 0.5 * (delta == 0).sum()
    den = draws @ totals
    estimates = (draws @ wins)[den > 0] / den[den > 0]
    return dict(
        mixed_words=mixed,
        pairs=int(totals.sum()),
        speakers=int((totals > 0).sum()),
        concordance=float(wins.sum() / totals.sum()) if mixed else None,
        interval95=np.quantile(estimates, [0.025, 0.975]).tolist()
        if (totals > 0).sum() > 1 and len(estimates) >= 0.95 * len(draws)
        else None,
    )


def compare(parts, control, out):
    train, dev = parts["train"], parts["dev"]
    if any(r["fold"] != name or r["source"] != "ocean" for name, rows in parts.items() for r in rows):
        raise ValueError("Unexpected split")
    speakers, ids = np.unique([r["speaker"] for r in dev], return_inverse=True)
    rng = np.random.default_rng(SEED)
    draws = rng.multinomial(len(speakers), np.full(len(speakers), 1 / len(speakers)), size=DRAWS)
    weak = np.array([weak_clock(r) for r in dev])
    mapped = np.array([not r["abstain"] for r in dev])
    report = dict(
        development_only=True,
        seed=SEED,
        draws=DRAWS,
        labels={},
        training_folds=None,
        definitions={
            "labels": "human_score < label key; known transcript; no test evaluation",
            "table": "weak positive, weak negative, strong positive, strong negative",
            "envelope": "descriptive max recall on dev among precision-qualified nonzero thresholds",
            "train_locked": "cutoff chosen on calibrated training OOF, no dev threshold adjustment",
            "ap": "abstentions tied at zero; no_credit removes their final precision contribution",
            "auc": "scored only; inclusive AUC ranks abstentions last (all tied = 0.5); ceiling assumes perfect scored ordering",
            "coefficients": "standardized features, before sigmoid calibration; fixed C=0.05",
            "delta": "B minus A. Paired bootstrap over dev speakers; fixed trained models",
            "within_word": "exploratory within-word concordance, not human boundary or edit accuracy",
        },
        speaker_count=len(speakers),
        eligibility={},
    )
    for fold, rows in parts.items():
        old = [r for r in rows if eligible(r) == "weak_clock"]
        report["eligibility"][fold] = dict(
            weak_mapped=len(old),
            positive=sum(r["human_score"] < 1 for r in old),
            margin_present=sum(r["log_margin"] is not None for r in old),
            remaining=Counter(eligible(r, allow_weak=True) or "admitted" for r in old),
            remaining_positive=Counter(
                eligible(r, allow_weak=True) or "admitted" for r in old if r["human_score"] < 1
            ),
        )
    predictions = [
        dict(
            utterance=r["utterance"],
            speaker=r["speaker"],
            word_index=r["word_index"],
            phone_index=r["phone_index"],
            human_score=r["human_score"],
            weak=weak_clock(r),
            hard_exclusion=eligible(r, allow_weak=True),
        )
        for r in dev
    ]
    for target in (1, 2):
        y = np.array([r["human_score"] < target for r in dev])
        label = dict(
            association={name: clock_association(rows, target) for name, rows in parts.items()},
            experiments={},
        )
        report["labels"][str(target)] = label
        for name, drop in REMOVALS.items():
            result = {}
            arrays = []
            for arm in ("A", "B"):
                soft = arm == "B"
                tr = [r for r in train if not eligible(r, allow_weak=soft)]
                mask = np.array([not eligible(r, allow_weak=soft) for r in dev])
                valid = [r for r, ok in zip(dev, mask) if ok]
                fitted = grouped_scores(
                    tr,
                    valid,
                    lambda r: vector(r, control, soft, drop),
                    target=target,
                    speaker_folds=report["training_folds"],
                )
                report["training_folds"] = fitted["folds"]
                train_y = np.array([r["human_score"] < target for r in tr])
                locked = {
                    k: at_precision(train_y, fitted["oof"], np.ones(len(tr), dtype=bool), goal)
                    for k, goal in [("50", 0.5), ("70", 0.7)]
                }
                prob = np.zeros(len(dev))
                prob[mask] = fitted["calibrated"]
                arrays.append((prob, mask))
                result[arm] = dict(
                    train=len(tr),
                    train_positive=int(train_y.sum()),
                    full=evaluate(y, prob, mask, weak, locked),
                    mapped=evaluate(y[mapped], prob[mapped], mask[mapped], weak[mapped], locked),
                )
                if name == "main":
                    result[arm]["coefficients"] = fitted["coefficients"]
                    result[arm]["exact_edit_at_fixed_half"] = exact_support(valid, prob[mask])
                    for r, p, ok in zip(predictions, prob, mask):
                        r[f"{arm}_lt{target}"] = float(p) if ok else None
                if name in ("main", "no_clock_whisper"):
                    result[arm]["within_word"] = {
                        k: within_word(dev, y, prob, mask & s, ids, draws)
                        for k, s in [("weak", weak), ("strong", ~weak)]
                    }
            if name in ("main", "no_ctc_whisper", "no_clock_whisper"):
                result["full_delta"] = paired(y, *arrays, ids, draws)
                if name == "main":
                    result["mapped_delta"] = paired(
                        y[mapped], *((p[mapped], s[mapped]) for p, s in arrays), ids[mapped], draws
                    )
            label["experiments"][name] = result
            print(
                target,
                name,
                [(r["full"]["ap"], r["full"]["envelope_50"]["recall"]) for r in (result["A"], result["B"])],
                flush=True,
            )
    out.mkdir(parents=True, exist_ok=False)
    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), "utf8"
    )
    (out / "dev-scores.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in predictions), "utf8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output directory")
    parts = development_rows(args.cache, 1340)
    compare(parts, controls(load(args.cache, "libri", "control")), args.output)


if __name__ == "__main__":
    main()
