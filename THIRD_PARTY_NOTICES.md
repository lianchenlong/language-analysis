# 第三方组件与来源

本地程序使用以下开源组件。发行包保留所用 Python 包的许可证及 `.dist-info` 元数据。模型首次单独下载，不嵌入应用程序。

| 组件 | 许可 / 来源 |
| --- | --- |
| Python | PSF License，https://www.python.org |
| PySide6 / Qt | LGPLv3 / GPL / 商业多重许可，https://doc.qt.io/qtforpython-6/licenses.html |
| pyqtgraph | MIT，https://github.com/pyqtgraph/pyqtgraph |
| NumPy | BSD，https://numpy.org |
| PyAV / FFmpeg | PyAV BSD；所带 FFmpeg 组件许可见包元数据，https://github.com/PyAV-Org/PyAV |
| faster-whisper / CTranslate2 | MIT，https://github.com/SYSTRAN/faster-whisper |
| Whisper large-v3 | MIT，https://huggingface.co/Systran/faster-whisper-large-v3 |
| Silero VAD | MIT，https://github.com/snakers4/silero-vad |
| ONNX Runtime | MIT，https://github.com/microsoft/onnxruntime |
| PyTorch | BSD，https://github.com/pytorch/pytorch |
| Transformers / 音素模型 | Apache-2.0，https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft |
| phonemizer / eSpeak NG | GPLv3，https://github.com/bootphon/phonemizer ，https://github.com/espeak-ng/espeak-ng |
| requests / psutil | Apache-2.0 / BSD，见发行元数据 |
| SpeechOcean762 | 验证语料，不用于训练或冒充 PTE 校准；https://github.com/jimbozhang/speechocean762 |
| Praat / Parselmouth 0.4.7 | GPLv3，https://github.com/YannickJadoul/Parselmouth；内置 Praat 6.1.38，用于自相关 F0 |
| ECDICT | 上游 MIT，https://github.com/skywind3000/ECDICT；词典索引保留 `assets/ECDICT-LICENSE.txt` |
| CMUdict | Carnegie Mellon 许可见 `assets/CMUDICT-LICENSE.txt`，https://github.com/cmusphinx/cmudict |
| Wav2Vec2 base 960h | Apache-2.0，https://huggingface.co/facebook/wav2vec2-base-960h；额外本地强制对齐模型 |
| spaCy / en_core_web_sm 3.8.0 | MIT，https://spacy.io/models/en；本地句法依存分析，模型/许可证随运行库附带 |
| num2words | LGPL，包内许可证；只用于将数字文本规范化为英文对齐目标，不访问网络 |
| kokoro-onnx 0.6.1 | MIT，https://github.com/thewh1teagle/kokoro-onnx；发行包保留 dist-info/licenses/LICENSE；wheel SHA-256 `50c8de4950d601df41428ee5462a48c8a78bef441bf671f2492e070ef44d8a32` |
| Kokoro-82M v1.0 / voices | Apache-2.0，https://huggingface.co/hexgrad/Kokoro-82M；模型卡固定 revision `f3ff3571791e39611d31c381e3a41a3af07b4987`，保存于 `assets/KOKORO-MODEL-CARD.md`，许可证文本 `assets/KOKORO-APACHE-2.0.txt`。ONNX/声音文件来自 thewh1teagle/kokoro-onnx 的 `model-files-v1.0` 发布，完整 SHA-256 固定在 `neural_voice.py`，独立下载存于 models/neural_voice。 |

## 0.13.0 开源候选 / Open-source candidate

Project-owned source is offered under GPL-3.0-or-later; dependencies and data retain
their own licenses, not the project's license by implication. See LICENSE.
Source repository: https://github.com/lianchenlong/language-analysis.
The Python package has not been published to PyPI. Contributors must have the right
to publish their contributions; dependency and data attributions remain applicable.
See SECURITY.md for private reporting guidance and its current limitations.

源码包与 wheel 不带模型、个人音频或生产词典数据库。`tests/fixtures/lexicon.sql`
是固定 ECDICT/CMUdict 的小型测试子集，沿用相同原许可。句法测试注释来自 MIT 的
en_core_web_sm 3.8.0；合成分析文本和时间是新建工程夹具，不是个人记录。

The model preparation command downloads weights separately, including the MIT
English syntax model. Pinned source revisions and hashes are shipped as metadata.
The GPLv3 path preserves existing GPL dependencies rather than claiming they can
be relicensed as MIT. Qt remains dynamically installed and desktop-only.
FFmpeg build-specific licensing must be retained from the installed PyAV wheel;
this release does not bundle or relicense an FFmpeg executable.

任何后续二进制分发都应复核其实际所含组件，保留 GPL、Qt、FFmpeg 等完整许可和
必要源码提供方式；本轮的独立源码/wheel 构建不等于独立桌面安装包合规审核完成。
