# PTECoach

Local English speech analysis with a Python API, CLI and desktop interface.

[简体中文](README.zh-CN.md) · [Development](docs/development.md) · [Acceptance](docs/acceptance.md)

Analyze transcription, word timing, pitch, energy and spectra. Select words to replay audio, compare a reference recording, or record a phrase again. Review cues are not validated pronunciation diagnoses or PTE scores.

## Requirements

- Python 3.12.
- Windows 10/11 x64 or macOS 14+ Apple Silicon. Mac startup and layout have been confirmed by a user; full device acceptance remains incomplete.
- Several GB of free space for models. CPU is the default; NVIDIA CUDA is optional on Windows.

## Install and run

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```sh
git clone https://github.com/lianchenlong/language-analysis.git
cd language-analysis
uv sync --locked --extra desktop
uv run --extra desktop ptecoach resources prepare --with-voice
uv run --extra desktop ptecoach gui
```

Switch between English and 简体中文 under **More → Interface language**. The
choice is saved; transcripts, dictionary entries and measurements are unchanged.

On Mac, recording requires an application identity and microphone usage
declaration. If access is denied without a system settings entry, close the
window and run:

```sh
uv run --extra desktop ptecoach mac-app --open
```

This builds `~/Applications/PTECoach.app` using Xcode Command Line Tools and the
current Python environment. Record from that app and allow the system prompt.
If the compiler is missing, run `xcode-select --install` first. See
[Mac recording](docs/development.md#mac-recording) for details.

Resource preparation downloads fixed model versions and builds the dictionary. It shows progress and checks SHA-256. Retry the same command after a download error; verified files are reused. Installing the code alone does not download models.

Use `uv sync --locked` for the library without desktop dependencies. The [development guide](docs/development.md) includes venv/pip installation, offline resource packs and CUDA setup.

## API and CLI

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

Analysis returns a schema-v4 result. Check `status`, `limitations` and capability flags before treating it as complete. Library calls do not save history automatically.

## Data and limits

Local model inference does not upload audio. Network access is used for explicit resource preparation, supplied audio URLs and external documentation. Original audio is copied, not edited. The microphone starts only after a user click.

Data is stored in `%LOCALAPPDATA%/PTECoach` on Windows and `~/Library/Application Support/PTECoach` on Mac. Override with `PTECOACH_HOME` and `PTECOACH_MODELS`, or explicit API/CLI configuration.

Imports support PCM WAV and MP3, up to 100 MB and ten minutes. Recording limits are 120 seconds for a recording and 60 seconds for phrase practice. Reference speech uses Kokoro or imported audio; synthetic speech is not a teacher-verified standard.

Check the transcript before generating a reference. Choose one of 28 English voices and optionally cross-check duration and pause cues against a second accent. Plots and clips use the primary voice. Generated speech aligns directly to known words and sample-bounded segments; imported speech still uses ASR. Regenerate older references to use the new anchors.

Detailed selection evidence and HTML reports show relative pitch, energy, phrase rhythm and experimental phone comparisons. Local substitutions can show both readings; without a supplied text, the expected phones come from ASR. These are not automatic diagnoses. See [evaluation](docs/acceptance.md#speech-evidence-audit).

New references show model margin differences for identical phone sequences and flag edits shared with the reference. These are not scores. In single-word details, use **Save listening feedback** to note a perceived difference or clear a response. Feedback stays in the local history database, outside exported reports and scoring, and is invalidated on record deletion or evidence changes. See [phone experiments](docs/acceptance.md#phone-level-development-experiments).

## License

GPL-3.0-or-later. Dependencies and data retain their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The package is not published to PyPI. See [CONTRIBUTING.md](CONTRIBUTING.md) for contributions and [SECURITY.md](SECURITY.md) for security reports.
