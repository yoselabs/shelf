# Changelog

## 0.12.0

- `Transcript.to_agent_text(minute=60)`: a four-key header, then `[MM:SS] S1: text` lines; a speaker's words join into one line, cut at a speaker change or each clock minute. Opt-in: `any-stt text FILE --agent` and `any-stt transcribe AUDIO --agent` (prints the text instead of the JSON's path). The stored JSON and `to_markdown()` are unchanged.

## 0.11.0 (breaking)

- **Renamed**: the package, module (`any_stt`), command (`any-stt`), lease pools and state folder (`any-stt-*`, `~/.local/state/any-stt`), environment variables (`ANY_STT_*`) and the stored file name (`<stem>.stt.json`, drain default `stt.json`). Existing files need renaming (`for f in **/*.speech.json; do mv $f ${f%.speech.json}.stt.json; done`) or they are transcribed again.
- **Text to speech moved to [any-tts](../any-tts/README.md)**: `Synthesizer`, `Reference`, `Clip`, `FishDrama3`, `take`, `heard`, `FakeSynthesizer` are no longer here, and neither are `Slots.synthesize` and `Speech.synthesis_slot()` (any-tts owns its own slot). `WhisperMlx` moved with them (its only job is checking a take); the `tts` extra is gone. A transcription-only install imports without numpy.
- Public for any-tts: `adapters.mlx_memory` (the MLX cache cap) and `speech.TOTAL_POOL` / `speech.MAX_SLOTS`.
- `transcribe --diarize` prints one stderr line when the diarizer failed (`diarizer failed: 5.10 GB used, budget 4.00 GB; rerun with --budget-gb 7`); the transcript is still written and the exit code stays 0.
- `--diarize-threshold` passes FluidAudio's `--threshold` (speaker activity threshold, default 0.5) to the diarizer and is part of the diarizer's identity. The model has 8 speaker slots and no speaker-count option. On a 30 min cut, thresholds 0.3, 0.5 and 0.7 all gave 8 labels and only moved minutes between them, so it is a weak lever.
- `text` front matter gains `speaker_talk` (minutes and words per label). Stored JSON v2 is unchanged.
- The default `--budget-gb` is 8 (was 4): the diarizer needs over 5.1 GB for 3 h of audio, so 4 killed it silently. Measured peak (M3 Max): 0.83 GB at 30 min, 1.64 GB at 1 h, over 5.1 GB at 3 h 9 min.
- Every flag has a help sentence with its default and effect.

## 0.10.0

- **Text to speech, added beside transcription; no existing port, signature or stored byte changes.** `Synthesizer` (`synthesize(text, ref, *, seed) -> Clip`), `Reference(audio, transcript)` and `Clip(samples, sample_rate, peak_memory_gb)` in `any_stt` (numpy only under `TYPE_CHECKING`; the core import needs none).
- `adapters.FishDrama3` (mlx-audio, `mlx-community/fish-audio-drama-3-3bit`, speaker tag added to the reference transcript, `mx.random.seed`, MLX cache cap; with `HF_HUB_OFFLINE` set it loads from the Hugging Face cache only) and `adapters.WhisperMlx` (a `Transcriber`, `mlx-community/whisper-large-v3-turbo`, Russian by default; word times are even splits of each segment, enough for the heard check, not for alignment; needs ffmpeg on PATH).
- `any_stt.take`: `take` (onset-cut retry, keeps the softest start), `said_right` (transcribes a take that is slow for its text, retries with a moved seed, keeps the closest), `seed_of`, `onset_level`, `cut_onset`, `PaceBook` (per-voice pace history, an object, not a global) and the `on_event(kind, **fields)` callback (`EVENTS`). `any_stt.heard`: `problem`, `words`, `spoken`.
- `Slots` gains a trailing `synthesize: int = 1` (positional construction and `Slots.auto()` unchanged) and `Slots.auto_synthesize()`; `Speech.synthesis_slot()` holds one machine-wide synthesis slot (plus one `total`) from the same any-lease pools.
- `testing.FakeSynthesizer`; extra `any-stt[tts]` (mlx-audio, mlx-whisper, huggingface-hub, numpy).

## 0.9.0

- The audio-hash memo key comes from `any_file.path_key` (same text); requires `any-file>=0.3,<1`

## 0.8.0

- The child runner reads the peak memory unit from stream-proc `peak_bytes` (was its own `os.uname()` read); requires `stream-proc>=0.14.0`; stored numbers unchanged

## 0.7.0

- **Breaking: `Transcript.to_markdown()` returns an `any_frontmatter.Document`** (front-matter mapping plus body; `str(doc)` is the file text) instead of a `str`; `any-stt text` prints `str(doc)`. The header drops the Reco field names (`transcript_version`, `kind`, `status`, `audio.duration_sec`) and is `audio_seconds`, `speakers`, `diarizer`, `transcribed_at`, `transcriber`, `transcriber_runtime`; the body has no leading blank line. Requires `any-frontmatter>=0.3,<1`. The stored `.stt.json` is unchanged.
- Runs children through stream-proc 0.13.0's one `capture` (`Captured`: bytes, `.text` view); requires `stream-proc>=0.13.0,<1`. Contract unchanged.

## 0.6.1

- Claim locks use `ProcessLock.acquire_exclusive` (process-lock 0.4.0); requires `process-lock>=0.4,<1`; the setup build step runs `stream_proc.run_inherited` (requires `stream-proc>=0.11,<1`); no behaviour change.

## 0.6.0

- **Breaking: `FORMAT_VERSION` and `any_stt.UnknownVersionError` are gone.** The version check is any-versioned's `Versioned`; an unknown or newer file raises `any_versioned.UnknownVersionError` (still a `ValueError`), and the v1 reader is a registered migration. Stored bytes are unchanged (golden test on a v2 file); a v1 file still loads.

## 0.5.0

- `# Any: <reason>` on the public signature that names `Any`; no behaviour or stored byte changes (shelf public-any rule, tests/test_arch_public_any.py)
- The stored `at` stamp (failure record, provenance) is written by any-clock `utc_stamp`; the bytes are unchanged (`2026-11-20T07:05:09Z`).
- **Breaking: renamed two Protocols that shared a name with another package's different contract** (`tests/test_arch_duplicate_names.py`): `Embedder` is `VoiceEmbedder` (anyembed's `Embedder` embeds text), and `setup.Run` is `StepRunner` (any-pipeline's `Run` is a stage's run). Nothing stored changes.
- **Breaking: the default file is `<stem>.stt.json`** (`talk.m4a` -> `talk.stt.json`, was `talk.m4a.stt.json`). Existing `<name>.stt.json` files are not found by the default name and are redone; pass `out` to keep one. `talk.m4a` and `talk.wav` now share a name.
- **Breaking: stored JSON is compact** (one line, no indent) with word and segment times rounded to milliseconds. Old files (full precision, indented) still load; `provenance.key` is unchanged, so they stay current. Segment text is kept in the file (see the README).
- `Transcript.to_markdown()`: the default view, a Reco transcript-v3 style YAML header plus `[MM:SS] S1: text` paragraphs. `any-stt text <file>` prints it.
- **Breaking: `env` and `home` are required** on `default_transcriber`, `default_diarizer`, `default_speech`, `transcribe` and `transcribe_with_speakers`; the library no longer falls back to `os.environ` or `Path.home()` (the CLI passes them). `install_fluidaudio` lost its `which=` argument: `swift` and `git` are found with `child_env.find` over `env`.
- Built on the owners: the child runner reads group memory with stream-proc's process table (`group_rss`, was a `ps` parse) and stops the tree with `stop_tree` (was `os.killpg`), also on Ctrl-C; ffprobe, ffmpeg and the setup build steps run through `capture` / `capture_bytes` with a timeout; hashes use content-digest `digest_file`. Stored `audio_sha256` and `runtime` are byte-identical (golden tests). Still local to `adapters/_child.py`: the spawn with `start_new_session=True` and `os.wait4`, because only wait4 returns the child's own `ru_maxrss` and stream-proc's `run`/`capture` reap the child and discard it; with it the one platform read (`ru_maxrss` is bytes on macOS, kilobytes on Linux). The 20 ms poll `time.sleep` runs on a worker thread (`blocking`), never on the event loop.

## 0.4.0

- **Breaking: asyncio-native.** `transcribe`, `transcribe_with_speakers`, `Speech.run/transcribe/fulfil`, `Pipeline.run`, `Drain.run` and `is_current` are `async def`; the CLI is unchanged. Sync scripts: `asyncio.run(...)`.
- `Pipeline` is built on any-pipeline: `gather(hear, diarize) >> assemble`, a diarizer failure is a value (`Voices` with the reason), a memory-budget failure keeps its `MemoryBudgetError` type.
- A stored diarizer failure's `detail` now starts with the exception type (`RuntimeError: model missing`).

## 0.3.0

- `transcribe(path)` stores one file beside the audio (`<name>.stt.json`) and returns the `Transcript`; words only. `transcribe_with_speakers(path)` is the opt-in speaker version. `NO_DIARIZER` is gone (breaking).
- `Transcript.to_text()`: `[MM:SS] S1: text`.
- `Slots.auto()`: slot counts from the machine's memory; `Slots` has no defaults and the CLI slot flags are optional (breaking for `Slots()`).
- `Speech.run(audio)` returns a transcript without storing; `Speech.transcribe(audio)` stores by default (breaking: it stored nothing without `out`).

- Live memory guard: FluidAudio runs in its own process group, read every 0.5 s, killed over `budget_gb` with `MemoryBudgetError`; `ParakeetMlx` documents its after-the-fact guard and serialises calls with a lock.
- `any-stt setup fluidaudio` builds the pinned commit (0b1f4628) and installs it; `find_fluidaudio` order: env, installed copy, PATH, `~/.local/bin`; `provenance.runtime` is `fluidaudio-<commit>+<sha256[:12]>`; `--fluidaudio-bin` optional.
- `AudioHasher`: one hash per file per process; `Pipeline(hasher=...)`.
- A failed diarizer is retried by the next drain, at most 3 times; a job runs once per drain.
- Format v2: `speakers` maps a label to `{name, seconds, words}` (`Speaker`); v1 files still load (breaking for code that read `speakers` values as strings).

## 0.2.0

- `transcribe(path, out=None, **overrides)`: the default models and slots, each part replaceable by name; `EngineMissingError` instead of any fallback.
- `CARDS`: why each model is or is not the choice, with evidence and what would reopen it; tests tie adapter identities to cards.
- Slots (`any-lease`): separate transcribe and diarize pools plus a shared total; `Speech`, `Drain(workers)`; transcription and diarisation overlap on one file.
- CLI: `--engine` defaults to the default model; the binary is found without a flag.

## 0.1.0

- Transcript format v1, ports, Pipeline, Drain, failure records, memory guard, adapters, CLI.
