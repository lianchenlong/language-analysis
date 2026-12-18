"""Export word-context clips for adjudication, without attributing causes automatically."""

import argparse
import base64
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import random
import sys
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.public_phone_experiment import key, edit
from ptecoach.audio import decode, SAMPLE_RATE


def summarize_feedback(manifest, labels):
    if not manifest or len(manifest) != len(labels):
        raise ValueError("Wrong review batch")
    counts = {"classifier": Counter(), "raw_decode": Counter()}
    for expected, answer in zip(manifest, labels):
        if not expected.items() <= answer.items():
            raise ValueError("Case identity or source changed")
        cause = answer["cause"]
        if cause not in ("", "boundary", "variant", "recognizer", "label", "other", "unknown"):
            raise ValueError("Unknown cause")
        counts[expected["source_kind"]][cause or "unreviewed"] += 1
    return counts


def candidates(rows, limit=100):
    if any(r["source"] != "ocean" or r["fold"] != "dev" for r in rows):
        raise ValueError("Only development observations can be exported")
    # First include classifier alerts that disagree with the human proxy. If
    # scarce, fill with explicit raw-decoder disagreements, never relabel them.
    scored = [r for r in rows if r["human_score"] >= 1 and r["probability"] >= 0.5]
    raw = [r for r in rows if r["human_score"] == 2 and r["probability"] < 0.5 and r["operation"] != "match"]
    rng = random.Random(762)
    rng.shuffle(scored)
    rng.shuffle(raw)
    seen = set()
    for r in scored + raw:
        occurrence = key(r)[:2]
        if occurrence not in seen and len(seen) < limit:
            seen.add(occurrence)
            yield r


def export(rows, corpus, out):
    mapping = dict(
        line.split(maxsplit=1) for line in (corpus / "train/wav.scp").read_text("utf8").splitlines()
    )
    out.mkdir(parents=True, exist_ok=False)
    queue = []
    for n, r in enumerate(candidates(rows), 1):
        path = (corpus / mapping[r["utterance"]]).resolve()
        if (
            not path.is_relative_to(corpus.resolve())
            or hashlib.sha256(path.read_bytes()).hexdigest() != r["audio_sha256"]
        ):
            raise ValueError("Changed source audio")
        samples, meta = decode(path)
        start = max(0, r["start"] - 0.65)
        end = min(meta["duration"], r["end"] + 0.65)
        clip = samples[round(start * SAMPLE_RATE) : round(end * SAMPLE_RATE)]
        if not len(clip):
            raise ValueError("Empty clip")
        with io.BytesIO() as data:
            with wave.open(data, "wb") as audio:
                audio.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                audio.writeframes((clip.clip(-1, 32767 / 32768) * 32768).astype("<i2").tobytes())
            wav = data.getvalue()
        name = f"case-{n:03}.wav"
        (out / name).write_bytes(wav)
        queue.append(
            dict(
                case=name,
                source_id=r["utterance"],
                word=r["word"],
                phone_index=r["phone_index"],
                word_index=r["word_index"],
                edit=edit(r),
                human_score=r["human_score"],
                source_kind="classifier" if r["probability"] >= 0.5 else "raw_decode",
                start_in_clip=round(r["start"] - start, 4),
                end_in_clip=round(r["end"] - start, 4),
                audio=base64.b64encode(wav).decode("ascii"),
            )
        )
    if not queue:
        raise ValueError("No eligible observations")
    payload = json.dumps(queue, ensure_ascii=False).replace("<", r"\u003c")
    (out / "listen.html").write_text(PAGE.replace("__ITEMS__", payload), "utf8")
    (out / "manifest.json").write_text(
        json.dumps(
            [{k: v for k, v in row.items() if k != "audio"} for row in queue], ensure_ascii=False, indent=2
        ),
        "utf8",
    )
    print("classifier", sum(r["source_kind"] == "classifier" for r in queue), "total", len(queue))


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline';style-src 'unsafe-inline';media-src data:">
<title>练声 · 音素分歧复核</title><style>
body{font:16px/1.65 'Segoe UI','Microsoft YaHei',sans-serif;color:#163b3e;background:#f1f6f5;margin:auto;max-width:780px;padding:4vw}main{background:white;border:1px solid #d5e4e0;border-radius:20px;padding:24px}header,nav{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}h1{font-size:23px;margin:6px 0}h2{font-size:32px;margin:8px 0}button,select{font:inherit;padding:6px 12px;border:1px solid #b2cfc8;border-radius:8px;background:white;color:#174e4b}button{cursor:pointer}button:disabled{opacity:.5}#save{background:#086a62;color:white}audio,progress,textarea{width:100%;margin:8px 0;box-sizing:border-box}progress{accent-color:#086a62;height:10px}textarea{font:inherit;border:1px solid #b2cfc8;border-radius:10px;padding:9px}#summary{padding:10px;background:#e4f2ee;border-radius:8px}small,footer{font-size:13px;color:#52706e}footer{margin-top:20px}a{color:#086a62}#msg{min-height:1.6em;color:#994408}</style>
<header><h1>音素分歧复核</h1><nav><button id="load">导入进度</button><input id="file" type="file" hidden><button id="save">导出标注</button></nav></header>
<p>开发集复核，不是盲测。先听原音，再判断模型与人工分数为什么不同。缺少上下文时选「无法判断」，不要推断发音器官或病因。</p>
<main><header><select id="jump" aria-label="片段"></select><span id="status"></span></header><progress id="progress"></progress>
<h2 id="word"></h2><p id="summary"></p><audio id="audio" controls></audio><nav><button id="again">从头播放</button><button id="slow">慢速 0.7×</button><small id="time"></small></nav>
<p><label>可能原因　<select id="cause"><option value="">未标注</option><option value="boundary">对齐或切片错误</option><option value="variant">规范变体、弱读或连读</option><option value="recognizer">疑似识别器偏差</option><option value="label">疑似标签噪声</option><option value="other">其他</option><option value="unknown">无法判断</option></select></label></p>
<textarea id="note" rows="2" aria-label="备注" placeholder="可选：写下听到的声音和判断依据"></textarea>
<nav><button id="prev">上一条</button><button id="skip">下一处未标</button><button id="next">下一条</button></nav><div id="msg" role="status"></div>
<small>时间是模型估计的音素区间。「原始解码分歧」不是分类器告警，不能用这批定向抽样估计整体精确率。请导出后再关闭。</small></main>
<footer>音频：Junbo Zhang 等，<a href="https://www.openslr.org/101/">speechocean762</a> (2021)，<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>。节选、转为 16 kHz 单声道。数据及备注仅在本机处理。</footer>
<script type="application/json" id="items">__ITEMS__</script><script>
const el=id=>document.getElementById(id),items=JSON.parse(el('items').textContent),audio=el('audio');let pos=0,dirty=false;
let labels=items.map(({audio,...meta})=>({...meta,cause:'',note:''}));
function statusText(){const count=labels.filter(l=>l.cause).length;el('status').textContent=`已标 ${count} / ${items.length}`;el('progress').max=items.length;el('progress').value=count;el('skip').disabled=count===items.length}
function show(i){pos=i;const r=labels[i];el('jump').selectedIndex=i;el('prev').disabled=!i;el('next').disabled=i===labels.length-1;el('word').textContent=r.word+'  /  '+r.edit;el('summary').textContent=(r.source_kind==='classifier'?'分类器候选与人工分数不符':'原始解码分歧')+` · 第 ${r.phone_index+1} 个音素 · 人工分 ${r.human_score} / 2`;audio.src='data:audio/wav;base64,'+items[i].audio;el('time').textContent=`估计区间 ${r.start_in_clip.toFixed(2)} – ${r.end_in_clip.toFixed(2)} 秒`;el('note').value=r.note;el('cause').value=r.cause;el('msg').textContent='';statusText()}
items.forEach((v,i)=>el('jump').add(new Option(String(i+1).padStart(3,'0')+' / '+items.length)));el('jump').onchange=()=>show(el('jump').selectedIndex);el('next').onclick=()=>show(pos+1);el('prev').onclick=()=>show(pos-1);
el('skip').onclick=()=>{for(let k=1;k<=items.length;k++){let j=(pos+k)%items.length;if(!labels[j].cause){show(j);break}}};
for(const k of ['cause','note'])el(k).oninput=()=>{labels[pos][k]=el(k).value;dirty=true;statusText();el('msg').textContent='有未导出的改动'};
function play(speed){audio.currentTime=0;audio.playbackRate=speed;audio.play()};el('again').onclick=()=>play(1);el('slow').onclick=()=>play(.7);
el('save').onclick=()=>{const a=document.createElement('a');a.download='phone-reviews.json';a.href=URL.createObjectURL(new Blob([JSON.stringify(labels)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);dirty=false;el('msg').textContent='请确认下载已保存。'};
el('load').onclick=()=>{if(!dirty||confirm('覆盖未导出的改动？'))el('file').click()};el('file').onchange=async e=>{try{const rows=JSON.parse(await e.target.files[0].text());if(!Array.isArray(rows)||rows.length!==items.length)throw Error();const choices=[...el('cause').options].map(o=>o.value);labels=labels.map((r,i)=>{const a=rows[i];if(!['case','source_id','word_index','phone_index','edit'].every(k=>a[k]===r[k])||!choices.includes(a.cause)||typeof a.note!=='string')throw Error();return {...r,cause:a.cause,note:a.note}});dirty=false;show(0)}catch{el('msg').textContent='文件不匹配，未导入。'}e.target.value=''};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};show(0);
</script></html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scores", type=Path, help="dev predictions or manifest.json with --feedback")
    ap.add_argument("corpus", type=Path, nargs="?")
    ap.add_argument("output", type=Path, nargs="?")
    ap.add_argument("--feedback", type=Path, help="summarize the review page export instead of cutting clips")
    args = ap.parse_args()
    if args.feedback:
        counts = summarize_feedback(
            json.loads(args.scores.read_text("utf8")), json.loads(args.feedback.read_text("utf8"))
        )
        print(json.dumps(counts, indent=2))
    elif args.corpus and args.output:
        export(
            [json.loads(line) for line in args.scores.read_text("utf8").splitlines()],
            args.corpus,
            args.output,
        )
    else:
        ap.error("Specify corpus and output, or provide --feedback")
