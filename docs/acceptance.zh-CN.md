# 验收与平台支持

目标：Python 3.12、Windows 10/11 x64、macOS 14+ Apple Silicon。
**Mac 真机安装、录音权限与完整推理待验收**；CI 配置不是执行证据。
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

Mac 先用原生 Python 启动。若无法正常请求录音权限，运行
`python scripts/public_mac_launcher.py`，打开用户 Applications 下的开发启动壳。
该壳含麦克风用途声明，未签名公证；权限归属仍需真机验证。

所有未完成项如实保留，不据合成交互夹具声称学习改善或错误分类有效。
