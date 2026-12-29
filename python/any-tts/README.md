# any-tts

Stop caring which engine turns text into a cloned voice's speech. Split from [any-stt](../any-stt/README.md) in any-stt 0.11.0 (the code was any-stt 0.10.0's text-to-speech direction).

Default view: a `Clip` (mono float32 samples at the engine's rate) from `synthesize(text, Reference(audio, transcript), seed=None)`.
Opt-ins: `seed` (a repeatable take), `take` / `said_right` (retry a take that starts mid-sound or reads the line twice), `HF_HUB_OFFLINE=1` (cache only).

The other direction, behind the same kind of small port. Install `any-tts[fish]` for the Fish Drama 3 engine and `any-tts[whisper]` for the transcriber that checks a take; the core import needs only numpy.

```python
from any_stt import Slots, Speech
from any_tts import Reference
from any_tts.adapters import FishDrama3, WhisperMlx
from any_tts.take import PaceBook, said_right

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

## Share the machine's slots

```python
from any_stt import Slots
from any_tts.slot import Gated, SynthesisSlots

synth = Gated(FishDrama3(runtime="my-app"), SynthesisSlots(leases_root, Slots.auto()))  # every call waits for a synthesis unit and a `total` unit
```
