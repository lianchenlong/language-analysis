# Acceptance and support status

Target matrix: CPython 3.12, Windows 10/11 x64; macOS 14+ Apple Silicon.
A user has confirmed macOS startup and layout parity with Windows. Dictionary
preparation failed on that machine; the gzip-length fix has been verified locally
and needs a Mac retry. Recording permissions, full inference and the remaining
device checks below are still pending. CI configuration is not execution evidence.
CI uses Windows Server 2022 and macOS 15 ARM64; it does not prove the Windows
10/11 or minimum macOS 14 device matrix. Runner labels follow the
[official image matrix](https://github.com/actions/runner-images).

## Automated checks

Run from a clean checkout with no models, private output or history:

```sh
uv sync --locked --extra desktop
uv run --extra desktop python -m pytest
uv run --extra desktop python scripts/public_release.py
```

Install the built wheel in a new environment using the exported dependency pins.
Change to a directory outside the source tree and run `python -m ptecoach doctor`
and the absolute path to `scripts/public_acceptance.py --home <PTECoachAcceptance> --gui`.
Set `QT_QPA_PLATFORM=offscreen` for non-interactive checks.
The smoke check never activates a microphone.

For full inference, use a newly written synthetic reference:

```sh
ptecoach resources prepare --with-voice --home /absolute/PTECoachFullAcceptance
python examples/make_reference.py --home /absolute/PTECoachFullAcceptance
python scripts/public_acceptance.py --home /absolute/PTECoachFullAcceptance --models /absolute/PTECoachFullAcceptance/models --audio /absolute/PTECoachFullAcceptance/example.wav --gui
```

The script checks that the API leaves any existing history unchanged, then compares worker and
CLI semantics, checks original audio hash, report exports and desktop modes.
The API run blocks Python sockets, which is not an OS firewall proof. Synthetic
speech tests pipeline functionality, not human accent or pronunciation accuracy.

## Physical Windows and Mac checks

Record OS, CPU, memory, Python version, package lock identity and model hashes.
Verify fresh uv installation and independently the venv + pip instructions.

1. Start GUI, verify first-run resource guidance, explicitly prepare resources.
2. Import the public synthetic recording and a locally chosen real recording;
   verify analysis, all graph modes, selection without zoom changes, A/B playback,
   exact segment ends, pause/loop and report export.
3. Click record: test grant, denial, reauthorization, missing device and preferred
   device format. Listen to the saved audio; verify no capture before the click.
4. Cancel inference and close a busy window; verify no residual model process.
5. Reopen history, check original audio preservation and safe deletion boundaries.
6. Disable networking at the OS level and repeat local analysis.

On Mac, use `ptecoach mac-app --open` for recording. Verify
`~/Applications/PTECoach.app` requests access only after Start recording, appears
in microphone privacy settings, and handles denial and reauthorization. Verify
the compiler-error path and recreate the app after moving its Python environment.
The native development host has a local ad-hoc signature, not notarization.

Check both interface languages at all three window sizes. Switching must retain
draft text, selected words, zoom and analysis data. User text and dictionary
definitions must remain unchanged. Confirm built artifacts include both catalogs.

Record full-ten-minute inference separately from short-sample acceptance. Do not
claim accuracy, learning improvement or universal performance from these checks.
