# any-speech

```python
from any_speech import transcribe, transcribe_with_speakers

transcript = await transcribe(Path("talk.m4a"))        # words with times; stored in talk.speech.json; returned too
transcript = await transcribe_with_speakers(Path("talk.m4a"))  # the same, each word labelled S1, S2, ... by voice
doc = transcript.to_markdown()                         # an any-frontmatter Document: header mapping + [00:00] S1: ну да ...
doc.frontmatter["recording_id"] = "rec-7"              # add your own header keys, then write(path, doc) or str(doc)
print(transcript.to_text())                            # just the turn lines
```

**The value** is one complete `Transcript`: words with times, segments, speakers and provenance, stored as one compact JSON file. **The default view**
is `to_markdown()` (also `any-speech text talk.speech.json`, no flags): a Markdown document (`any_frontmatter.Document`; `str(doc)` is the file text) whose front matter is `audio_seconds`, `speakers`, `diarizer`, `transcribed_at`, `transcriber`, `transcriber_runtime`, and whose body is one `[MM:SS] S1: text` turn per paragraph.
It is a pure function of the stored value, never a different stored shape. Words-only transcripts say `diarizer: not_run` and `speakers: {}`, and their turn
lines carry no label; a failed diarizer says `diarizer: failed`. **Opt-ins**: `--diarize` / `transcribe_with_speakers` for
speakers, `--engine` to name another engine, `out` to move the file.

That is the whole simple path: one file stored beside the audio, the same data returned as a `Transcript` (words, segments, provenance) for code
that wants a structure. A current file is reused, not redone. **Speakers are opt-in**: most uses do not need them and they cost a second model, so
`transcribe` is words only and `transcribe_with_speakers` is the second name for when you want them.
The default model is FluidAudio's Parakeet v3 (+ Nemotron 3 for speakers); slot counts are sized from the machine's memory. Replace any part by
name: `transcribe(path, out, transcriber=..., slots=Slots(...))`. A missing default engine raises `EngineMissingError` with the build command, and
**nothing falls back to another engine**: a script that wants another engine names it. `any_speech.CARDS` records why each model is or is not the choice,
with the evidence (Reco 2's decisions and our measurements) and what would reopen it; change a card in the same commit as the model.

**Stop caring which engine turns speech into words, turns and voices.** One versioned `Transcript` (words with times, speakers,
provenance) from engines behind small ports, one model per machine, and a voice embedding to recognise a host across files.
Composes [any-lease](../any-lease/README.md), [process-lock](../process-lock/README.md), [atomic-io](../atomic-io/README.md), [content-digest](../content-digest/README.md),
[app-dirs](../app-dirs/README.md) and [verb-cli](../verb-cli/README.md).

Advanced: name the parts yourself.

```python
from pathlib import Path
from any_speech import Drain, Job, Pipeline, Slots, Speech
from any_speech.adapters import FluidAudioCli, FluidAudioDiarizer

fa = Path("~/bin/fluidaudiocli").expanduser()
pipeline = Pipeline(FluidAudioCli(fa, runtime="my-build"), FluidAudioDiarizer(fa, runtime="my-build"), budget_gb=4)
speech = Speech(pipeline, Path("~/.local/state/any-speech/leases").expanduser(), Slots(transcribe=2, diarize=1, total=3))
transcript = await speech.transcribe(Path("talk.m4a"))               # waits for a free slot; stored beside the audio
await Drain(scan=lambda: jobs, speech=speech, workers=4).run()       # a folder: 4 workers, at most 2 transcribing at once
```

```bash
any-speech setup fluidaudio                    # once: builds FluidAudio at the pinned commit (needs Xcode's Swift, about 3 min) and installs it
any-speech transcribe talk.m4a                 # words only, stored in talk.speech.json; add --diarize for speakers
any-speech text talk.speech.json               # the markdown view on stdout
any-speech drain ~/.local/share/channel-research --pattern 'youtube/*/videos/*/audio.m4a' --out-name transcript.speech.json
any-speech embed host.wav --out host.voice.json --voice-model 3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
any-speech match clip.wav --voice host.voice.json --voice-model 3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
```

### Speakers: memory budget, limits, leftovers

- **Budget.** `--budget-gb` (default 8, raised from 4 in 0.10.1) kills a child process (transcriber or diarizer) above that memory. The transcript step peaked at 0.94 GB on 3 h 9 min of audio; the diarizer used over 5.1 GB on the same file, so it grows with duration (`--budget-gb 10` worked; 11 min wall). Only that one length is measured; 30 min and 1 h are not, so 8 covers a 3 h file with room. Longer files are unmeasured: raise it if the stderr line says so.
- **A diarizer failure never fails the transcript.** The words are kept, `provenance.diarizer` says why, and `transcribe --diarize` prints one stderr line with the reason and the budget to rerun with. The exit code stays 0 (there is no `--strict`); a script that needs speakers checks `diarizer` in `any-speech text` or the stored JSON.
- **Limits.** The model (Nemotron 3, via `fluidaudiocli nemotron3-diarize`) has 8 speaker slots and no speaker-count option, so a talk with more voices gets several people under one label. The one lever is `--diarize-threshold` (speaker activity threshold, default 0.5). `text` front matter shows `speaker_talk` (minutes and words per label): one label holding most of the file suggests merged people.
- **`.claim` files.** `<out>.claim` beside an output is the lock file of the claim on that output; the kernel frees the lock when its holder dies, so a leftover file never blocks a rerun and is safe to delete. It is kept on purpose: removing it while a second process waits would let two runs of one file overlap.
- **Install.** `uv tool install "any-speech @ git+https://github.com/yoselabs/shelf@any-speech-vX.Y.Z#subdirectory=packages/any-speech"` gives a plain `any-speech` command; the `uvx --from ...` form needs the full URL every time.

## Speed (Apple M3 Max, 36 GB, FluidAudio Parakeet v3, 2026-11-19)

| run | files | audio | wall | note |
|---|---|---|---|---|
| `any-speech drain`, words only, no path flags, 2 workers | 9 | 297 min (Solek) | **64 s** | peak resident of the drain process 0.4 GB; the 73 min file took 34 s, the 57 min file 18.5 s |
| same, nothing left to do | 9 | | 5 s | in-process hash cache; most of it is Python and `uv` start |
| with Nemotron diarisation (consumer's measurement, 0.1.0) | 9 | 297 min | 753 s | diarisation is about 87% of it |

The binary is found, in order, from `ANY_SPEECH_FLUIDAUDIO_BIN`, the folder `any-speech setup fluidaudio` installs into, PATH, then `~/.local/bin`.
`provenance.runtime` is derived: `fluidaudio-<commit>+<sha256 of the binary, 12 hex>`, with `unknown` for the commit when the binary was not built by `setup`.

## Contract

- **Format v2, compact** (`Transcript.to_json`; the file is one line, no indent): `version`, `words[]` (`text`, `start`, `end`, `probability`, `speaker`), `segments[]`, `speakers` (`{"S1": {"name": "voice 1", "seconds": 912.4, "words": 2310}}`: seconds are the sum of the voice's word durations, so a 3 s music sample is told from the host at a glance), `provenance`
  (`engine`, `model`, `runtime`, `settings`, `audio_sha256`, `audio_seconds`, `seconds`, `peak_memory_gb`, `diarizer`, `made_at`, `source` = `local` or `captions`, derived `key`).
  Word and segment **times are rounded to milliseconds** on write (`round(t, 3)`): a loaded transcript equals the original up to that rounding, and a file read then written again is byte-identical. `segments` keep their text: the 4% it costs is the price of not making the segmenter's parameters part of reading (a stored cut is what it was, whatever the cutter later becomes). `provenance.key` is computed from the same inputs as before, so a transcript made before 0.5.0 is still current. The default file name is `<stem>.speech.json` (`talk.m4a` and `talk.wav` share one; pass `out` to keep both). A reader loads v1 (its `speakers` was label to name only; the amounts are worked out from the words) and v2, and refuses any other `version` (any-versioned's `UnknownVersionError`). Text is verbatim: nothing cleans fillers.
- **Everything is asyncio** (0.4.0, on [any-pipeline](../any-pipeline/README.md)): `await transcribe(path)`, `await speech.transcribe(...)`, `await Drain(...).run()`. A sync script writes `asyncio.run(transcribe(path))`; the CLI does it for you. The engines stay plain blocking code (they are child processes), run off the loop with `blocking`.
- **`Pipeline.run(audio)`** is `gather(hear, diarize) >> assemble`: transcribes (and, when asked, diarizes at the same time), labels each word with the diarizer turn it overlaps most, cuts segments at a speaker change, a pause of 0.5 s or 15 s, and records provenance.
  A diarizer failure never fails the transcript (words keep `speaker = None`, `provenance.diarizer` says why). A peak over `budget_gb` (8) raises `MemoryBudgetError`.
  **The FluidAudio engines are guarded live**: each runs in its own process group whose resident memory is read every 0.5 s, and a group over the budget is killed (`MemoryBudgetError`; the drain records the failure and moves on). `ParakeetMlx` runs in-process, so its guard is after the fact and reads MLX's own figure (3.44 GB at 57 min while the process footprint was 4.09 GB); it also serialises its calls with a lock, because one MLX model is not known to be thread-safe.
- **`Speech`** runs each model call in a slot: `Slots(transcribe, diarize)` units of an `any-lease` resource, shared by every process on the machine, freed by the kernel if the holder dies. A caller waits for a free unit. `transcribe(path, out)` reuses a current `out` and runs one job once however many callers ask.
- **`Drain`** takes `workers` tasks; each claims one pending job (a lock beside its output) and rescans until none is left. A job is pending when its output is missing or its `provenance.key` (audio hash, engine, model, settings) differs. A failed file gets `<out>.failed.json` keyed to its size and mtime and is skipped until it changes. A transcript whose **diarizer** failed (words kept, `diarizer.status = failed`) is not current: the next drain redoes it, up to 3 tries (`diarizer.tries`), then keeps `speaker = None`. A job runs once per drain. Each audio file is hashed once per process (path, size, mtime).
- **Engines are optional.** `pip install any-speech[parakeet]` or `[embed]`; the FluidAudio adapter needs a built binary. Nothing is imported until its adapter runs.
- Measured numbers, the verdict per engine, and what is untested: [measurement note](../../openspec/changes/any-speech/measurement.md).

## Text to speech

The other direction, behind the same kind of small port. Install `any-speech[tts]`; the core import needs none of it.

```python
from any_speech import Reference, Slots, Speech
from any_speech.adapters import FishDrama3, WhisperMlx
from any_speech.take import PaceBook, said_right

voice = FishDrama3(runtime="mlx-audio-0.6.5", env=os.environ)           # loads on first call; HF_HUB_OFFLINE=1 means cache only
ear = WhisperMlx(runtime="mlx-whisper-0.4.3")                           # the Transcriber that checks the take; or ParakeetMlx
paces = PaceBook()                                                      # one per run: each voice's usual pace
with speech.synthesis_slot():                                           # the machine-wide synthesis pool (Slots.synthesize)
    clip = said_right(voice, "[sighs] Ну да.", Reference(Path("anna.wav"), "привет"), voice="anna", free_seed=False,
                      transcriber=ear, paces=paces, on_event=lambda kind, **fields: print(kind, fields))
```

`take` generates again while the first 10 ms are loud (a cut first sound; up to 3 more, keeps the softest start). `said_right` transcribes a take
that is more than 1.15 times slower per character than the voice's usual pace (and the voice's first two takes, to learn it), and generates again
with a moved seed when the words show a repeat, an overrun, or under half the text; after 2 more it keeps the closest. The seed is the voice's
(`seed_of(voice, retry)`), so one voice's lines stay close; `free_seed=True` leaves sampling free. Progress is reported through
`on_event(kind, **fields)`, kinds `onset_retry`, `heard`, `speech_retry`, each with `voice` and your `context` fields.
`Slots.synthesize` (default 1; `Slots.auto_synthesize()` sizes it at one per 24 GB) is the pool `Speech.synthesis_slot()` takes from.
The heard check uses whichever `Transcriber` you pass; `WhisperMlx` keeps the voicebox's Whisper large-v3-turbo behaviour, Parakeet also works but is untested for this check.

## Refused or untested

mlx-whisper (over the memory budget at 57 min), sherpa-onnx ASR and diarisation, and pyannote are not built. No streaming; no speaker names.
