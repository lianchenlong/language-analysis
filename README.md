# PTECoach

Local, evidence-first English speech analysis: a Python library, CLI, and optional desktop workbench.

[简体中文](README.zh-CN.md) · [API and development](docs/development.md) · [Acceptance](docs/acceptance.md)

Inspect original audio, transcription, word timing, pitch, energy and spectra. The desktop supports word selection, A/B listening, offline neural reference speech and phrase practice. Review cues are **not validated pronunciation diagnoses or PTE scores**.

Version 0.13.0 is a local open-source release candidate. Targets: **Python 3.12, Windows 10/11 x64 and macOS 14+ Apple Silicon**. Real Mac installation, microphone permission and full inference acceptance are still pending. Intel Macs, Linux, hosted services and standalone installers are outside this release.

## Quick start from source

Install Python 3.12 and uv, download the source and enter its directory. Use native ARM64 Python on Mac.

```sh
git clone https://github.com/lianchenlong/language-analysis.git
cd language-analysis
uv sync --locked --extra desktop
uv run --locked --extra desktop ptecoach doctor
uv run --locked --extra desktop ptecoach gui
```

Opening the GUI does not mean inference resources are installed. Explicitly prepare them in the GUI or run:

```sh
uv run --locked --extra desktop ptecoach resources prepare --with-voice
```

The first preparation downloads several GB: fixed Whisper large-v3, alignment, phoneme and syntax models, dictionary sources, and optionally approximately 354 MB of neural reference speech. The dictionary is rebuilt locally from pinned sources. Preparation displays progress, checks SHA-256 and can be retried after interruptions. Installing code does not download models. Local file inference runs offline after preparation.

For library-only use, omit `--extra desktop`; Qt and neural speech are optional.

## Standard venv + pip alternative

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m ptecoach gui
```

Mac:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install --no-deps -e .
.venv/bin/python -m ptecoach gui
```

The pip pins are generated from uv.lock and include desktop/development dependencies. The Windows CPU Torch wheel has a direct official URL; other packages stay on PyPI. Source repository: [lianchenlong/language-analysis](https://github.com/lianchenlong/language-analysis). The Python package has not been published to PyPI; install from source.

## Analyze audio

```sh
uv run --extra desktop ptecoach resources status
uv run --extra desktop ptecoach analyze recording.wav --output result.json
```

```python
from ptecoach import AnalysisConfig, analyze, export_report

result = analyze("recording.wav", config=AnalysisConfig(device="cpu"))
export_report(result, "result.html")
```

Only `AnalysisConfig`, `analyze`, `resource_status`, `prepare_resources`, `export_report` and `__version__` are public API. Results retain schema v4 and null for unavailable evidence. Library analysis writes managed audio copies, but does not save history. Internal modules are not stable APIs.

## Privacy and limits

- Data: `%LOCALAPPDATA%/PTECoach` on Windows; `~/Library/Application Support/PTECoach` on Mac. Explicit configuration overrides `PTECOACH_HOME` / `PTECOACH_MODELS`, then platform defaults.
- Original files are copied, not edited. URL inputs explicitly access the supplied address. Network access is used for explicit resource preparation and opening external documentation; local model inference does not upload audio.
- PCM WAV / MP3, 100 MB and ten minutes per import; recording up to 120 seconds and phrase practice up to 60 seconds. The microphone starts only after a user click.
- New reference speech uses Kokoro or imported audio. Windows system-voice generation was removed; existing recorded references remain readable. Synthetic speech is not a uniquely correct teacher reference.
- CPU is the library default. Mac GPU acceleration is not included. Windows CUDA is an optional documented setup.

## Checks and license

```sh
uv run --extra desktop python -m pytest
uv run --extra desktop python scripts/public_release.py
```

Unit tests use public constructed fixtures and a small licensed dictionary subset, without private recordings, network or large models. Full inference and physical microphone acceptance are separate checks.

Project source: **GPL-3.0-or-later**, see LICENSE. Dependencies, model weights and dictionaries keep their own licenses; see THIRD_PARTY_NOTICES.md. This project has no Pearson certification or calibrated scoring claims.
