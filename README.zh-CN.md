# PTECoach

本地英语语音分析工具，提供 Python API、命令行和桌面界面。

[English](README.md) · [开发文档](docs/development.zh-CN.md) · [验收说明](docs/acceptance.zh-CN.md)

分析转写、逐词时间、音高、能量和频谱，支持选词回听、示范对比和短语复录。提示用于辅助回听，不是经校准的发音诊断或 PTE 评分。

## 环境要求

- Python 3.12。
- Windows 10/11 x64 或 macOS 14+ Apple Silicon。用户已确认 Mac 可启动、布局与 Windows 一致；完整设备验收仍有未完成项。
- 模型需要数 GB 磁盘空间。默认使用 CPU，Windows 可选 NVIDIA CUDA。

## 安装与启动

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 后执行：

```sh
git clone https://github.com/lianchenlong/language-analysis.git
cd language-analysis
uv sync --locked --extra desktop
uv run --extra desktop ptecoach resources prepare --with-voice
uv run --extra desktop ptecoach gui
```

在 **更多 → 界面语言** 中切换简体中文和英文，选择会自动保存。转写、词典原文和
测量数据不随界面语言改写。

Mac 录音需要应用身份及麦克风用途声明。若提示拒绝权限，但系统设置中没有应用条目，
关闭窗口后执行：

```sh
uv run --extra desktop ptecoach mac-app --open
```

该命令使用 Xcode Command Line Tools 和当前 Python 环境生成
`~/Applications/PTECoach.app`。从该应用录音并允许系统授权提示。缺少编译器时先执行
`xcode-select --install`。详见[开发文档](docs/development.zh-CN.md#mac-录音)。

资源准备会下载固定版本的模型并构建词典，显示进度并校验 SHA-256。下载失败后重试同一命令即可复用已校验文件。安装代码本身不会下载模型。

仅使用分析库时执行 `uv sync --locked`，不安装桌面依赖。venv/pip 安装、离线资源包和 CUDA 配置见[开发文档](docs/development.zh-CN.md)。

## API 与命令行

```python
from ptecoach import AnalysisConfig, analyze, export_report

result = analyze("recording.wav", config=AnalysisConfig(device="cpu"))
export_report(result, "result.html")
```

```sh
uv run --extra desktop ptecoach doctor
uv run --extra desktop ptecoach analyze recording.wav --output result.json
uv run --extra desktop python -m pytest
```

分析返回 schema v4 结果。调用方应检查 `status`、`limitations` 和能力标记，不能只凭函数返回判断分析完整。库调用不自动保存历史。

## 数据与限制

本地模型推理不上传录音。网络仅用于明确的资源准备、用户提供的音频地址和外部文档。原音复制后处理，不修改原件；麦克风只在用户点击开始后启用。

默认数据目录：Windows 为 `%LOCALAPPDATA%/PTECoach`，Mac 为 `~/Library/Application Support/PTECoach`。可通过 `PTECOACH_HOME`、`PTECOACH_MODELS` 或显式 API/CLI 参数更改。

导入支持 PCM WAV 和 MP3，上限 100 MB、10 分钟。直接录音上限 120 秒，短语复录上限 60 秒。示范使用 Kokoro 或导入录音，合成声音不等于教师验证的标准。

**添加示范 → 生成神经示范**：先核对当前转写，再从 28 个英语音色中选主示范。合成时用已知文本做声学对齐，不重复转写；导入示范仍需识别。可勾选另一口音辅助核对，只有两条示范一致支持的时长、停顿差异才标记。主示范用于图表和分段试听，辅助示范可整段试听。旧示范需重新生成才能使用分段锚点。

选词后打开**选区依据与练法**或导出 HTML，查看相对音高、能量、意群节奏和实验性音素对照。原文与转写局部不同时，分别显示两种假设，不据此判错。没有辅助文本时，期望读音来自转写。参见[独立评测](docs/acceptance.zh-CN.md#语音证据评测)。

新版示范会单列同词、同音素序列的模型差值，标明示范也出现的解码分歧。差值不是发音分数。选中有可复核音素差异的单词后，可在详情底部用**听后确认**记录自己的听感，或选「未标注 / 撤销」再确认。反馈仅存在本机历史库，不写入报告，不参与评分；删除记录或相关证据改变时失效。详见[音素级开发实验](docs/acceptance.zh-CN.md#音素级开发实验)。

## 许可

GPL-3.0-or-later。依赖和数据保留各自许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。Python 包未发布至 PyPI。贡献和安全报告分别见[贡献指南](CONTRIBUTING.zh-CN.md)和 [SECURITY.md](SECURITY.md)。
