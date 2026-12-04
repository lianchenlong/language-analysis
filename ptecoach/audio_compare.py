"""Three native/display modes; alignment changes graph coordinates, never audio."""
from .i18n import tr, message, language
import math
import statistics
import numpy as np
from .reference_audio import reliable


def word_alignment(user, reference, comparison):
    """Display all bounded same-text audio; diagnostic reliability stays separate."""
    left,right=user.get("word_timing",[]),reference.get("word_timing",[])
    segments=[]
    for i,j in sorted(comparison.get("mapping",{}).items()):
        if i>=len(left) or j>=len(right):
            continue
        a,b=left[i],right[j]
        if not all(r.get("start") is not None and r.get("end") is not None
                   and 0 <= r["start"] < r["end"] <= record["audio"]["duration"]
                   for r,record in ((a,user),(b,reference))):
            continue
        segment={"u0":a["start"],"u1":a["end"],"r0":b["start"],"r1":b["end"],
                 "user_index":i,"reference_index":j,"kind":"word",
                 "approximate":not (reliable(a) and reliable(b))}
        if segments and (segment["u0"]<segments[-1]["u1"]-1e-6 or segment["r0"]<segments[-1]["r1"]-1e-6):
            continue
        if segments:
            prev=segments[-1]
            consecutive = (prev["user_index"]+1==i and prev["reference_index"]+1==j)
            distance=i-prev["user_index"]
            same_run=(1 < distance <= 4 and j-prev["reference_index"]==distance
                      and all(comparison["mapping"].get(k)==prev["reference_index"]+k-prev["user_index"]
                              for k in range(prev["user_index"]+1,i)))
            # A collapsed CTC word has no interval. Bridge only a short complete
            # text run; borrow half of its two acoustic anchors if edges touch.
            if same_run and (segment["r0"]<=prev["r1"] or segment["u0"]<=prev["u1"]):
                if segment["u0"]-prev["u1"] <= 2 and segment["r0"]-prev["r1"] <= 2:
                    prev["u1"]=(prev["u0"]+prev["u1"])/2
                    prev["r1"]=(prev["r0"]+prev["r1"])/2
                    segment["u0"]=(segment["u0"]+segment["u1"])/2
                    segment["r0"]=(segment["r0"]+segment["r1"])/2
                    prev["approximate"]=segment["approximate"]=True
            if ((consecutive or same_run) and segment["u0"]>prev["u1"] and segment["r0"]>prev["r1"]
                    and (consecutive or max(segment["u0"]-prev["u1"],segment["r0"]-prev["r1"])<=3)):
                segments.append({"u0":prev["u1"],"u1":segment["u0"],"r0":prev["r1"],"r1":segment["r0"],
                                 "user_index":prev["user_index"],"reference_index":prev["reference_index"],
                                 "kind":"gap","approximate":bool(same_run or prev["approximate"] or segment["approximate"])})
        segments.append(segment)
    # Keep real leading/trailing audio too, but never bridge missing text.
    mapping=comparison.get("mapping",{})
    if segments and mapping.get(0)==0 and segments[0]["user_index"]==0:
        first=segments[0]
        if first["u0"]>0 and first["r0"]>0:
            segments.insert(0,{"u0":0.,"u1":first["u0"],"r0":0.,"r1":first["r0"],
                               "user_index":0,"reference_index":0,"kind":"edge","approximate":True})
    if segments and mapping.get(len(left)-1)==len(right)-1 and segments[-1]["user_index"]==len(left)-1:
        last=segments[-1]
        if last["u1"]<user["audio"]["duration"] and last["r1"]<reference["audio"]["duration"]:
            segments.append({"u0":last["u1"],"u1":user["audio"]["duration"],
                             "r0":last["r1"],"r1":reference["audio"]["duration"],
                             "user_index":len(left)-1,"reference_index":len(right)-1,"kind":"edge","approximate":True})
    return segments


def mapped_time(value, segments, inverse=False):
    a,b=("u","r") if inverse else ("r","u")
    for segment in segments:
        if segment[a+"0"]<=value<=segment[a+"1"]:
            fraction=(value-segment[a+"0"])/(segment[a+"1"]-segment[a+"0"])
            return segment[b+"0"]+fraction*(segment[b+"1"]-segment[b+"0"])
    return None


def aligned_trace(record,kind,segments):
    raw=trace(record,kind,(0,record["audio"]["duration"]),relative=True)
    times=np.asarray(raw["x"])
    out={"x":[],"y":[],"lo":[],"baseline":raw["baseline"]}
    for segment in segments:
        keep=np.flatnonzero((times>=segment["r0"]) & (times<segment["r1"]))
        if not len(keep):continue
        if out["x"]:
            out["x"].append(segment["u0"]);out["y"].append(float("nan"))
            if kind=="waveform":out["lo"].append(float("nan"))
        for k in keep:
            out["x"].append(segment["u0"]+(times[k]-segment["r0"])/(segment["r1"]-segment["r0"])*(segment["u1"]-segment["u0"]))
            out["y"].append(raw["y"][k])
            if kind=="waveform":out["lo"].append(raw["lo"][k])
    return out


def aligned_spectrum(record,segments,duration):
    spec=record.get("acoustics",{}).get("spectrogram",{})
    if not spec.get("db"):return None
    step=max(.02,duration/3000)
    centers=np.arange(step/2,duration,step)
    source_times=np.asarray(spec["times"])
    values=np.asarray(spec["db"],dtype=float)
    grid=np.full((len(centers),values.shape[1]),np.nan)
    for segment in segments:
        target=np.flatnonzero((centers>=segment["u0"]) & (centers<segment["u1"]))
        if not len(target):continue
        seconds=segment["r0"]+(centers[target]-segment["u0"])/(segment["u1"]-segment["u0"])*(segment["r1"]-segment["r0"])
        inds=np.searchsorted(source_times,seconds).clip(0,len(source_times)-1)
        before=np.maximum(0,inds-1)
        inds=np.where(abs(source_times[before]-seconds)<abs(source_times[inds]-seconds),before,inds)
        valid=abs(source_times[inds]-seconds)<=spec["hop_seconds"]
        grid[target[valid]]=values[inds[valid]]
    return {"data":grid,"start":0.,"width":len(centers)*step}


def display_context(user,reference,comparison,mode):
    u_duration=user["audio"]["duration"]
    reference_only=mode=="reference" and reference is not None
    active=mode=="compare" and reference is not None and comparison.get("usable",False)
    segments=word_alignment(user,reference,comparison) if active else []
    active=bool(active and segments)
    duration=reference["audio"]["duration"] if reference_only else u_duration
    note=(tr('示范原始时间 · 紫色') if reference_only else
          tr('青=你 · 紫=示范 · 逐词显示对齐；淡紫带=近似对齐') if active else
          tr('你的录音 · 原始声学单位') + (tr(' · 示范不可可靠对齐') if mode=="compare" else ""))
    return {"active":active,"mode":"reference" if reference_only else "compare" if active else "user",
            "requested_mode":mode,"segments":segments,"start":0.,"end":duration,
            "user":(0.,u_duration),"reference":(0.,reference["audio"]["duration"]) if reference else None,
            "offset":0.,"note":note}



def trace(record, kind, bounds, offset=0., relative=False):
    tracks = record.get("acoustics", {})
    source = tracks.get(kind) or (record.get(kind, []) if kind in ("waveform", "pitch") else [])
    points = [p for p in source if bounds[0] <= p["t"] <= bounds[1]]
    if not points:
        return {"x": [], "y": [], "lo": [], "baseline": None}
    x = [p["t"] + offset for p in points]
    if kind == "waveform":
        maximum = max(abs(p[key]) for p in points for key in ("hi", "lo"))
        divisor = maximum if relative and maximum > 0 else 1.
        return {"x": x, "y": [p["hi"]/divisor for p in points],
                "lo": [p["lo"]/divisor for p in points], "baseline": divisor}
    key = "hz" if kind == "pitch" else "dbfs"
    def valid(p):
        return p.get(key) is not None and math.isfinite(p[key]) and (kind != "pitch" or p[key] > 0)
    values = [p[key] for p in points if valid(p) and (
        kind == "pitch" or any(r["start"] <= p["t"] <= r["end"] for r in record.get("regions", [])))]
    if relative and len(values) < 3:
        return {"x": [], "y": [], "lo": [], "baseline": None}
    baseline = statistics.median(values) if relative else None
    ys = []
    for p in points:
        value = p.get(key)
        ys.append(float("nan") if not valid(p) else (
            12*math.log2(value/baseline) if relative and kind == "pitch"
            else value-baseline if relative else value))
    return {"x": x, "y": ys, "lo": [], "baseline": baseline}


def spectral_slice(record, bounds):
    """Crop both cells and extent, so shorter phrases do not display following words."""
    spec = record.get("acoustics", {}).get("spectrogram", {})
    if not spec.get("db"):
        return None
    indices = [i for i,t in enumerate(spec["times"]) if bounds[0] <= t <= bounds[1]]
    if not indices:
        return None
    a,b = indices[0],indices[-1]+1
    hop = spec["hop_seconds"]
    left = max(bounds[0], spec["times"][a]-hop/2)
    right = min(bounds[1], spec["times"][b-1]+hop/2)
    if right <= left:
        return None
    # Include the full frame at the edge; extent is clipped by the plot's crop.
    return {"data": spec["db"][a:b], "start": spec["times"][a]-hop/2,
            "width": (b-a)*hop, "bounds": (left,right)}
