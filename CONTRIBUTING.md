# Contributing

[中文](CONTRIBUTING.zh-CN.md)

Use Python 3.12 and `uv sync --locked --extra desktop`. Run `python -m pytest`
inside the environment. Keep changes focused; do not change acoustic thresholds,
model revisions or result meaning as an incidental refactor.

Preserve original audio and ASR, schema-v4 unknown values, historical reading,
selection/view separation, and the distinction between display alignment and
measurements. New language judgments require evidence and documented limits.

Add focused tests to the existing suite. Tests must run without private files,
network or large models unless explicitly marked integration. Full inference and
microphone checks are documented separately. Do not include personal recordings,
history databases, logs, model weights or local paths in contributions.

Describe the problem, observable behavior, checks actually run and remaining
platform gaps. Update CHANGELOG.md for public changes. Contributions are provided
under GPL-3.0-or-later; preserve attribution and third-party licenses. No CLA is
currently required. Source and non-sensitive bug reports are hosted at
[lianchenlong/language-analysis](https://github.com/lianchenlong/language-analysis).
For vulnerabilities, follow SECURITY.md rather than opening a public issue.
