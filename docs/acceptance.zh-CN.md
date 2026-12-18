# 验收与平台支持

目标：Python 3.12、Windows 10/11 x64、macOS 14+ Apple Silicon。
用户已确认 Mac 可以启动运行，布局与 Windows 一致。该机器的词典准备因 gzip
长度判断失败；修复已在本地验证，仍需 Mac 重试。录音权限、完整推理及下列设备检查
尚未完成；CI 配置不是执行证据。
CI 使用 Windows Server 2022、macOS 15 ARM64，不能代替 Windows 10/11 和最低
macOS 14 的真机验证。runner 标签按 GitHub 官方镜像矩阵选择，不使用随时变更的
`macos-latest` 标签。

普通测试从不含模型、个人 output 和历史库的干净源码执行：

```sh
uv sync --locked --extra desktop
uv run --extra desktop python -m pytest
uv run --extra desktop python scripts/public_release.py
```

新环境安装 wheel 后离开源码目录，运行 `python -m ptecoach doctor`，
再以脚本绝对路径执行 `public_acceptance.py --home <PTECoachAcceptance> --gui`。
自动界面检查可设置 `QT_QPA_PLATFORM=offscreen`；不会启用麦克风。

完整模型验收使用新写文本生成示范，步骤与英文文档一致：

1. 显式准备全资源及神经示范到独立的 `PTECoachFullAcceptance`。
2. `python examples/make_reference.py --home <该目录>` 生成公开合成音频。
3. 用同目录、models 和音频执行 `scripts/public_acceptance.py --gui --audio ...`。
4. 核对 API、worker、CLI 的结果语义、原音哈希、报告、三模式及选择宽度保持。

Python socket 禁网不等于系统防火墙隔离；合成音频验证管线，不验证真人发音准确性。

## 两平台人工验收

记录系统、CPU、内存、Python、依赖锁与模型校验信息。
分别验证 uv 和 venv＋pip 从新环境安装；准备资源、导入示例、完整分析、
图表三模式、选词不改缩放、A/B 与片段试听、暂停/循环、导出。

实际点击录音后检查授权、拒绝、重新授权、无设备、设备原生格式和保存后听感；
确认点击前没有采集。取消分析和关闭窗口后检查残留子进程。重开历史核查原音、
删除范围；系统断网后重跑本地分析。完整十分钟推理单列，不以短音频替代。

Mac 录音使用 `ptecoach mac-app --open` 生成并打开 PTECoach.app。验证点击开始录音
后才请求权限，系统设置能显示应用，并检查拒绝与重新授权。另测编译器缺失提示和
环境移动后重新生成。原生开发启动器仅有本地临时签名，未公证，权限归属仍需真机验证。

中英文各检查三种窗口尺寸。切换应保留草稿、选词、缩放和分析数据，用户文本及
词典原文保持不变；构建产物必须包含两种语言目录。

所有未完成项如实保留，不据合成交互夹具声称学习改善或错误分类有效。

## 语音证据评测

另行准备 [SpeechOcean762](https://www.openslr.org/101/)（Zhang 等，2021，CC BY 4.0）解压目录与本地模型。音频、人工标签和私人分析不随软件发布。脚本不联网、不写历史，首次采集要求新文件；后续可直接重算统计。

```sh
python scripts/public_speech_audit.py adults.jsonl --corpus /path/to/speechocean762 --speakers 6 --utterances 2
python scripts/public_speech_audit.py adults.jsonl --precision 0.90
python scripts/public_speech_audit.py fresh.jsonl --corpus /path/to/speechocean762 --exclude adults.jsonl --speakers 12 --review-dir measurements
```

新一轮采集要用 `--exclude` 列出每一批已查看的 JSONL（可重复传入）。先排除所有旧说话人，再按 WAV 的 SHA-256 拒绝重复录音；不能只增大 `--speakers`。新文件记录计划行数，汇总会拒绝缺失整对的中断批次、两条路径的词序索引或标签不一致。旧文件仍可汇总，但没有计划行数时无法识别完全缺少的录音。`--review-dir` 另存已知文本路径的词界与停顿，仅供分析者使用，不给盲听者看；做示范对比需配上对应 `speech_reference`，否则只能验人工词界。

固定种子 762；剔除早期试验的 6 名说话人，官方 train 的成人按说话人分成训练和开发组，官方 test 单独留出。每组默认 6 人，每人前 2 句。`known` 用人工词序与字符 CTC，不伪造 ASR 概率；`asr` 走正常转写并提供相同辅助文本。每词至少一个人工音素均分低于 1.0 作为代理阳性，不代表具体错误类型。`legacy` 是当前管线套用旧规则，不等同于重跑旧版本；`weighted` 使用发音特征距离，`margin` 用最小区间对数差的相反数。无预测时精确率为空。证据不足词计入弃判，阳性弃判也计入漏报。

阈值只在训练和开发组选择，开发组精确率 Wilson 95% 下界须达目标且至少 3 位说话人产生提示。该下界未处理同一说话人内的相关性，只作筛选；`selected=null` 表示没有达标候选。保留集不能反复用于调参，任何结果都不会写回产品阈值。

`test_speaker_bootstrap` 固定种子 762，对测试组按说话人整组有放回抽样 2,000 次，同时比较 `weighted` 与 `legacy` 的精确率、召回率和配对差值。说话人少于两位或有效抽样少于 95% 时不报告对应区间。该区间是小样本不确定性线索，不用于选阈值。

新版采集会单列 `evidence`：整体文本不匹配、无对应词、无词界和音素路径缺失分别计数，另列阳性缺失。短句已知词序且字符对齐整段拒绝时，尝试独立的音素 CTC；仅限有语音、单段、至多 12 秒且至多 24 词的已知文本或合成输入。恢复的 `whole` 假设不计可靠词界，不参与重音、精确选区或自动纠错。普通录音即使填写辅助文本也不绕过文本匹配检查。

为保持可比性，`legacy`、`weighted`、`margin` 不计整段恢复值。固定对照 `recovered` 只加入恢复值，`supported` 再取美英参考和核心/扩展窗口的最小特征距离；空解码及声调数字弃判。`legacy_intersection` 仅检查旧 ASR 候选再加一致性条件的影响。新规则只做离线对照，不会按实验结果自动更改产品提示。`coverage` 是可计算证据的比例，不代表可靠词界或正确率。

时长、停顿与人工词界需独立盲听。先按说话人划分三组，再听原音，覆盖有提示和无提示的位置，不向听评者显示算法标记。把导出的结果 JSON 与核定后的 JSONL 放在同一目录，用 `--reviews reviews.jsonl` 追加评测。每条录音一行，`fingerprint` 对应 `recording_fingerprint`，`index` 从 0 开始，`word` 须含原标点，`bounds` 为人工起止秒数。两种布尔标签分别指该词是否异常延长、该词后是否不当停顿；未标注用 `null`，不是 `false`。示意行：

```json
{"result":"a.json","fingerprint":"...","speaker":"s1","fold":"dev","labels":[{"index":0,"word":"We","bounds":[0.14,0.42],"reference_duration":false,"reference_pause":null}]}
```

需同时有 `train`、`dev`、`test`，同一录音不可重复。脚本按可靠词界计算平均绝对误差，并用产品同一套比较函数测试时长比及停顿差；没有人工词界不估算误差。音高、能量和重读核占比仍仅展示测量。
`paired_at_defaults` 只对带辅助示范且有明确人工标签的同一批位置比较单示范与双示范。未标、无法判断和无预测时的精确率不得当作正确；没有产生提示就不能验证提示精度。

## 音素级开发实验

以下脚本只在显式运行时处理本地语料。不要把语料、缓存、复核片段或个人历史提交到仓库。准备 [SpeechOcean762](https://www.openslr.org/101/)、作者的[详细分数](https://github.com/jimbozhang/speechocean762/blob/main/resource/scores.json) 和 [LibriSpeech dev-clean](https://www.openslr.org/12/)。前者由 Zhang 等发布，后者由 Panayotov 等发布，均按 CC BY 4.0 提供。LibriSpeech 是英语朗读对照，并非逐个验证的母语说话人或无误读金标准。

在已具备应用依赖、模型、词典和英语句法资源的环境中运行。`--asr` 只附加能按词序精确匹配的 Whisper 概率；所有路径均用已知文本定位，不是端到端纠错。缓存按录音独立写入，重跑复用；更换模型、语料或分析版本时使用新目录。`--scores` 会校验词序、ARPAbet 及分数；无详细标注时不能验证具体替换类型。

```sh
python scripts/public_phone_cache.py ocean /data/speechocean762 output/phones --scores /data/scores.json --asr
python scripts/public_phone_cache.py libri /data/LibriSpeech/dev-clean output/phones --limit 4 --asr
python scripts/public_phone_cache.py kokoro-af_heart /data/speechocean762 output/phones --cpu
```

默认只取官方 train 的成人，固定种子 762 后按说话人分为训练与开发。另用 `--split test` 只将官方 test 缓存到 `frozen`。训练和复核脚本不读取该分区；过去试验中查看过的测试说话人不能再次作为新盲测。音素严格一对一映射，整词失败保留弃判行；插音归入相邻空隙，不挪用人工分数。原始音素分、具体误读类型与模型输出分开。缺失 Whisper 概率不是 0 置信度。

拟合另需 scikit-learn、SciPy 及 threadpoolctl，建议用独立的实验环境；本地验证组合为 Python 3.12、NumPy 2.2.6、SciPy 1.15.3、scikit-learn 1.7.2、threadpoolctl 3.6.0，不改变应用安装依赖。实验输出目录必须不存在。复核脚本会生成含音频的离线 HTML，不要将页面误当成只含文字的报告。

```sh
python scripts/public_phone_experiment.py output/phones output/experiment --voice kokoro-af_heart
python scripts/public_phone_e1.py output/phones output/e1
python scripts/public_phone_review.py output/experiment/acoustic.jsonl /data/speechocean762 output/phone-review
python scripts/public_phone_review.py output/phone-review/manifest.json --feedback phone-reviews.json
```

- 只在训练说话人上做五折分组交叉验证，用折外预测拟合 sigmoid 校准，再在开发组比较不加对照、加真人对照、再加同句合成差值。人工单音素分低于 1 是代理标签，不等于某一具体替换成立。报告同时给出可用位置内和全部阳性上的召回率。对照的解码分歧率不等于误报率。CMU 多读音、常用弱读、元音间闪音及辅音群中 t/d 省略只作变体敏感性特征，不修改词界或人工标签。
- 固定概率阈值 0.5，不搜索测试集。分类别统计只作准入筛查；开发组 Wilson 下界达 90% 且至少三位说话人触发也不自动上线。类别可重叠。`exact_edit_support` 单列具体类型支持，未知和近似标签不算已证实。复核优先选分类器误报，数量不足则单列人工满分而解码不同的原始样例，最多 100 条，每个词位置一次。
- 累积实验按说话人、期望音素和录音去重，取每段首个合格位置。每类编辑至少来自 3 段录音且对照有 30 个机会；以平滑对照率为 Beta 先验均值，强度 10。超过对照率的后验概率大于 95% 只说明模型反复分歧。每人至多取 3 项，以至少 2 段独立人工标注明确支持相同编辑为命中，分母同时报告固定槽位和实际展示数。证据不足不代表读对。只在有说话人 ID 的离线实验运行，不把本机多人的录音合并为一个用户。

### E1：弱词界与低分检测

独立读取 Ocean 训练/开发及 Libri 对照缓存和本地词典，不需要合成示范或重新推理。A 沿用上述真人对照组；B 仅放宽词界要求，使用原始 CTC 置信度、整句回退标记、对齐方法和分数。两组共享训练说话人五折、正则和校准方法。人评分 `<1` 为主，`<2` 为敏感性分析；不修改回听时间或诊断开关。

`report.json` 分别统计开发全集与映射成功子集。弃判不能触发提示，计入召回分母；AP 将弃判并列置零，另报去掉末档贡献的版本。分层 AUC 同列可评分、含零分弃判及相同弃判条件下的理论上限。`envelope_*` 是开发集上满足精确率要求的最大召回，不是可部署阈值；`train_locked_*` 仅用训练折外分数选阈值。按开发说话人配对重采样 2,000 次，固定已训练模型。`dev-scores.jsonl` 中弃判为 `null`。同词排序不能验证音频边界或具体误读。
