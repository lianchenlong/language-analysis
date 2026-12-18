import json
import sys
import traceback


def emit(payload):
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False), flush=True)


def progress(stage, detail="", fraction=None):
    emit({"event": "progress", "stage": stage, "detail": detail, "fraction": fraction})


def compact_check(other):
    # Keep the second recording for playback, without duplicating plots in history.
    check = {key: other[key] for key in (
        "audio", "words", "word_timing", "synthesis_segments", "target_signature", "provenance",
        "alignment", "status", "reference", "text_source", "regions") if key in other}
    check["phrasing"] = {"boundaries": other.get("phrasing", {}).get("boundaries", [])}
    check["phonemes"] = [
        {"word_index": p["word_index"], "edits": p.get("edits", []),
         "supported_distance": p.get("supported_distance"), "phone_spans": [
            {"phone": s["phone"], "log_margin": s.get("log_margin")} for s in p["phone_spans"]]}
        for p in other.get("phonemes", []) if p.get("phone_spans") and p.get("word_index") is not None]
    return check


def make_reference(parent, request):
    from .analysis import analyze
    from .reference_audio import text_signature
    words = [w["text"] for w in parent["words"]]
    text = " ".join(words)
    signature = text_signature(parent)
    cpu = request.get("cpu", False)
    if not request.get("synthetic"):
        result = analyze(request["source"], text, progress, cpu)
        result.update(target_signature=signature, provenance={"kind": "imported", "label": "用户导入示范"})
        return result
    if request.get("voice_engine", "neural") != "neural":
        raise ValueError("仅支持离线神经示范；旧系统声音已移除。")
    from .neural_voice import synthesize

    def generate(voice):
        path, info = synthesize(text, voice, progress, words=words)
        ref = analyze(str(path), text, progress, cpu, known_words=words, segments=info.pop("segments"))
        ref.update(target_signature=signature, provenance={"kind": "synthetic", "label": "离线神经示范", **info})
        return ref

    result = generate(request.get("voice", "af_heart"))
    if request.get("cross_check"):
        other = generate("bf_emma" if result["provenance"]["culture"] == "en-us" else "af_heart")
        result["cross_check"] = compact_check(other)
    return result


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    try:
        request = json.loads(sys.stdin.readline())
        action = request.get("action", "analyze")
        if action == "prepare":
            from .resources import prepare_resources
            prepare_resources(progress=progress, source=request.get("source"))
            emit({"event": "ready"})
        elif action == "prepare_voice":
            from .neural_voice import prepare
            prepare(progress)
            emit({"event": "ready"})
        elif action == "analyze":
            from .analysis import analyze
            from .store import Store
            result = analyze(request["source"], request.get("reference", ""), progress, request.get("cpu", False),
                             request.get("task_type"), request.get("task_context", ""))
            Store().save(result)
            emit({"event": "result", "result": result})
        elif action == "revise":
            from .analysis import revise
            from .store import Store
            store = Store()
            original = store.get(request["id"])
            if original is None:
                raise ValueError("找不到待修订的记录")
            result = revise(original, request["transcript"], request.get("reference", ""))
            store.save(result)
            emit({"event": "result", "result": result})
        elif action == "enhance":
            from .audio import decode
            from .prosody import enrich
            from .alignment import apply_alignment, REVISION
            from .coaching import refresh_coaching, REVISION as COACH_REVISION
            from .store import Store
            store = Store()
            original = store.get(request["id"])
            if original is None:
                raise ValueError("练习记录已不存在")
            progress("补充对齐与意群分析", "读取本地录音，保留原始转写。")
            needs_coaching = (original.get("coaching", {}).get("revision") != COACH_REVISION
                              or request.get("realign") or request.get("refresh_coaching"))
            samples, _ = decode(original["audio"]["playback_path"])
            if original.get("alignment", {}).get("revision") != REVISION or request.get("realign"):
                original = apply_alignment(original, samples, progress, request.get("cpu", False))
            result = enrich(original, samples)
            if needs_coaching:
                progress("音节重音与虚词训练", "测量核心元音，保留不确定性。")
                result = refresh_coaching(result, samples, progress, request.get("cpu", False))
            reference=result.get("speech_reference")
            if reference and (reference.get("alignment",{}).get("revision")!=REVISION or request.get("realign")):
                from pathlib import Path
                path=reference.get("audio",{}).get("playback_path","")
                if path and Path(path).is_file():
                    progress("修复示范逐词分析", "重新分段对齐，保留示范声音及原始识别。")
                    ref_samples,_=decode(path)
                    reference=apply_alignment(reference,ref_samples,progress,request.get("cpu",False))
                    result["speech_reference"]=enrich(reference,ref_samples)
                    check = result["speech_reference"].get("cross_check")
                    if check:
                        other_path = check.get("audio", {}).get("playback_path", "")
                        if other_path and Path(other_path).is_file():
                            other_samples, _ = decode(other_path)
                            check = apply_alignment(check, other_samples, progress, request.get("cpu", False))
                            check = compact_check(enrich(check, other_samples))
                            result["speech_reference"]["cross_check"] = check
                        else:
                            check["word_timing"] = []
                            check["phrasing"] = {"boundaries": []}
            store.save(result)
            emit({"event": "result", "result": result})
        elif action == "speech_reference":
            from .reference_audio import text_signature, compare_reference
            from .store import Store
            store = Store()
            parent = store.get(request["id"])
            if parent is None or not parent.get("words"):
                raise ValueError("请先分析你的录音，再添加同文本示范。")
            signature = text_signature(parent)
            reference = make_reference(parent, request)
            comparison = compare_reference(parent, reference)
            # Re-read to avoid restoring stale user changes while inference ran.
            latest = store.get(parent["id"])
            if (latest is None or text_signature(latest) != signature or
                    [w["text"] for w in parent["words"]] != [w["text"] for w in latest["words"]]):
                raise ValueError("原记录或文本已改变，请重新添加示范。")
            latest["speech_reference"] = reference
            store.save(latest)
            emit({"event": "result", "result": latest})
            progress("示范已添加", comparison["status"])
        elif action == "practice":
            from .analysis import analyze
            from .coaching import compare_practice, add_coaching
            from .store import Store
            store = Store()
            assignment = request["assignment"]
            parent = store.get(assignment["parent_id"])
            if parent is None:
                raise ValueError("原练习记录已删除，不能建立对比。")
            result = analyze(request["source"], assignment["text"], progress, request.get("cpu", False))
            expected = [w["text"].lower().strip(".,!?;:") for w in parent["words"][assignment["first"]:assignment["last"] + 1]]
            actual = [w["text"].lower().strip(".,!?;:") for w in result["words"]]
            if expected == actual:
                result["intentional_focus"] = [i - assignment["first"] for i in parent.get("intentional_focus", [])
                                               if assignment["first"] <= i <= assignment["last"]]
                result = add_coaching(result)
            result["practice"] = compare_practice(parent, result, assignment)
            # Phrase drills use a verbatim target but retain the originating task.
            if "task_type" in parent:
                result["task_type"] = parent["task_type"]
            store.save(result)
            emit({"event": "result", "result": result})
        else:
            raise ValueError("未知任务")
    except Exception as error:
        traceback.print_exc(file=sys.stderr)
        emit({"event": "error", "message": f"{type(error).__name__}: {error}"})
        sys.exit(1)


if __name__ == "__main__":
    main()
