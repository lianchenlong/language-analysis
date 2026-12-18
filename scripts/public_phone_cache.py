"""Offline, resumable phone feature extraction. No test-set fitting or history writes."""

import argparse
import difflib
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ptecoach.alignment import force_align
from ptecoach.analysis import phone_targets, tokens
from ptecoach.audio import decode
from ptecoach.inference import detect_speech, phoneme_evidence, transcribe
from ptecoach.lexicon import ARPABET
from ptecoach.models import MODELS
from ptecoach.paths import AnalysisConfig, configuration, locations
from ptecoach.phrasing import syntax_evidence

REVISION = "phone-cache-1"
FUNCTIONS = {"ADP", "AUX", "CCONJ", "DET", "PART", "PRON", "SCONJ"}
# Only unambiguous single-token correspondences. No edit distance, no
# many-to-one assignment of human grades, no using scores to choose a path.
VARIANTS = {
    "AA": {"ɑ", "ɒ"},
    "AH": {"ʌ", "ə", "ɐ"},
    "ER": {"ɚ", "ɝ", "ɜ"},
    "AO": {"ɔ", "ɑ"},
    "OW": {"oʊ", "əʊ"},
    "R": {"ɹ", "r"},
    "G": {"ɡ", "g"},
    "IH": {"ɪ", "ᵻ"},
    "T": {"t", "ɾ"},
    "D": {"d", "ɾ"},
}


def corresponds(arpabet, expected):
    if len(arpabet) != len(expected) or not expected:
        return False
    for symbol, phone in zip(arpabet, expected):
        base = symbol.rstrip("012")
        if base not in ARPABET or phone.rstrip("ː") not in VARIANTS.get(base, {ARPABET[base]}):
            return False
    return True


def decode_edits(evidence):
    """Replay the monotonic edit path. Insertions belong to gaps, not to scored phones."""
    expected = [s["phone"] for s in evidence["phone_spans"]]
    actual = expected.copy()
    gaps = [[] for _ in range(len(expected) + 1)]
    for edit in evidence["edits"]:
        pos = edit["position"]
        if edit["operation"] == "insertion":
            gaps[pos].append(edit["observed"])
        else:
            if expected[pos] != edit["expected"]:
                raise ValueError("Mismatched phone path")
            actual[pos] = edit["observed"]
    replay = []
    for i, phone in enumerate(actual):
        replay.extend(gaps[i])
        if phone is not None:
            replay.append(phone)
    if replay + gaps[-1] != evidence["decoded"]:
        raise ValueError("Decoded phones do not match edit path")
    return actual, gaps


def scores_by_phone(word):
    phones = word["phones"]
    scores = word["phones-accuracy"]
    if len(phones) != len(scores) or not all(0 <= score <= 2 for score in scores):
        raise ValueError("Malformed phone scores")
    details = {}
    for note in word.get("mispronunciations", []):
        index = note["index"]
        if (
            not 0 <= index < len(phones)
            or phones[index].rstrip("012") != note["canonical-phone"]
            or index in details
        ):
            return None
        details[index] = note["pronounced-phone"]
    return [(symbol, scores[i], details.get(i)) for i, symbol in enumerate(phones)]


def feature_rows(words, timing, evidence, pos, probabilities, annotations=None):
    by_index = {p["word_index"]: p for p in evidence}
    for i, word in enumerate(words):
        p = by_index.get(i)
        clock = timing[i]
        gold = annotations[i] if annotations is not None else None
        tag = pos.get(i)
        common = dict(
            word=word,
            word_index=i,
            word_count=len(words),
            pos=tag,
            function_word=tag in FUNCTIONS if tag else None,
            whisper=probabilities.get(i),
            alignment=clock["method"],
            alignment_confidence=clock["confidence"],
            accent=p["reference_accent"] if p else None,
            expected_variants=p["expected"] if p else [],
            whole=bool(p and p.get("alternative") == "whole"),
        )
        manual = scores_by_phone(gold) if gold else None
        spans = p["phone_spans"] if p else []
        reason = None
        if not spans:
            reason = "no_phone_path"
        elif gold and (not manual or not corresponds(gold["phones"], [s["phone"] for s in spans])):
            reason = "inventory_mismatch" if manual else "annotation_conflict"
        if reason:
            # Preserve the denominator. Never copy a human grade to a guessed index.
            for k, symbol in enumerate(gold["phones"] if gold else [None]):
                yield dict(
                    **common,
                    abstain=reason,
                    phone_index=k,
                    arpabet=symbol,
                    human_score=gold["phones-accuracy"][k] if gold else None,
                    expected=None,
                )
            continue
        actual, gaps = decode_edits(p)
        for k, span in enumerate(spans):
            symbol, score, pronounced = manual[k] if manual else (None, None, None)
            yield dict(
                **common,
                phone_index=k,
                expected=span["phone"],
                decoded=actual[k],
                operation="deletion"
                if actual[k] is None
                else "match"
                if actual[k] == span["phone"]
                else "substitution",
                inserted_before=gaps[k],
                inserted_after=gaps[-1] if k == len(spans) - 1 else [],
                final=k == len(spans) - 1,
                start=span["start"],
                end=span["end"],
                frames=span["frames"],
                log_margin=span["log_margin"],
                mean_log_posterior=span["mean_log_posterior"],
                competitor=span["competitor"],
                confidence=span["confidence"],
                alignment_score=p["alignment_score"],
                arpabet=symbol,
                human_score=score,
                human_realization=pronounced,
                abstain=None,
            )


def waveform(path):
    if path.suffix.lower() != ".flac":
        return decode(path)[0]
    # LibriSpeech is mono 16 kHz FLAC. Do not expand the app's import contract.
    import av
    import numpy as np

    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        if stream.rate != 16000 or stream.channels != 1 or stream.codec_context.name != "flac":
            raise ValueError("Expected LibriSpeech 16 kHz mono FLAC")
        samples = np.concatenate([frame.to_ndarray().ravel() for frame in container.decode(stream)])
    if samples.dtype != np.int16 or not 0 < len(samples) <= 16000 * 60:
        raise ValueError("Invalid LibriSpeech recording")
    return samples.astype(np.float32) / 32768.0


def measure(samples, texts, resources, cpu, *, gold=None, asr=False):
    # Corpus casing is not an acronym signal (eSpeak reads upper-case IT as I.T.).
    texts = [w.lower() for w in texts]
    words = [dict(text=w, start=None, end=None, probability=None) for w in texts]
    timing, alignment = force_align(samples, words, force_cpu=cpu, resources=resources)
    if alignment["status"] == "unavailable":
        raise ValueError("Character model unavailable")
    result = dict(
        text_source="provided",
        words=words,
        reference=" ".join(texts),
        aligned_words=timing,
        alignment=alignment,
        audio={"duration": len(samples) / 16000},
        text_comparison={"matched": True},
    )
    if not alignment["aligned"]:
        result["regions"] = detect_speech(samples)
    targets = phone_targets(result)
    phones, device = (
        phoneme_evidence(samples, targets, lambda *a: None, cpu, resources=resources)
        if targets
        else ([], None)
    )
    probabilities = {}
    if asr:
        _, recognized, _, _ = transcribe(samples, lambda *a: None, cpu, resources=resources)
        keys = lambda ws: [" ".join(tokens(w["text"])) for w in ws]
        for a, b, n in difflib.SequenceMatcher(
            None, keys(words), keys(recognized), autojunk=False
        ).get_matching_blocks():
            for offset in range(n):
                probabilities[a + offset] = recognized[b + offset]["probability"]
    pos = syntax_evidence(words)["pos"]
    return list(feature_rows(texts, timing, phones, pos, probabilities, gold)), device


def ocean(root, split, limit=None, scores_path=None):
    def read(name):
        return dict(
            line.split(maxsplit=1)
            for line in (root / split / name).read_text("utf8").splitlines()
            if line.strip()
        )

    speakers = sorted(s for s, a in read("spk2age").items() if int(a) >= 18)
    random.Random(762).shuffle(speakers)
    utterances, audio = read("utt2spk"), read("wav.scp")
    scores = json.loads((root / "resource/scores.json").read_text("utf8"))
    detailed = json.loads(scores_path.read_text("utf8")) if scores_path else None
    # Round-robin over speakers, without reading labels to choose examples.
    by_speaker = {s: sorted(k for k, v in utterances.items() if v == s) for s in speakers}
    for j in range(limit or max(map(len, by_speaker.values()))):
        for n, s in enumerate(speakers):
            ids = by_speaker[s]
            if j >= len(ids):
                continue
            i = ids[j]
            fold = "frozen" if split == "test" else "dev" if n % 3 == 0 else "train"
            gold = scores[i]["words"]
            if detailed:
                extra = detailed[i]["words"]
                if len(extra) != len(gold) or any(
                    a[key] != b[key]
                    for a, b in zip(gold, extra)
                    for key in ("text", "phones", "phones-accuracy")
                ):
                    raise ValueError(f"Incompatible annotation versions: {i}")
                gold = extra
            yield fold, s, i, audio[i], gold


def libri(root, limit):
    for speaker in sorted(p for p in root.iterdir() if p.is_dir() and p.name.isdigit()):
        count = 0
        for txt in sorted(speaker.glob("*/*.trans.txt")):
            for line in txt.read_text("utf8").splitlines():
                i, *words = line.split()
                if not 5 <= len(words) <= 24 or count >= limit:
                    continue
                count += 1
                yield (
                    "control",
                    speaker.name,
                    i,
                    str((txt.parent / (i + ".flac")).relative_to(root)),
                    [{"text": w} for w in words],
                )


def cached(dest, specs):
    if not dest.exists():
        return False
    with dest.open(encoding="utf8") as f:
        rows = [json.loads(line) for line in f]
    if not rows or any(r.get("row_count") != len(rows) or not specs.items() <= r.items() for r in rows):
        raise ValueError(f"Stale or incomplete cache: {dest.name}")
    return True


def cache_clip(output, source, fold, speaker, identity, path, words, resources, cpu, asr):
    if not re.fullmatch("[0-9-]+", identity):
        raise ValueError("Invalid utterance ID")
    folder = output / source / fold
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (identity + ".jsonl")
    specs = dict(
        version=REVISION,
        source=source,
        fold=fold,
        speaker=speaker,
        utterance=identity,
        asr=asr,
        labels_sha256=hashlib.sha256(json.dumps(words, sort_keys=True).encode()).hexdigest(),
    )
    if source.startswith("kokoro-"):
        if cached(dest, specs):
            return False
        from ptecoach.neural_voice import load_engine, synthesize

        if "kokoro" not in resources:
            resources["kokoro"] = load_engine()
        path, _ = synthesize(
            " ".join(w["text"].lower() for w in words) + ".", speaker, engine=resources["kokoro"]
        )
    specs["audio_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    if cached(dest, specs):
        return False
    samples = waveform(path)
    texts = [w["text"] for w in words]
    rows, device = measure(samples, texts, resources, cpu, gold=words if source == "ocean" else None, asr=asr)
    if not rows:
        raise ValueError(f"No phone observations: {identity}")
    temp = dest.with_suffix(".part")
    with temp.open("w", encoding="utf8") as f:
        for row in rows:
            f.write(
                json.dumps(
                    {**specs, **row, "device": device, "row_count": len(rows)},
                    ensure_ascii=False,
                    allow_nan=False,
                )
                + "\n"
            )
    temp.replace(dest)
    return True


def run(root, output, source, split, limit, cpu, asr, scores_path=None):
    root = root.resolve()
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / "models.json"
    from ptecoach.neural_voice import REVISION as voice_revision

    revisions = {k: v["revision"] for k, v in MODELS.items()}
    revisions.update(cache=REVISION, voice=voice_revision)
    if manifest.exists():
        if json.loads(manifest.read_text("utf8")) != revisions:
            raise ValueError("Use a new directory for changed models")
    else:
        manifest.write_text(json.dumps(revisions, indent=2), "utf8")
    samples = libri(root, limit or 5) if source == "libri" else ocean(root, split, limit, scores_path)
    resources = {}
    with (
        tempfile.TemporaryDirectory(prefix="pte-cache-") as home,
        configuration(AnalysisConfig(home, locations()[1])),
    ):
        for n, (fold, speaker, i, relative, words) in enumerate(samples, 1):
            path = (root / relative).resolve()
            if not path.is_relative_to(root):
                raise ValueError("Unexpected corpus path")
            if source.startswith("kokoro-"):
                speaker = source.split("-", 1)[1]
                words = [{"text": w["text"]} for w in words]
            if cache_clip(output, source, fold, speaker, i, path, words, resources, cpu, asr):
                if n == 1 or n % 20 == 0:
                    print(n, source, i, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["ocean", "libri", "kokoro-af_heart", "kokoro-bf_emma"])
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--split", choices=["train", "test"], default="train")
    parser.add_argument(
        "--limit", type=int, help="max utterances per speaker; default all adult readings or 5 LibriSpeech"
    )
    parser.add_argument("--cpu", action="store_true")
    parser.add_argument("--scores", type=Path, help="optional matching scores.json with mispronunciations")
    parser.add_argument(
        "--asr", action="store_true", help="also match Whisper probabilities to exact word occurrences"
    )
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("Invalid limit")
    run(args.root, args.output, args.source, args.split, args.limit, args.cpu, args.asr, args.scores)
