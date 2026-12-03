# Changelog

## 0.2.0

- `slot.Gated(synth, SynthesisSlots(...))`: a `Synthesizer` that holds the machine-wide synthesis slot (and its shared `total` unit) around every `synthesize`, so a service gets one pool across speech and transcription without the lease API.

## 0.1.0

- Split from any-stt 0.10.x: `Synthesizer`, `Reference`, `Clip`, `adapters.FishDrama3`, `adapters.WhisperMlx`, `take`, `heard`, `testing.FakeSynthesizer`. Import `any_tts` instead of `any_stt` for these; the behaviour is unchanged.
- Extras `any-tts[fish]` (mlx-audio, huggingface-hub) and `[whisper]` (mlx-whisper); numpy is a core dependency here, no longer behind a transcription package's extra.
