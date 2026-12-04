# 开发与接口

## 安装

快速开始使用 uv。采用 venv/pip 时，先创建 Python 3.12 环境：

```sh
python3.12 -m venv .venv
```

Windows 改用 `py -3.12 -m venv .venv`。随后使用下列解释器执行：

| 系统 | 解释器 |
| --- | --- |
| Windows | `.venv\Scripts\python.exe` |
| macOS | `.venv/bin/python` |

```sh
<python> -m pip install -r requirements-lock.txt
<python> -m pip install --no-deps -e .
<python> -m ptecoach resources prepare --with-voice
<python> -m ptecoach gui
```

将 `<python>` 替换为表中路径。Mac 使用原生 ARM64 Python。pip 依赖列表来自
同一份 uv 锁；使用 uv 时可省略桌面依赖。

## API

公共 API：`AnalysisConfig`、`analyze`、`resource_status`、`prepare_resources`、
`export_report`、`__version__`；其他模块属于内部实现。

```python
from ptecoach import AnalysisConfig, prepare_resources, analyze, export_report

config = AnalysisConfig(data_dir="/absolute/data", models_dir="/absolute/models", device="cpu")
prepare_resources(config=config, with_voice=True)  # 明确的联网/磁盘操作
result = analyze("example.wav", reference="", config=config)
export_report(result, "example.json")
```

配置优先级：显式参数 > `PTECOACH_HOME` / `PTECOACH_MODELS` > 系统默认。
库默认 CPU；`auto` 在可用时使用 CUDA，否则 CPU。配置按调用隔离，不重写环境变量。
Torch/eSpeak 有进程状态，不承诺线程并行安全；并行推理使用独立进程及各自可写目录。
不要同时向同一目录准备资源。

包导入不加载模型、不建目录；状态检查只读。完整分析缺资源时预检查报错。
分析复制音频到 `runs/<id>`，不写历史数据库。schema v4 保留原音、原始识别、
null 未知值与诊断/显示分离合同。运行阶段的部分失败保留在 `status`、
`limitations`、能力标记中，调用方应检查，不能只因函数返回就当完整成功。
历史中的绝对路径是本机引用，本轮没有实现跨机器历史迁移。

`progress(stage, detail, fraction)` 的 fraction 为 0–1 或 None。
公开 API 破坏性变更需要发布说明；schema v4 的扩展应兼容现有读取方。

## 命令行

`python -m ptecoach` 与安装后的 `ptecoach` 等价。
`--home`、`--models`、`--device` 放在最后一级子命令之后。

```sh
ptecoach doctor
ptecoach resources status --full --with-voice
ptecoach resources prepare --with-voice
ptecoach analyze recording.wav --reference "Your text." --output result.html
ptecoach gui
```

退出码：0 成功，1 执行/输入错误，2 分析不完整、资源未齐或不支持的诊断目标，
130 中断。进度和错误写 stderr；状态/诊断 JSON 写 stdout，报告写指定文件。
内部 worker 的 JSON 行协议不是公共 API。

## 离线资源包

准备完成后复制 models 目录，不复制个人 runs。必须包含各固定模型目录
`whisper`、`aligner`、`phoneme`、`vad` 的配置与权重；
`syntax/en_core_web_sm-3.8.0-py3-none-any.whl`；
`lexicon` 下的 `ecdict.csv`、`cmudict.dict` 和两个原许可文件。
使用 `--with-voice` 时还需 `neural_voice` 的 ONNX 与声音文件。

```sh
ptecoach resources prepare --from /path/to/pack --with-voice
```

导入逐文件校验，在目标数据目录重建词典。完整目录示例见英文开发文档。

## CUDA 与依赖维护

Windows 默认 CPU，Mac 默认原生 CPU 路线。可在独立环境中安装 Torch 2.9.1
官方 cu128 wheel，再使用 `--device auto`；具体命令见英文文档。
`uv sync` 会恢复锁定 CPU 环境；Mac GPU 不在本轮。

普通 `python -m pytest` 无需大模型或个人音频；句法单元测试使用公开注释快照，
不冒充真实模型推理。完整推理、物理录音单列验收。

更新依赖后依次执行 `uv lock`、
`uv run python scripts/public_export_requirements.py`、
`uv run python scripts/public_release.py`。pip 列表自动取自同一锁。
发布脚本使用白名单构建、检查并导出干净源码；不上传。个人进度记录仍保留本地，
不进入公开产物。

## 词典下载恢复

若 `cmudict.dict` 提示下载不完整，更新代码后重新准备资源。下载器已区分 HTTP
压缩长度与解压后的文件大小；已完整下载且 SHA-256 正确的 `.part` 文件会直接复用。
不需要删除已校验的模型。

## 界面语言

在“更多 → 界面语言”中切换，或使用 `ptecoach gui --language en`、
`--language zh-CN`。选择保存在数据目录的 `preferences.json`；
`PTECOACH_LANGUAGE` 和命令行参数可覆盖。首次启动按系统语言选择中文或英文。
切换会停止播放，保留草稿、选区、缩放和当前记录；任务运行期间不可切换。
HTML 报告跟随界面语言，转写和词典内容不翻译，JSON 保留原始分析字段。

## Mac 录音

Qt 需要主应用进程提供麦克风用途声明。shell 脚本转交 Python 后，系统不一定能识别
PTECoach，因此可能直接拒绝且不显示权限条目。

`ptecoach mac-app --open` 会生成 `~/Applications/PTECoach.app`：原生启动器在自身
进程内加载当前 Python，提供固定应用标识和 `NSMicrophoneUsageDescription`，
并执行本地临时签名。它不是公证后的独立安装包。

缺少编译工具时运行 `xcode-select --install`。启动器依赖当前虚拟环境和代码目录，
移动后应重新生成。生成应用不会申请权限；从该应用点击“直接录音 → 开始录音”时才申请。
若此前已拒绝，可点击“打开麦克风设置”启用 PTECoach。
若从原生应用仍无权限条目，请提供系统版本和启动日志；不要修改公共 Python 安装，
也不要清空系统隐私权限库。该启动器仍需 Mac 真机录音和权限验证。
