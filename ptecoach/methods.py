"""Measurement definitions and limits shown in the application."""
from .i18n import language

_ZH = """
<h2>方法与限制</h2>
<p>本工具提供声学测量和回听线索，不输出 PTE 评分或自动发音诊断。</p>
<h3>音频与时间</h3>
<p>音频解码为 16 kHz 单声道。Whisper large-v3 提供转写；字符 CTC 强制对齐补充逐词时间。
原音与原始识别保留。词界为模型估计，低置信或缺失位置不作为可靠诊断证据。</p>
<h3>声学轨道</h3>
<ul><li>波形：原始采样幅度。</li><li>音高：Praat 自相关 F0，60–500 Hz，20 ms 步长；无声和不可靠位置留空。</li>
<li>能量：40 ms 窗口 RMS 换算为 dBFS，不是声压级。</li>
<li>频谱：40 ms Hann 窗、1024 点 FFT，相对该录音谱峰值。不能据亮度比较不同设备的绝对音量。</li></ul>
<h3>示范对比</h3>
<p>同词位置、双方词界可靠且整词音素序列相同时，列出你的音素对数差减去示范值。相同替换或缺失也出现在示范中时单独标注；没有共同分歧不代表用户读错。主、辅助示范分开显示，不挑选最有利的音素。</p>
<p>生成示范直接使用核对后的文本，按合成片段采样数限制字符对齐，不重复识别；拼接点不比较停顿。导入示范仍转写。
辅助口音只能撤回未共同支持的时长和停顿提示。逐词表用可靠配对词的中位数归一，峰位按词内时间比例，音高走向比较末段与首段各三分之一。</p>
<p>原音与示范使用同词序映射。对比模式只调整图形时间坐标，不改变声音或真实时长。
淡紫带表示近似映射，不加入可靠词对。对比波形各自峰值归一，F0 转为相对中位数的半音，
能量相对语音帧中位数。各自语音模式保留原始单位。</p>
<p>试听尾音保护增加前 25 ms、后最多 90 ms，并限制不包含完整下一词；不改写测量词界。</p>
<h3>回听筛选</h3>
<p>整段文本不符时先回听，按实际读法修正识别文字，不能用原文覆盖漏读。已知短句的整段音素假设不补写词界。解码带声调数字或证据缺失时保留原始序列，不解释为具体英语音素错误。</p>
<p>音素扩展窗口包含相邻锚点间的帧，可能含连读。区间对数差为目标音素与最强竞争音素的平均对数后验之差，排除空白和特殊标记。实验性替换、插入和缺失不进入训练优先项。</p>
<p>停顿由持续低能量证据测量，不直接使用词界间隙。250/800/1200 ms 用于紧密词组、句中、句间筛选。
逐词时长以至少8个可靠非边界词建立中位数/MAD基线；示范差异先折算整段语速。
这些参数是工程筛选值，不是语言学统一标准或考试扣分线。</p>
<p>重音线索结合可靠核心元音时长、能量、F0和词典参照，排除边界、文本不匹配和有意强调。
词典重音不等于实际发音评价；保守字母映射不是人工音节边界。音素规则尚未通过有效性验证。</p>
<h3>来源</h3>
<p><a href="https://www.fon.hum.uva.nl/praat/manual/Sound__To_Pitch__ac____.html">Praat</a> ·
<a href="https://github.com/cmusphinx/cmudict">CMUdict</a> ·
<a href="https://github.com/skywind3000/ECDICT">ECDICT</a> ·
<a href="https://arxiv.org/abs/2303.00747">WhisperX 对齐方法</a></p>
<p>重音、弱读及停顿解释依赖语境。合成示范不是教师验证的标准；学习效果需真人听评及跨句复查。</p>
"""
_EN = """
<h2>Methods and limits</h2>
<p>This tool provides acoustic measurements and listening cues, not PTE scores or validated pronunciation diagnoses.</p>
<h3>Audio and timing</h3>
<p>Audio is decoded to 16 kHz mono. Whisper large-v3 provides ASR; character CTC alignment adds word timing.
Original audio and ASR are preserved. Word boundaries are estimates; low-confidence or missing boundaries are not reliable diagnostic evidence.</p>
<h3>Acoustic tracks</h3>
<ul><li>Waveform: original sample amplitude.</li><li>Pitch: Praat autocorrelation F0, 60–500 Hz, 20 ms steps; uncertain and unvoiced frames remain missing.</li>
<li>Energy: 40 ms RMS in dBFS, not sound-pressure level.</li><li>Spectrum: 40 ms Hann window, 1024-point FFT, relative to the recording spectral peak.
Brightness does not compare absolute loudness across devices.</li></ul>
<h3>Reference comparison</h3>
<p>Per-phone differences subtract the reference log margin at the same occurrence, requiring reliable word boundaries and identical phone sequences. Shared substitutions or deletions are noted separately. An unshared edit does not establish a learner error. Primary and secondary references remain separate.</p>
<p>Generated speech uses known words and sample-bounded segments, not ASR. Joins are excluded from pause comparisons.
Imported audio still uses ASR. A second accent can only veto duration and pause cues. Tables use paired-word medians,
within-word peak position and pitch movement from the first to the last third.</p>
<p>Matching words map reference display coordinates to your audio. Display alignment does not change sound or true duration.
Shaded approximate boundaries are excluded from reliable diagnostic pairs. Waveforms are peak-normalized; F0 is relative to each median;
energy is relative to median speech-frame energy. Individual modes retain original units.</p>
<p>Tail protection adds 25 ms before and up to 90 ms after a selection without including the complete next word. Measured boundaries are unchanged.</p>
<h3>Review criteria</h3>
<p>When texts differ substantially, listen first and transcribe only what was said. Whole-reading phone hypotheses never replace word timing. Missing decodes or tone digits are not interpreted as English phone errors.</p>
<p>Extended phone windows may include linking. Log margins subtract the strongest competing phone’s mean log posterior from the target mean, excluding blank and special tokens. Experimental edits do not create practice priorities.</p>
<p>Pauses require sustained low-energy evidence, not just word gaps. The 250/800/1200 ms criteria target cohesive phrases,
within-sentence and inter-sentence positions. Word-duration baselines require at least eight reliable non-boundary words;
reference comparisons adjust for overall rate. These are engineering filters, not linguistic norms or exam deductions.</p>
<p>Stress cues combine reliable vowel-nucleus duration, energy, F0 and lexical references, excluding uncertain boundaries,
text mismatches and intentional emphasis. Lexical stress and conservative spelling highlights are references, not measured correctness.
Phoneme diagnosis remains unvalidated.</p>
<h3>Sources</h3>
<p><a href="https://www.fon.hum.uva.nl/praat/manual/Sound__To_Pitch__ac____.html">Praat</a> ·
<a href="https://github.com/cmusphinx/cmudict">CMUdict</a> ·
<a href="https://github.com/skywind3000/ECDICT">ECDICT</a> ·
<a href="https://arxiv.org/abs/2303.00747">WhisperX alignment methods</a></p>
<p>Stress, weak forms and pauses require context. Synthetic speech is not a teacher-verified standard. Learning effects require listening review and new contexts.</p>
"""


def methods_html():
    return _EN if language() == "en" else _ZH


# Compatibility for callers that import the Chinese document directly.
METHODS_HTML = _ZH
