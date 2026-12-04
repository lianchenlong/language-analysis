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
