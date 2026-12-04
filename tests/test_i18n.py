import ast
import copy
import json
from pathlib import Path
import re
from string import Formatter

import pytest

from ptecoach.i18n import catalog, chinese_catalog, tr, message, using_language, load_language, save_language
from ptecoach.paths import AnalysisConfig, configuration


def fields(value):
    return sorted(name for _, name, _, _ in Formatter().parse(value) if name is not None)


def test_catalog_covers_all_explicit_interface_literals():
    root = Path(__file__).resolve().parents[1] / "ptecoach"
    for path in root.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and node.args and isinstance(node.args[0], ast.Constant)):
                source = node.args[0].value
                assert source in catalog(), (path.name, node.lineno, source)
    for source, target in catalog().items():
        assert fields(source) == fields(target), source
        assert not re.search(r"[\u4e00-\u9fff]", target), source
    for source, target in chinese_catalog().items():
        assert source in catalog()
        assert fields(source) == fields(target)


def test_translation_escapes_no_user_values_or_transcript():
    with using_language("en"):
        assert tr("新录音") == "New recording"
        assert tr("已导出：{0}", "新录音/中文.wav") == "Exported: 新录音/中文.wav"
        assert message("同文本匹配 100% · 差异需回听") == "Text match 100% · Review differences by listening"
        assert message("建议核查：新录音") == "Review: 新录音"
    with using_language("zh-CN"):
        assert tr("已导出：{0}", "中文.wav") == "已导出：中文.wav"


def test_language_preference_isolated_and_preserves_other_settings(tmp_path, monkeypatch):
    monkeypatch.delenv("PTECOACH_LANGUAGE", raising=False)
    with configuration(AnalysisConfig(tmp_path / "data")), using_language("zh-CN"):
        path = tmp_path / "data/preferences.json"
        path.parent.mkdir()
        path.write_text('{"other": 1}', "utf8")
        save_language("en")
        assert load_language() == "en"
        assert json.loads(path.read_text("utf8")) == {"other": 1, "language": "en"}
        assert load_language("zh-CN") == "zh-CN"
    with pytest.raises(ValueError):
        save_language("unsupported")


def test_english_views_do_not_mutate_or_translate_user_fields():
    from ptecoach.report import report_html, export_report
    from ptecoach.coaching_view import inspection_html
    from ptecoach.methods import methods_html
    result = json.loads((Path(__file__).parent / "fixtures/analysis.json").read_text("utf8"))
    result["audio"]["name"] = "用户录音.wav"
    result["reference"] = "<script>原始用户文本</script>"
    result["words"][0]["text"] = "新录音"
    before = copy.deepcopy(result)
    with using_language("en"):
        report = report_html(result)
        assert 'lang="en"' in report
        assert "用户录音.wav" in report and "新录音" in report
        assert "&lt;script&gt;原始用户文本&lt;/script&gt;" in report
        assert "<script>" not in report
        evidence = inspection_html(result, index=3, detailed=True)
        assert "Word measurements" in evidence
        assert "Word measurements" not in inspection_html(result, index=3, detailed=False)
        assert not re.search(r"[\u4e00-\u9fff]", methods_html())
        assert "原始识别" not in report
    assert result == before


def test_engine_results_identical_in_both_interface_languages(monkeypatch, tmp_path):
    import numpy as np
    from ptecoach.analysis import analyze
    import wave
    source = tmp_path / "input.wav"
    with wave.open(str(source), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(np.zeros(16000, dtype="<i2").tobytes())
    monkeypatch.setenv("PTECOACH_HOME", str(tmp_path / "data"))
    values = []
    for lang in ("zh-CN", "en"):
        with using_language(lang):
            values.append(analyze(str(source), "", lambda *a: None, True))
    for key in ("status", "words", "metrics", "issues", "limitations", "schema_version", "coaching"):
        assert values[0].get(key) == values[1].get(key), key
