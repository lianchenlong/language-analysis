"""Development-only experiment. Reads cached observations, never a frozen fold or application history."""

import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ptecoach.coaching import WEAK_FORMS
from ptecoach.lexicon import lexicon_path, phone_symbols
from ptecoach.phone_evidence import phone_edits
from scripts.public_phone_cache import REVISION, corresponds
from scripts.public_speech_audit import wilson_lower, ratio


def load(root, source, fold):
    if fold not in ("train", "dev", "control"):
        raise ValueError("Frozen partitions are not used in development")
    paths = sorted((root / source / fold).glob("*.jsonl"))
    if not paths:
        raise ValueError(f"No {source} {fold} cache")
    for path in paths:
        rows = [json.loads(line) for line in path.read_text("utf8").splitlines()]
        if not rows or any(
            r["source"] != source
            or r["fold"] != fold
            or r["version"] != REVISION
            or r["utterance"] != path.stem
            or r["row_count"] != len(rows)
            or r["speaker"] != rows[0]["speaker"]
            or r["audio_sha256"] != rows[0]["audio_sha256"]
            for r in rows
        ):
            raise ValueError("Inconsistent cache: " + path.name)
        if len({(r["word_index"], r["phone_index"]) for r in rows}) != len(rows):
            raise ValueError("Duplicate phone positions")
        yield from rows


def key(r):
    return r["utterance"], r["word_index"], r["phone_index"]


def weak_clock(r):
    return r["whole"] or r["alignment"] != "ctc_forced" or (r["alignment_confidence"] or 0) < 0.5


def eligible(r, *, allow_weak=False):
    if r["abstain"]:
        return r["abstain"]
    if not allow_weak and weak_clock(r):
        return "weak_clock"
    if r["pos"] == "PROPN" or not re.fullmatch("[a-z]+(?:'[a-z]+)?", r["word"]):
        return "unreliable_text"
    if r["log_margin"] is None or r["mean_log_posterior"] is None or r["frames"] < 1:
        return "no_acoustics"
    if any(c.isdigit() for c in r["decoded"] or ""):
        return "tone_token"
    return None


def edit(r):
    return r["expected"] + "→" + (r["decoded"] or "∅")


def controls(rows):
    den, counts = Counter(), Counter()
    for r in rows:
        if not eligible(r):
            den[r["expected"]] += 1
            if r["operation"] != "match":
                counts[edit(r)] += 1
    return den, counts


def baseline_tables(rows):
    den, counts = controls(rows)
    lexical = defaultdict(Counter)
    for r in rows:
        if not eligible(r) and r["operation"] != "match":
            lexical[edit(r)][r["word"]] += 1
    return dict(
        opportunities=den,
        edits={
            name: dict(count=n, rate=ratio(n, den[name.split("→")[0]])) for name, n in counts.most_common()
        },
        word_counts={name: words.most_common(5) for name, words in lexical.items() if counts[name] >= 5},
    )


def index_synthetic(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)[:2]].append(row)
    return groups


def matched_margin(r, refs):
    group = refs.get(key(r)[:2], [])
    if not group or group[0]["word"] != r["word"] or r["phone_index"] >= len(group):
        return None
    phones = r["expected_variants"][0 if r["accent"] == "en-us" else 1].split()
    if phones != [s["expected"] for s in group]:
        return None
    other = group[r["phone_index"]]
    if eligible(other) or other["expected"] != r["expected"]:
        return None
    return round(r["log_margin"] - other["log_margin"], 4)


def alternate_distances(rows, cmu):
    """Variant sensitivity only, never alter the phones receiving human labels."""
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)[:2]].append(r)
    for group in groups.values():
        if any(r["abstain"] for r in group):
            continue
        head = group[0]
        observed = []
        for r in group:
            observed.extend(r["inserted_before"])
            if r["decoded"]:
                observed.append(r["decoded"])
            observed.extend(r["inserted_after"])
        if not observed or any(c.isdigit() for p in observed for c in p):
            continue
        options = [p.split() for p in head["expected_variants"] if p]
        original = min(phone_edits(p, observed)[0] for p in options)
        for option in cmu.get(head["word"], []):
            options.append(list(phone_symbols(option)))
        weak = WEAK_FORMS.get(head["word"])
        if weak and head["pos"] in weak[0]:
            for v in weak[1].split(" / "):
                options.append(re.findall(r"tʃ|dʒ|[aɪeɔəʊuɑɜɚɐʌɛæ]ː|.", v))
        # Only examine an intervocalic flap or a cluster-final stop before
        # another consonant. No blanket removal of every final /t/ and /d/.
        from ptecoach.coaching import is_nucleus

        for opt in options.copy():
            for i, phone in enumerate(opt):
                if phone not in ("t", "d") or i == 0 or i + 1 == len(opt):
                    continue
                if is_nucleus(opt[i - 1]) and is_nucleus(opt[i + 1]):
                    options.append(opt[:i] + ["ɾ"] + opt[i + 1 :])
                elif not is_nucleus(opt[i - 1]) and not is_nucleus(opt[i + 1]):
                    options.append(opt[:i] + opt[i + 1 :])
        best = min(phone_edits(p, observed)[0] for p in options if p)
        for r in group:
            r["variant_gain"] = round(original - best, 4)


def features(r, control, delta=None, paired=False):
    den, counts = control
    phone = r["expected"]
    values = {
        "phone": phone,
        "decoded": r["decoded"] or "∅",
        "accent": r["accent"],
        "op": r["operation"],
        "competitor": r["competitor"] or "?",
        "position": r["word_index"] / max(r["word_count"] - 1, 1),
        "function": int(bool(r["function_word"])),
        "final": int(r["final"]),
        "frames": math.log(r["frames"]),
        "posterior": r["mean_log_posterior"],
        "margin": r["log_margin"],
        "confidence": r["confidence"],
        "ctc": r["alignment_confidence"],
        "asr": r["whisper"] or 0.0,
        "asr_missing": int(r["whisper"] is None),
        "variant_gain": r.get("variant_gain", 0.0),
        "baseline": (counts[edit(r)] + 0.5) / (den[phone] + 1) if r["operation"] != "match" else 0.0,
        "control_support": math.log1p(den[phone]),
    }
    if paired:
        values.update(delta=delta if delta is not None else 0.0, missing_pair=int(delta is None))
    return values


def categories(r):
    names = ["phone:" + r["expected"]]
    if r["expected"] in ("θ", "ð"):
        names.append("dental_fricative")
    if r["expected"] in ("v", "w"):
        names.append("v_or_w")
    if r["final"] and r["operation"] == "deletion":
        from ptecoach.coaching import is_nucleus

        if not is_nucleus(r["expected"]):
            names.append("final_consonant_deletion")
    return names


def metrics(rows, probs):
    import numpy as np
    from sklearn.metrics import average_precision_score

    y = np.array([r["human_score"] < 1 for r in rows], dtype=bool)
    pred = probs >= 0.5
    tp = int(sum(pred & y))
    fp = int(sum(pred & ~y))
    positive = int(y.sum())
    return dict(
        n=len(rows),
        positive=positive,
        tp=tp,
        fp=fp,
        fn=positive - tp,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, positive),
        precision_lower95=wilson_lower(tp, tp + fp),
        brier=round(float(np.mean((probs - y) ** 2)), 6) if len(rows) else None,
        average_precision=round(float(average_precision_score(y, probs)), 6) if positive else None,
    )


def grouped_scores(train, dev, vector, *, target=1, speaker_folds=None):
    """Fit the shared development classifier; supplied folds stay fixed across subsets."""
    import numpy as np
    from sklearn.feature_extraction import DictVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from threadpoolctl import threadpool_limits

    def classifier():
        return make_pipeline(
            DictVectorizer(),
            StandardScaler(with_mean=False),
            LogisticRegression(C=0.05, max_iter=1500, solver="liblinear", random_state=762),
        )

    if set(r["speaker"] for r in train) & set(r["speaker"] for r in dev):
        raise ValueError("Speaker leakage")
    x = [vector(r) for r in train]
    y = np.array([r["human_score"] < target for r in train], dtype=int)
    groups = np.array([r["speaker"] for r in train])
    oof = np.empty(len(train))
    if speaker_folds is None:
        speaker_folds = [
            sorted(set(groups[b].tolist())) for _, b in GroupKFold(n_splits=5).split(x, y, groups)
        ]
    speakers = [speaker for fold in speaker_folds for speaker in fold]
    if (
        len(speaker_folds) != 5
        or not all(speaker_folds)
        or len(speakers) != len(set(speakers))
        or set(speakers) != set(groups)
    ):
        raise ValueError("Incomplete or overlapping training speakers")
    with threadpool_limits(limits=1):
        for fold in speaker_folds:
            held = np.isin(groups, fold)
            a, b = np.flatnonzero(~held), np.flatnonzero(held)
            model = classifier().fit([x[i] for i in a], y[a])
            oof[b] = model.decision_function([x[i] for i in b])
        calibrator = LogisticRegression(C=1.0, max_iter=500).fit(oof[:, None], y)
        model = classifier().fit(x, y)
        dev_x = [vector(r) for r in dev]
        logits = model.decision_function(dev_x)
        probs = calibrator.predict_proba(logits[:, None])[:, 1]
        raw = model.predict_proba(dev_x)[:, 1]
    return dict(
        folds=speaker_folds,
        raw=raw,
        calibrated=probs,
        oof=calibrator.predict_proba(oof[:, None])[:, 1],
        coefficients=dict(zip(model[0].get_feature_names_out(), model[-1].coef_[0].tolist())),
    )


def fit(train, dev, control, refs, paired, *, baseline=True):
    import numpy as np

    def vector(r):
        values = features(r, control, matched_margin(r, refs) if paired else None, paired)
        if not baseline:
            del values["baseline"], values["control_support"]
        return values

    scores = grouped_scores(train, dev, vector)
    folds, raw, probs = scores["folds"], scores["raw"], scores["calibrated"]
    report = dict(folds=folds, raw=metrics(dev, raw), calibrated=metrics(dev, probs), categories={})
    report["calibration_bins"] = []
    for lower, upper in zip((0, 0.01, 0.05, 0.1, 0.25, 0.5), (0.01, 0.05, 0.1, 0.25, 0.5, 1.0)):
        ids = [i for i, p in enumerate(probs) if lower <= p < upper or (upper == 1 and p == 1)]
        if ids:
            report["calibration_bins"].append(
                dict(
                    lower=lower,
                    upper=upper,
                    n=len(ids),
                    predicted=float(np.mean(probs[ids])),
                    observed=ratio(sum(dev[i]["human_score"] < 1 for i in ids), len(ids)),
                )
            )
    report["alert_speakers"] = len({r["speaker"] for r, p in zip(dev, probs) if p >= 0.5})
    report["hit_speakers"] = len(
        {r["speaker"] for r, p in zip(dev, probs) if p >= 0.5 and r["human_score"] < 1}
    )
    report["exact_edit_support"] = exact_support(dev, probs)
    for cat in sorted({k for r in dev for k in categories(r)}):
        indices = [i for i, r in enumerate(dev) if cat in categories(r)]
        subset = [dev[i] for i in indices]
        record = metrics(subset, probs[indices])
        speakers = {dev[i]["speaker"] for i in indices if probs[i] >= 0.5}
        record["exact_edit_support"] = exact_support(subset, probs[indices])
        record.update(
            alert_speakers=len(speakers),
            eligible_for_holdout=bool(len(speakers) >= 3 and (record["precision_lower95"] or 0) >= 0.9),
            enabled=False,
        )
        report["categories"][cat] = record
    return report, probs


def exact_support(rows, probs):
    """Assess explicit edits separately from the low-grade detection task."""
    counts = Counter()
    for row, p in zip(rows, probs):
        if p < 0.5:
            continue
        note = row.get("human_realization")
        if row["operation"] == "match":
            counts["no_decoded_edit"] += 1
        elif not note or note == "<unk>" or note.endswith("*"):
            counts["unverified"] += 1
        elif (note == "<DEL>" and row["decoded"] is None) or (
            row["decoded"] and corresponds([note], [row["decoded"]])
        ):
            counts["supported"] += 1
        else:
            counts["different_edit"] += 1
    return counts


def paired_comparison(rows, before, after):
    """Fixed operating point; sample the same whole speakers for both models."""
    import numpy as np

    counts = defaultdict(lambda: np.zeros((2, 3), dtype=int))
    for row, a, b in zip(rows, before, after, strict=True):
        y = row["human_score"] < 1
        for i, p in enumerate((a, b)):
            counts[row["speaker"]][i] += [p >= 0.5 and y, p >= 0.5 and not y, p < 0.5 and y]
    samples = np.stack(list(counts.values()))
    draws = 2000
    ids = np.random.default_rng(762).integers(len(samples), size=(draws, len(samples)))
    tp, fp, fn = samples[ids].sum(axis=1).T

    def interval(values):
        change = values[1] - values[0]
        valid = change[np.isfinite(change)]
        return dict(
            defined=len(valid),
            interval95=np.quantile(valid, [0.025, 0.975]).round(5).tolist()
            if len(samples) > 1 and len(valid) >= 0.95 * draws
            else None,
        )

    with np.errstate(invalid="ignore"):
        return dict(
            draws=draws,
            speakers=len(samples),
            precision=interval(tp / (tp + fp)),
            recall=interval(tp / (tp + fn)),
        )


def repeated(rows, control_rows):
    """One preselected occurrence per expected phone and recording, not one trial per error."""
    from scipy.special import betainc

    def first(records):
        seen = set()
        for r in sorted(records, key=key):
            if eligible(r):
                continue
            slot = (r["audio_sha256"], r["expected"])
            if slot not in seen:
                seen.add(slot)
                yield r

    reference = list(first(control_rows))
    den, counts = controls(reference)
    group = {r["speaker"]: [] for r in rows}
    for r in first(rows):
        group[r["speaker"]].append(r)
    speakers = {}
    for speaker, samples in group.items():
        totals, observed = controls(samples)
        ranked = []
        for name, k in observed.items():
            x, actual = name.split("→")
            n = totals[x]
            if k < 3 or den[x] < 30:
                continue
            p = (counts[name] + 0.5) / (den[x] + 1)
            # Prior mean from external speech, fixed modest concentration, not
            # the full control sample size. This estimates decoder behavior.
            prob = float(1 - betainc(10 * p + k, 10 * (1 - p) + n - k, p))
            if prob <= 0.95:
                continue
            # Gold support must span distinct recordings; do not condition
            # the search for human annotations on which occurrence was sampled.
            confirmed = set()
            for r in rows:
                if r["speaker"] != speaker or r["expected"] != x:
                    continue
                real = r["human_realization"]
                if not real or real == "<unk>" or real.endswith("*"):
                    continue
                if (actual == "∅" and real == "<DEL>") or corresponds([real], [actual]):
                    confirmed.add(r["audio_sha256"])
            ranked.append(
                dict(
                    edit=name,
                    hits=k,
                    opportunities=n,
                    baseline=p,
                    posterior=prob,
                    explicit_support_recordings=len(confirmed),
                    repeated_human_edit=len(confirmed) >= 2,
                )
            )
        speakers[speaker] = sorted(ranked, key=lambda a: (-a["posterior"], -a["hits"], a["edit"]))[:3]
    shown = [v for v in speakers.values() if v]
    hits = sum(r["repeated_human_edit"] for v in shown for r in v)
    return dict(
        speakers=len(speakers),
        speakers_with_cues=len(shown),
        hits=hits,
        precision_at_3=ratio(hits, 3 * len(speakers)),
        precision_when_shown=ratio(hits, sum(map(len, shown))),
        top3=speakers,
    )


def development_rows(root, expected):
    partitions = {f: list(load(root, "ocean", f)) for f in ("train", "dev")}
    for field in ("speaker", "utterance", "audio_sha256"):
        if {r[field] for r in partitions["train"]} & {r[field] for r in partitions["dev"]}:
            raise ValueError("Overlapping partitions: " + field)
    if len({r["utterance"] for rows in partitions.values() for r in rows}) != expected:
        raise ValueError("Incomplete training cache")
    vocabulary = {r["word"] for rows in partitions.values() for r in rows}
    with sqlite3.connect(lexicon_path().resolve().as_uri() + "?mode=ro", uri=True) as db:
        cmu = {
            word: json.loads(record[0])
            for word in vocabulary
            if (record := db.execute("SELECT variants FROM pronunciations WHERE word=?", (word,)).fetchone())
        }
    for rows in partitions.values():
        alternate_distances(rows, cmu)
    return partitions


def experiment(root, out, voice, expected):
    controls_raw = list(load(root, "libri", "control"))
    partitions = development_rows(root, expected)
    synthetic = [r for f in partitions for r in load(root, voice, f)] if voice else []
    seen = {r["utterance"] for r in synthetic}
    if voice and {(r["fold"], r["utterance"]) for r in synthetic} != {
        (r["fold"], r["utterance"]) for rows in partitions.values() for r in rows
    }:
        raise ValueError("Synthetic recordings do not cover the same utterances")
    refs = index_synthetic(synthetic)
    control = controls(controls_raw)
    report = dict(
        development_only=True,
        holdout_opened=False,
        validated=False,
        libri=baseline_tables(controls_raw),
        synthetic=baseline_tables(synthetic),
        coverage={},
        models={},
    )
    report.update(
        target="Human phone accuracy < 1 (not verification of a specific edit)",
        operating_point=0.5,
        voice=voice,
        restrictions="Development only. Known transcripts. Control edit rates are not false-positive rates. Categories overlap. No automatic diagnosis.",
        versions=json.loads((root / "models.json").read_text("utf8")),
    )
    report["control_recordings"] = len({r["utterance"] for r in controls_raw})
    report["control_speakers"] = len({r["speaker"] for r in controls_raw})
    report["synthetic_recordings"] = len(seen)
    usable = {}
    for fold, rows in partitions.items():
        usable[fold] = [r for r in rows if not eligible(r)]
        report["coverage"][fold] = dict(
            utterances=len({r["utterance"] for r in rows}),
            speakers=len({r["speaker"] for r in rows}),
            phones=len(rows),
            positive=sum(r["human_score"] < 1 for r in rows),
            usable=len(usable[fold]),
            usable_positive=sum(r["human_score"] < 1 for r in usable[fold]),
            paired=sum(matched_margin(r, refs) is not None for r in usable[fold]),
            abstentions=Counter(eligible(r) for r in rows if eligible(r)),
            positive_abstentions=Counter(eligible(r) for r in rows if eligible(r) and r["human_score"] < 1),
        )
    report["repeated"] = repeated(partitions["dev"], controls_raw)
    out.mkdir(parents=True, exist_ok=False)
    previous = None
    previous_name = ""
    report["paired_changes"] = {}
    for name in ["unadjusted", "acoustic", "paired"] if voice else ["unadjusted", "acoustic"]:
        result, probs = fit(
            usable["train"], usable["dev"], control, refs, name == "paired", baseline=name != "unadjusted"
        )
        result["all_positive_recall"] = ratio(
            result["calibrated"]["tp"], report["coverage"]["dev"]["positive"]
        )
        if previous is not None:
            report["paired_changes"][name + "_minus_" + previous_name] = paired_comparison(
                usable["dev"], previous, probs
            )
        previous, previous_name = probs, name
        report["models"][name] = result
        with (out / (name + ".jsonl")).open("w", encoding="utf8") as stream:
            for row, prob in zip(usable["dev"], probs):
                stream.write(
                    json.dumps(
                        {**row, "probability": float(prob), "margin_delta": matched_margin(row, refs)},
                        ensure_ascii=False,
                        allow_nan=False,
                    )
                    + "\n"
                )
    (out / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), "utf8"
    )
    print(report["coverage"])
    print({k: v["calibrated"] for k, v in report["models"].items()})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cache", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--voice", choices=["kokoro-af_heart", "kokoro-bf_emma"])
    ap.add_argument("--expected", type=int, default=1340)
    args = ap.parse_args()
    experiment(args.cache, args.output, args.voice, args.expected)
