"""Fast read-only local lookup. No network and no invented definitions."""
import functools
import json
import re
import sqlite3
from pathlib import Path
from .paths import lexicon_path

ARPABET = dict(zip(
    "AA AE AH AO AW AY B CH D DH EH ER EY F G HH IH IY JH K L M N NG OW OY P R S SH T TH UH UW V W Y Z ZH".split(),
    "ɑ æ ʌ ɔ aʊ aɪ b tʃ d ð ɛ ɝ eɪ f ɡ h ɪ i dʒ k l m n ŋ oʊ ɔɪ p ɹ s ʃ t θ ʊ u v w j z ʒ".split()))


def normalize(text):
    return text.lower().replace("’", "'").strip(" \t\r\n.,!?;:\"()[]{}")


def asset_dir():
    return Path(__file__).resolve().parent / "assets"


def phone_symbols(phones):
    """Keep token boundaries for offline comparisons, including weak vowels."""
    for phone in phones:
        if phone == "AH0":
            yield "ə"
        elif phone == "ER0":
            yield "ɚ"
        else:
            yield ARPABET.get(phone.rstrip("012"), phone.rstrip("012"))


def to_ipa(phones):
    vowels = [i for i, p in enumerate(phones) if p[-1:] in ("0", "1", "2")]
    # Maximal onset on common English clusters; retain explicit lexical stress
    # numbers separately because syllabification can have multiple analyses.
    clusters = {"PL", "PR", "BL", "BR", "TR", "DR", "KL", "KR", "GL", "GR",
                "FL", "FR", "THR", "SL", "SM", "SN", "SP", "ST", "SK", "SW",
                "TW", "KW", "SPL", "SPR", "STR", "SKR", "SKW", "SHR"}
    marks = {}
    previous = -1
    for vowel in vowels:
        consonants = phones[previous + 1:vowel]
        if previous < 0:
            onset = 0
        else:
            onset = vowel
            for count in range(min(3, len(consonants)), 0, -1):
                group = consonants[-count:]
                if "".join(group) in clusters or (count == 1 and group[0] != "NG"):
                    onset = vowel - count
                    break
        if phones[vowel].endswith(("1", "2")):
            marks[onset] = "ˈ" if phones[vowel].endswith("1") else "ˌ"
        previous = vowel
    return "".join(marks.get(i, "") + symbol for i, symbol in enumerate(phone_symbols(phones)))


def lookup(text):
    path = lexicon_path()
    return _lookup(text, str(path), path.stat().st_mtime_ns if path.is_file() else None)


@functools.lru_cache(maxsize=4096)
def _lookup(text, filename, stamp):
    word = normalize(text)
    response = {"query": word, "word": word, "found": False, "translation": "", "definition": "",
                "phonetic": "", "ipa_us": [], "syllable_counts": [], "stress_patterns": [],
                "forms": "", "source": "ECDICT / CMUdict · 离线", "suggestions": []}
    path = Path(filename)
    if not path.exists():
        response["source"] = "本地词典尚未安装"
        return response
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        row = db.execute("SELECT word,phonetic,definition,translation,pos,exchange FROM entries WHERE word=?", (word,)).fetchone()
        lemmas = [r[0] for r in db.execute("SELECT DISTINCT lemma FROM variants WHERE form=? LIMIT 4", (word,))]
        if word.endswith("'s"):
            lemmas.append(word[:-2])
        response["lemmas"] = lemmas
        if not row:
            for lemma in lemmas:
                row = db.execute("SELECT word,phonetic,definition,translation,pos,exchange FROM entries WHERE word=?", (lemma,)).fetchone()
                if row:
                    break
        if row:
            response.update(word=row[0], phonetic=row[1], definition=row[2], translation=row[3],
                            pos=row[4], forms=row[5], found=True)
        # Syllables must come from this spoken word, never silently from its lemma.
        pronunciation = db.execute("SELECT variants FROM pronunciations WHERE word=?", (word,)).fetchone()
        if pronunciation:
            options = json.loads(pronunciation[0])
            response["ipa_us"] = list(dict.fromkeys(to_ipa(option) for option in options))[:4]
            response["syllable_counts"] = sorted({sum(bool(re.search(r"[012]$", p)) for p in option) for option in options})
            response["stress_patterns"] = list(dict.fromkeys(
                "-".join(p[-1] for p in option if p[-1:] in ("0", "1", "2")) for option in options))
        if not row and word:
            # Bound parameterized prefix range; '%' is not treated as a wildcard.
            response["suggestions"] = [r[0] for r in db.execute(
                "SELECT word FROM entries WHERE word>=? AND word<? ORDER BY word LIMIT 6",
                (word, word + "\uffff"))]
    return response
