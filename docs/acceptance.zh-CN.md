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
