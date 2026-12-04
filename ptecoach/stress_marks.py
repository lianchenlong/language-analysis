"""Lexical stress with conservative phone-to-letter teaching highlights."""
from .i18n import tr, message, language
import html
import functools
import json
import re
import sqlite3
from .lexicon import lookup, asset_dir, normalize
from .paths import lexicon_path
from pathlib import Path

# Conservative letter/phone correspondences for spelling-based teaching hints.
# No arbitrary letter skipping or unknown-phone matching is permitted.
SPELLINGS = {
 "P":("p","pp"),"B":("b","bb"),"T":("t","tt","ed"),"D":("d","dd","ed"),
 "K":("k","c","ck","ch","cc","q","que"),"G":("g","gg","gu","gh"),
 "F":("f","ff","ph","gh"),"V":("v","ve"),"TH":("th",),"DH":("th","the"),
 "S":("s","ss","c","ce","sc","st"),"Z":("z","zz","s","se"),
 "SH":("sh","ti","ci","ssi","si"),"ZH":("si","s","ge"),
 "CH":("ch","tch","t"),"JH":("j","g","dge","ge"),"HH":("h","wh"),
 "M":("m","mm","mb"),"N":("n","nn","kn","gn"),"NG":("ng","n"),
 "L":("l","ll","le"),"R":("r","rr","wr","re"),"W":("w","wh"),"Y":("y","i"),
 "AA":("o","a","ar"),"AE":("a",),"AH":("u","o","a","e","ou"),
 "AO":("aw","au","a","o","ough"),"AW":("ow","ou"),"AY":("i","y","igh","ie"),
 "EH":("e","ea","ai","a"),"ER":("er","ir","ur","or","ar","ear"),
 "EY":("a","ai","ay","ei","ey","eigh"),"IH":("i","y","e","a","u","ui"),
 "IY":("ee","ea","e","ie","i","y","ey"),"OW":("o","oa","ow","oe"),
 "OY":("oy","oi"),"UH":("oo","u","ou"),"UW":("oo","u","ue","ew","ou"),
}
ONSETS={"PL","PR","BL","BR","TR","DR","KL","KR","GL","GR","FL","FR","THR",
        "SL","SM","SN","SP","ST","SK","SW","TW","KW","SPL","SPR","STR","SKR","SKW","SHR"}
SHORT={"AE","EH","IH","AH","UH"}


def _spell_alignment(word,phones):
    """Return a unique minimum-cost complete mapping, or abstain."""
    @functools.lru_cache(None)
    def solve(i,j):
        if j==len(phones):
            if i==len(word):return (0,((),))
            if word[i:]=="e":return (1,((),))  # final silent e
            return (99999,())
        phone=phones[j].rstrip("012")
        candidates=[]
        options=list(SPELLINGS.get(phone,()))
        if phones[j]=="AH0":options+=["i","y","io"]
        for letters in set(options):
            if word.startswith(letters,i):
                score,paths=solve(i+len(letters),j+1)
                cost=0 if letters in SPELLINGS.get(phone,()) else 2
                for path in paths:
                    candidates.append((score+cost,((i,i+len(letters)),)+path))
        if j+1<len(phones):
            pair=(phone,phones[j+1].rstrip("012"))
            for letters in {("Y","UW"):("u","ue","ew"),("K","S"):("x",),("G","Z"):("x",)}.get(pair,()):
                if word.startswith(letters,i):
                    score,paths=solve(i+len(letters),j+2)
                    for path in paths:
                        candidates.append((score,((i,i),(i,i+len(letters)))+path))
        if not candidates:return (99999,())
        best=min(c[0] for c in candidates)
        paths=list(dict.fromkeys(p for score,p in candidates if score==best))
        return best,tuple(paths[:2])
    score,paths=solve(0,0)
    return paths[0] if score<99999 and len(paths)==1 else None


def _stressed_spelling(word,phones):
    vowels=[i for i,p in enumerate(phones) if p[-1:] in ("0","1","2")]
    if len(vowels)<2:return None
    aligned=_spell_alignment(word,tuple(phones))
    if aligned is None:return None
    cuts=[0]
    for a,b in zip(vowels,vowels[1:]):
        onset=b
        for n in range(min(3,b-a-1),0,-1):
            group=phones[b-n:b]
            if "".join(group) in ONSETS or n==1 and group[0]!="NG":
                onset=b-n;break
        cut=aligned[onset][0]
        # Orthographic teaching boundary: doubled consonants divide; a short
        # stressed vowel may share the following consonant across syllables.
        if 0<cut<len(word)-1 and word[cut]==word[cut+1] and word[cut] not in "aeiouy":
            cut+=1
        elif (phones[a].rstrip("012") in SHORT and phones[a].endswith("1")
              and b-a==2 and aligned[a+1][1]-aligned[a+1][0]==1):
            cut=aligned[a+1][1]
        cuts.append(cut)
    cuts.append(len(word))
    if any(b<=a for a,b in zip(cuts,cuts[1:])):return None
    return [(cuts[i],cuts[i+1],int(phones[v][-1])) for i,v in enumerate(vowels)]


def spelling_stress(text):
    path = lexicon_path()
    return _spelling_stress(text, str(path), path.stat().st_mtime_ns if path.is_file() else None)


@functools.lru_cache(maxsize=4096)
def _spelling_stress(text, filename, stamp):
    word=normalize(text)
    if not re.fullmatch("[a-z]+",word):return []
    path=Path(filename)
    if not path.exists():return []
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as db:
        row=db.execute("SELECT variants FROM pronunciations WHERE word=?",(word,)).fetchone()
    if not row:return []
    variants=json.loads(row[0])
    spans=[_stressed_spelling(word,phones) for phones in variants]
    if not spans or any(s is None for s in spans) or any(s!=spans[0] for s in spans[1:]):
        return []
    return [s for s in spans[0] if s[2] in (1,2)]


def stress_reference(entry):
    patterns = []
    for text in entry.get("stress_patterns", []):
        pieces = text.split("-")
        if len(pieces) > 1 and all(p in ("0","1","2") for p in pieces) and pieces.count("1") == 1:
            if pieces not in patterns:
                patterns.append(pieces)
    if not patterns:
        return {"available":False, "badge":"", "patterns":[], "summary":tr('词典未提供多音节重音参考')}
    if len(patterns) == 1:
        p = patterns[0]
        primary = p.index("1")+1
        secondary = [str(i+1) for i,v in enumerate(p) if v == "2"]
        summary = tr('{0} 音节 · 主重音第 {1} 音节', len(p), primary) + (
            tr(' · 次重音第 ') + "、".join(secondary) + tr(' 音节') if secondary else "")
        return {"available":True, "badge":f"〔{primary}★/{len(p)}〕", "patterns":patterns, "summary":summary}
    return {"available":True, "badge":tr('〔重音变体〕'), "patterns":patterns,
            "summary":tr('存在多种音节/重音读法；需结合词性和上下文，不能自动选定')}


def word_stress(result, index):
    word = result["words"][index]["text"]
    rows = result.get("word_timing", [])
    entry = rows[index].get("dictionary") if index < len(rows) else None
    reference=stress_reference(entry or lookup(word))
    normalized=normalize(word)
    prefix=word.lower().replace("’","'").find(normalized)
    reference["spans"]=[(a+prefix,b+prefix,stress) for a,b,stress in spelling_stress(word)] if prefix>=0 else []
    reference["spelling_note"]=tr('拼写片段为词典音素到字母的保守教学映射，非人工音节边界；有歧义时不着色。')
    return reference


def stress_map(result):
    return {str(i): r for i in range(len(result.get("words", [])))
            if (r := word_stress(result, i))["available"]}


def stress_html(result, index):
    if index is None:
        return tr('深色粗体：主重音 · 浅色粗体：次重音 · 悬停看参考；有歧义不着色')
    r = word_stress(result, index)
    esc = html.escape
    word = esc(result["words"][index]["text"])
    if not r["available"]:
        return f"{word} · {esc(r['summary'])}"
    rows = []
    for pattern in r["patterns"]:
        rows.append("　".join(f"<b style='color:#087f79'>{i+1}★</b>" if s=="1"
                              else f"{i+1}◇" if s=="2" else f"{i+1}·"
                              for i,s in enumerate(pattern)))
    note=tr('词典参考，非实测评分') if r.get("spans") else tr('字母对应不确定，未在词内标色')
    return f"<b>{word}</b>　" + " / ".join(rows) + f"　<small>{note}</small>"
