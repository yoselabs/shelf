# Changelog

## 0.1.0

- Split from any-stt 0.10.x: `Synthesizer`, `Reference`, `Clip`, `adapters.FishDrama3`, `take`, `heard`, `testing.FakeSynthesizer`. Import `any_tts` instead of `any_stt` for these; the behaviour is unchanged.
- Extra `any-tts[fish]` (mlx-audio, huggingface-hub); numpy is a core dependency here, no longer behind a transcription package's extra.
