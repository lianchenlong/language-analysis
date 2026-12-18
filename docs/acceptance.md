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

## Speech evidence audit

Use the separately obtained [SpeechOcean762](https://www.openslr.org/101/) corpus (Zhang et al., 2021, CC BY 4.0) and local models. No corpus files are redistributed. The offline audit writes a new JSONL file, not practice history.

```sh
python scripts/public_speech_audit.py adults.jsonl --corpus /path/to/speechocean762 --speakers 6 --utterances 2
python scripts/public_speech_audit.py adults.jsonl --precision 0.90
python scripts/public_speech_audit.py fresh.jsonl --corpus /path/to/speechocean762 --exclude adults.jsonl --speakers 12 --review-dir measurements
```

Repeat `--exclude` for all previous JSONL batches. The collector excludes prior speakers and rejects repeated WAV digests. New files include the expected record count so a stopped run cannot pass merely because it ended on a complete pair. Older files lack this count. `--review-dir` stores known-text timing and phrasing for the analyst only. Without a matching `speech_reference` only manual boundaries can be evaluated.

`test_speaker_bootstrap` reports paired percentile intervals for the fixed weighted and legacy rules and their differences. The 2,000 draws (seed 762) sample entire test speakers with replacement. Intervals are withheld for fewer than two speakers or fewer than 95% defined draws. They do not select thresholds. For independent reviews, `paired_at_defaults` compares primary-only and dual cues on the same adjudicated occurrences with a second reference.

New records separate text mismatch, unmapped occurrences, missing word clocks and missing phone paths. If character CTC rejects an entire known reading, independent phone CTC may recover experimental `whole` hypotheses (one segment, speech detected, at most 12 seconds and 24 words). This never supplies reliable word timing, stress evidence, playback bounds or diagnoses. An optional prompt alone does not bypass mismatch checks.

The three original rules exclude recovered words. `recovered` adds only these hypotheses to the weighted rule. `supported` also takes the minimum distance across US/UK references and core/extended decodes, abstaining for missing decodes and tone digits. `legacy_intersection` tests an extra consistency check on old ASR candidates. These are offline comparisons, not deployed alerts. Coverage is not accuracy.

The script splits adult training speakers into train/dev and holds out official test speakers, excluding the previous pilot. It runs known-text CTC and ASR separately. A minimum human phone score below 1.0 is a **word-level proxy**, not a label for a specific edit. `legacy` replays the prior rule on current evidence, not an earlier checkout. `weighted` uses feature distance; `margin` uses the negative minimum log margin. Abstentions count as no alert. Selection requires the development Wilson lower bound and at least three speakers with alerts; the bound ignores speaker clustering. `null` means no selected rule. No threshold is deployed.

Optional `--reviews reviews.jsonl`: independently adjudicate audio without viewing model cues. Include negative examples. Supply one record per export with disjoint `train`, `dev`, `test` speakers. Use the export's `recording_fingerprint`, exact word text, zero-based indices, manual bounds in seconds and optional booleans for excessive duration and inappropriate following pause. Missing labels are `null`. JSON exports must be under the review directory. Example:

```json
{"result":"a.json","fingerprint":"...","speaker":"s1","fold":"dev","labels":[{"index":0,"word":"We","bounds":[0.14,0.42],"reference_duration":false,"reference_pause":null}]}
```

## Phone-level development experiments

Use local [SpeechOcean762](https://www.openslr.org/101/) (Zhang et al., CC BY 4.0), matching [detailed annotations](https://github.com/jimbozhang/speechocean762/blob/main/resource/scores.json) and [LibriSpeech dev-clean](https://www.openslr.org/12/) (Panayotov et al., CC BY 4.0). The latter is a read-speech comparison, not a verified error-free native reference. Prepare application resources first. Keep generated caches and audio outside version control.

```sh
python scripts/public_phone_cache.py ocean /data/speechocean762 output/phones --scores /data/scores.json --asr
python scripts/public_phone_cache.py libri /data/LibriSpeech/dev-clean output/phones --limit 4 --asr
python scripts/public_phone_cache.py kokoro-af_heart /data/speechocean762 output/phones --cpu
python scripts/public_phone_experiment.py output/phones output/experiment --voice kokoro-af_heart
python scripts/public_phone_e1.py output/phones output/e1
python scripts/public_phone_review.py output/experiment/acoustic.jsonl /data/speechocean762 output/phone-review
python scripts/public_phone_review.py output/phone-review/manifest.json --feedback phone-reviews.json
```

Cache extraction uses known text and optional exact-occurrence Whisper probabilities. Mapping failures abstain for the whole word; insertions occupy gaps. `--split test` writes a frozen cache excluded from fitting and review. Previously inspected speakers cannot constitute new holdout evidence. Use fresh experiment and review directories. For fitting only, install compatible SciPy, scikit-learn and threadpoolctl in an isolated environment (tested with NumPy 2.2.6, SciPy 1.15.3, scikit-learn 1.7.2 and threadpoolctl 3.6.0).

Five speaker-grouped folds provide out-of-fold logits for sigmoid calibration. Report performance on separate development speakers, both with and without reference features. Scores below 1 are proxy positives, not evidence of a particular substitution. Categories overlap and are disabled regardless of development results. No test threshold search. Review cases separate classifier false positives from raw decoder discrepancies; HTML contains audio.

The offline repetition audit uses the first eligible occurrence per recording per expected phone, a control-rate Beta prior of strength 10 and at least three recordings with the same edit. A posterior above 95% measures repeated decoder divergence, not user error. Top-three support requires explicit corresponding annotations on two separate recordings. No automatic grouping of personal recordings or diagnosis.

### E1: weak word boundaries and low-score detection

E1 uses only Ocean train/dev caches, Libri controls and the local lexicon. A reproduces the real-control model. B relaxes only clock exclusion and uses raw CTC confidence, whole-utterance fallback, alignment method and score. Both share five training speaker folds, regularization and calibration method. Human scores `<1` are primary; `<2` tests sensitivity. No new audio inference, playback changes or diagnosis.

`report.json` covers both full and mapped development populations. Abstentions cannot trigger alerts and count as misses. AP ranks them last at zero; a second AP omits their final contribution. Clock-stratified AUC includes scored-only, zero-ranked and best possible zero-ranked results. `envelope_*` maximizes recall at a precision floor on development data, not a deployment threshold. `train_locked_*` selects thresholds only on training out-of-fold scores. Paired intervals use 2,000 development-speaker resamples with fixed fitted models. `dev-scores.jsonl` uses `null` for abstentions. Within-word ranking does not verify timestamps or specific edits.
