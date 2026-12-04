"""Small shared presentation vocabulary; full evidence remains in reports."""
STYLES = {
    "stress_contrast": ("重音", "#9b2877", "#fbe4f2", "主重音带出来，其他音节收紧。"),
    "function_weight": ("弱读", "#a34808", "#fff0d8", "非强调时缩短这个词，连入后面的短语。"),
    "word_pacing": ("偏长", "#8b6414", "#fff6d8", "保留重音和词尾，放回短语读紧凑。"),
    "text": ("重复", "#a63f40", "#ffe8e8", "连读整个意群，减少回头重起。"),
    "phrasing": ("长停", "#b33232", "#ffe4e4", "提前准备下一意群，缩短这处停顿。"),
}


def issue_cue(issue, result=None):
    category=issue.get("category","")
    label,color,background,action=STYLES.get(category,("回听","#a34808","#fff0d8","回听这一处，再复录。"))
    if category=="phrasing":
        boundary=next((b for b in (result or {}).get("phrasing",{}).get("boundaries",[])
                       if b["id"]==issue.get("boundary_id")),None)
        if boundary and boundary["kind"]=="cohesive_split":
            label,color,background,action="断组","#bd3434","#ffe4e4","把前后词连成一组，在组尾换气。"
    if category=="stress_contrast":
        item=next((p for p in (result or {}).get("coaching",{}).get("words",[])
                   if p["word_index"]==issue.get("word_index")),None)
        if item and item.get("prominent_index") is not None:
            label="重音偏移"
            action=f"主重音放在第 {item['primary_index']+1} 音节，其他音节收紧。"
        elif item and item.get("primary_index") is not None:
            label="轻重不足"
            action=f"突出第 {item['primary_index']+1} 音节，其他音节收紧。"
    return {"short_label":label,"color":color,"background":background,
            "tooltip":label+" · 待回听\n"+action}


def note_tooltip(note):
    if note.get("tooltip"):
        return note["tooltip"]
    kind=note.get("type","")
    return {
        "alignment":"词界待核对\n双击回听，必要时修正识别文字。",
        "duration":"这个词相对偏长\n放回短语，保留重音和词尾。",
        "reference_duration":"比示范局部偏长\n交替回听，比较节奏。",
        "reference_pause":"这处停顿比示范长\n交替回听前后意群。",
        "stress_contrast":"音节轻重待回听\n主重音突出，其他音节收紧。",
        "function_weight":"虚词偏重待回听\n非强调时缩短，连入短语。",
    }.get(kind,note.get("label","").split("；")[0][:64])
