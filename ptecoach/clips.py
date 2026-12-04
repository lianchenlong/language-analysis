"""Sample-accurate PCM extraction, without changing the user's source audio."""
import hashlib
import wave
from pathlib import Path

from .paths import data_dir


def listening_bounds(result, first, last, protect=True):
    """Playback context only; never change analysis timestamps or cut core audio."""
    rows = result.get("word_timing") or result.get("words", [])
    if not 0 <= first <= last < len(rows):
        raise ValueError("没有可回听的词区间")
    start,end = rows[first].get("start"),rows[last].get("end")
    if start is None or end is None or end <= start:
        raise ValueError("词区间时间不可用")
    if not protect:
        return start,end
    # Preserve weak final consonants beyond a model's last CTC spike.
    # Coarticulation has no perfectly isolated boundary: context is explicit.
    before = max(0,start-.025)
    after = min(result["audio"]["duration"],end+.09)
    if last+1<len(rows) and rows[last+1].get("end") is not None and rows[last+1].get("start") is not None:
        following=rows[last+1]
        # Never consume an entire following short word.
        cap=following["start"]+.25*max(0,following["end"]-following["start"])
        after=max(end,min(after,cap))
    return before,after


def extract_clip(path, start, end):
    path = Path(path)
    with wave.open(str(path), "rb") as source:
        rate = source.getframerate()
        first = max(0, round(start * rate))
        last = min(source.getnframes(), round(end * rate))
        if last <= first:
            raise ValueError("选区没有可播放的采样。")
        parameters = source.getparams()
        source.setpos(first)
        samples = source.readframes(last - first)
    identity = hashlib.sha256(f"{path.resolve()}|{path.stat().st_mtime_ns}|{first}|{last}".encode()).hexdigest()[:24]
    folder = data_dir() / "clips"
    folder.mkdir(exist_ok=True)
    destination = folder / f"{identity}.wav"
    if not destination.exists():
        with wave.open(str(destination), "wb") as target:
            target.setparams(parameters)
            target.writeframes(samples)
    return destination, first / rate, last / rate
