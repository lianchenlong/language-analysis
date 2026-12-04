# PTECoach：本地英语语音分析库与桌面工作台

[English](README.md) · [开发与 API](docs/development.zh-CN.md) · [验收与支持矩阵](docs/acceptance.zh-CN.md)

通过原音、转写、逐词时间、音高、能量与频谱观察英语语流，支持选词回听、同文本示范和短语复录。它不提供 PTE 估分；重音、弱读、停顿提示是待回听线索，不是经教师标注验证的错误分类器。

0.13.0 是本地开源候选版本。目标平台：Windows 10/11 x64、macOS 14+ Apple Silicon；Python 3.12。Mac 尚待真实机器完整验收，不能将 CI 配置或依赖解析视为已通过。Intel Mac、Linux、服务器部署及独立安装包不在本轮支持范围。

## 从源码启动

先安装 Python 3.12、uv，下载代码并进入项目目录。使用原生 ARM64 Python 运行 Mac 版，避免 Rosetta。

```sh
git clone https://github.com/lianchenlong/language-analysis.git
cd language-analysis
uv sync --locked --extra desktop
uv run --locked --extra desktop ptecoach doctor
uv run --locked --extra desktop ptecoach gui
```

界面打开不等于资源已准备。点击「更多 → 维护与模型」明确准备资源，或执行：

```sh
uv run --locked --extra desktop ptecoach resources prepare --with-voice
```

首次下载需数 GB 存储与网络；包含 Whisper large-v3、对齐、音素、句法、词典，以及可选约 354 MB 神经示范。词典从固定上游数据在本机重建。过程显示进度、校验固定 SHA-256，并支持中断后重试。仅代码安装不下载模型；没有隐式降级到小模型。资源准备完成后，本地文件分析不需要网络。

若只需要分析库，可省略 `--extra desktop`，不安装 Qt 和神经示范依赖。

## 标准 venv＋pip 备用流程

Windows PowerShell：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m ptecoach gui
```

Mac：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m ptecoach gui
```

锁定的 pip 列表从 uv.lock 生成；Windows CPU Torch 使用官方 wheel 直链，避免给所有依赖添加额外索引。源码库名尚未注册或上传 PyPI；这里使用本地安装，不声称可直接从 PyPI 安装。

## 命令行与 Python

```sh
uv run --extra desktop ptecoach resources status
uv run --extra desktop ptecoach analyze recording.wav --output result.json
```

```python
from ptecoach import AnalysisConfig, analyze, export_report

result = analyze("recording.wav", config=AnalysisConfig(device="cpu"))
export_report(result, "result.html")
```

公共 API 仅包括 `AnalysisConfig`、`analyze`、`resource_status`、`prepare_resources`、`export_report`、`__version__`。结果使用版本化 schema v4；未知值保留 null，分析不会自动保存到历史库。详细错误、目录与部分成功语义见开发文档。

## 数据与边界

- 默认数据目录：Windows `%LOCALAPPDATA%/PTECoach`；Mac `~/Library/Application Support/PTECoach`。显式 API/命令参数优先于 `PTECOACH_HOME`、`PTECOACH_MODELS`，再使用平台默认目录。
- 文件分析复制原音后处理，不改用户原件；URL 输入会显式请求该地址。网络还用于明确的资源准备和手动打开外部文档。模型本地推理不上传录音。
- 现有 WAV/MP3、100 MB/10 分钟、录音 120 秒/复录 60 秒限制保留。只在点击开始后启用麦克风。
- 新示范使用 Kokoro 或导入真人录音，旧 Windows 系统语音入口已移除；旧示范记录仍可播放。合成声音不等于教师验证的标准答案。
- CPU 是库默认后端。Mac GPU 加速不在本轮；Windows CUDA 是可选高级配置，见开发文档。

## 测试与许可

```sh
uv run --extra desktop python -m pytest
uv run --extra desktop python scripts/public_release.py
```

普通测试使用公开合成夹具和小型词典子集，不需要个人录音、模型下载或网络；完整推理与麦克风验收分开进行。

项目源码采用 **GPL-3.0-or-later**，详见 LICENSE。依赖、模型和词典遵循各自许可，详见 THIRD_PARTY_NOTICES.md。不存在 Pearson 认证或准确评分承诺。
