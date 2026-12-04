# Changelog

## 0.14.0 — local candidate

- Fixed incomplete-download errors caused by gzip response lengths.
- Reuse checksum-verified partial downloads and restart invalid range requests.
- Shortened the README and clarified installation and dictionary recovery.
- Added Chinese/English interface switching and localized analysis views.
- Added a native Mac app host with microphone usage information and permission diagnostics.
- macOS startup and layout confirmed by a user; dictionary retry and full device checks remain pending.

## 0.13.0 — local open-source release candidate

- Added an installable Python package, minimal public API and CLI.
- Added per-call paths, explicit unified resource provisioning and offline import.
- Separated desktop dependencies; kept schema v4 and existing analysis models.
- Added portable public fixtures, dependency lock, CI configuration and bilingual docs.
- Removed Windows system-voice generation; historical reference audio remains readable.
- Added audited wheel/sdist/source export and GitHub source repository metadata.
- PyPI publication and standalone desktop installers are not included.
- Mac real-device and microphone acceptance remain pending.
