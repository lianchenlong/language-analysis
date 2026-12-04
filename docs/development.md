# API and development

## Installation

The quick start uses uv. For venv/pip, create an environment with Python 3.12:

```sh
python3.12 -m venv .venv
```

On Windows, use `py -3.12 -m venv .venv` instead. Then run:

| Platform | Python executable |
| --- | --- |
| Windows | `.venv\Scripts\python.exe` |
| macOS | `.venv/bin/python` |

```sh
<python> -m pip install -r requirements-lock.txt
<python> -m pip install --no-deps -e .
<python> -m ptecoach resources prepare --with-voice
<python> -m ptecoach gui
```

Replace `<python>` with the executable above. Packages are installed from the
shared lock; `desktop` is optional when using uv. Use a native ARM64 Python on Mac.

## API

```python
from ptecoach import AnalysisConfig, resource_status, prepare_resources, analyze, export_report

config = AnalysisConfig(data_dir="/absolute/data", models_dir="/absolute/models", device="cpu")
print(resource_status(config=config, with_voice=True))
# Explicit network/disk operation:
prepare_resources(config=config, with_voice=True, progress=lambda stage, detail, fraction: print(stage, detail))
result = analyze("example.wav", reference="", config=config)
export_report(result, "example.json")
```

`device` accepts `cpu` (default) and `auto` (CUDA when available, otherwise CPU).
Configuration is scoped to the call and does not rewrite environment variables.
Do not execute concurrent model inference in threads: Torch/eSpeak have process
state. Use separate processes with separate writable homes and pre-provisioned
read-only model files. Preparation must not run concurrently against the same
resource directory.

Paths: explicit configuration > environment variables > platform defaults.
Importing the package performs no provisioning or heavyweight imports. Status
is read-only. Analysis preflights all resources, raises an actionable error when
required resources are absent, copies audio into `runs/<id>`, and returns a JSON
serializable schema-v4 dictionary. It does not save a history row. Runtime partial
analysis retains `status`, `limitations`, null measurements and capability flags;
callers must inspect these before treating the result as complete.

`progress(stage, detail, fraction)` has an optional fraction from 0 to 1.
The schema is additive within v4; source/ASR preservation, unknown-value semantics,
and measurement versus display mapping remain contracts. Absolute paths in
historical records are local references; cross-machine history migration is not
implemented. Public API breaking changes require a release note.

## CLI

`python -m ptecoach` and the installed `ptecoach` command are equivalent.
Use `--home`, `--models` and `--device` after the final subcommand.

```sh
ptecoach doctor
ptecoach resources status --full --with-voice
ptecoach resources prepare --with-voice
ptecoach analyze recording.wav --reference "Your text." --output result.html
ptecoach gui
```

Exit codes: 0 success, 1 execution/input failure, 2 incomplete analysis/resources or
unsupported diagnostic target, 130 interrupted. Progress/errors go to stderr;
resource/doctor JSON goes to stdout. Output reports are written to `--output`.
The private worker uses JSON lines; it is not a public API.

## Offline resource pack

After preparation, copy the **models directory**, including:

```text
whisper/       aligner/       phoneme/       vad/
syntax/en_core_web_sm-3.8.0-py3-none-any.whl
lexicon/ecdict.csv
lexicon/cmudict.dict
lexicon/ECDICT-LICENSE.txt
lexicon/CMUDICT-LICENSE.txt
neural_voice/kokoro-v1.0.onnx   # with --with-voice
neural_voice/voices-v1.0.bin
```

Each model directory must contain its pinned configuration/tokenizer and weights.
Import with `ptecoach resources prepare --from /path/to/pack --with-voice`.
Only expected files are copied, checksums are checked, and the dictionary is
rebuilt under the target user's data directory. Do not distribute personal runs.

## Dictionary download recovery

If `cmudict.dict` reports an incomplete download, update the code and retry
resource preparation. The downloader now distinguishes compressed HTTP lengths
from decoded file sizes. A complete `.part` file with the expected SHA-256 is
reused without downloading again. Existing verified models are not removed.

## Interface language

Choose **More → Interface language**, or start with `ptecoach gui --language en`
or `--language zh-CN`. Selection is saved in the data directory's
`preferences.json`; `PTECOACH_LANGUAGE` and the CLI option override it.
The first launch follows the system locale (Chinese or English).
Switching stops playback and retains drafts, selection, zoom and the current
record. It is disabled while a task is running. Application text and HTML
reports follow the interface language; transcripts and dictionary content do not.
JSON exports retain the analysis schema and original stored values.

## Mac recording

Qt requires microphone usage information in the process's main app bundle.
A shell script that executes Python does not reliably provide that identity.
`ptecoach mac-app --open` creates a native host at `~/Applications/PTECoach.app`,
loads the current Python runtime in that process, and adds a fixed bundle ID and
`NSMicrophoneUsageDescription`. A local ad-hoc signature is applied; this is not a
notarized standalone installer.

Install Xcode Command Line Tools with `xcode-select --install` if required.
The app depends on the current virtual environment and checkout; recreate it
after moving either. Creating the app does not request access. Open it, click
Record audio, then Start recording to request permission. If previously denied,
use **Open microphone settings** and enable PTECoach.
If no entry appears from this native app, report the OS version and launch logs;
do not modify the shared Python installation or reset the entire privacy database.
The native host still requires a real Mac recording/permission check.

## CPU / CUDA

The uv lock pins CPU Torch on Windows and native Torch on Mac. Optional Windows
CUDA 12.8 setup, after installation:

```powershell
.venv\Scripts\python.exe -m pip install --force-reinstall --no-deps torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
.venv\Scripts\python.exe -m ptecoach analyze recording.wav --device auto --output result.json
```

Use a separate environment for this override; `uv sync` restores the default
CPU lock. CUDA requires compatible NVIDIA hardware/drivers; no Mac GPU path is
implemented.

## Reproduction and releases

Run `python -m pytest`. Tests replay public syntax annotations; they do not claim
to validate the real syntax model. Full model acceptance uses
`scripts/public_acceptance.py` and the manual steps in acceptance.md.

After dependency edits:

```sh
uv lock
uv run python scripts/public_export_requirements.py
uv run python scripts/public_release.py
```

The pip export replaces Windows Torch with its lock-recorded official wheel URL
and hash, avoiding a global PyTorch extra index. The release script builds,
audits and extracts the allowlisted sdist into `output/opensource-0.14.0/source`.
Private project records, models, dictionary binaries, logs, prior runtimes and
personal audio are excluded. Nothing is uploaded.
