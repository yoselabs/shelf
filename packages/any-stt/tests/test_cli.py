from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from any_stt import MemoryBudgetError, Pipeline, Transcript, Word
from any_stt.cli import Settings, main
from any_stt.testing import FakeDiarizer, FakeEmbedder, FakeTranscriber

if TYPE_CHECKING:
    import pytest


def _build(_s: Settings) -> Pipeline:
    return Pipeline(FakeTranscriber((Word("да", 0.0, 0.5),)), None, probe=lambda _p: 1.0)


def _lock(tmp_path: Path):
    return lambda: tmp_path / "leases"


def test_transcribe_writes_the_json_beside_the_audio(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x")
    assert main(["transcribe", str(audio), "--engine", "fluidaudio"], build=_build, leases_root=_lock(tmp_path)) == 0
    assert Transcript.load(tmp_path / "a.stt.json").text == "да"
    assert capsys.readouterr().out.strip().endswith("a.stt.json")


def test_drain_transcribes_a_folder_and_reports_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for name in ("v1", "v2"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "audio.m4a").write_bytes(name.encode())
    assert main(["drain", str(tmp_path), "--engine", "fluidaudio"], build=_build, leases_root=_lock(tmp_path)) == 0
    assert json.loads(capsys.readouterr().out) == {"done": 2, "failed": 0, "skipped": 0}
    assert (tmp_path / "v1" / "stt.json").exists()
    assert main(["drain", str(tmp_path), "--engine", "fluidaudio"], build=_build, leases_root=_lock(tmp_path)) == 0
    assert json.loads(capsys.readouterr().out)["done"] == 0


def test_drain_exits_non_zero_when_a_file_failed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "audio.m4a").write_bytes(b"bad")
    broken = lambda _s: Pipeline(FakeTranscriber((), fail_on=b"bad"), None, probe=lambda _p: 1.0)  # noqa: E731
    assert main(["drain", str(tmp_path), "--engine", "fluidaudio"], build=broken, leases_root=_lock(tmp_path)) == 1
    assert json.loads(capsys.readouterr().out)["failed"] == 1


def test_embed_then_match_prints_the_similarity(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    host, other = tmp_path / "host.wav", tmp_path / "other.wav"
    host.write_bytes(b"h")
    other.write_bytes(b"o")
    embedder = lambda _s: FakeEmbedder({"host.wav": (1.0, 0.0), "other.wav": (0.6, 0.8)})  # noqa: E731
    saved = tmp_path / "host.voice.json"
    assert main(["embed", str(host), "--out", str(saved), "--engine", "fluidaudio"], embedder=embedder) == 0
    assert json.loads(saved.read_text()) == {"model": "fake-embedder", "vector": [1.0, 0.0]}
    assert main(["match", str(other), "--voice", str(saved), "--engine", "fluidaudio"], embedder=embedder) == 0
    assert capsys.readouterr().out.strip() == "0.6000"


def _script(*args: str) -> subprocess.CompletedProcess[str]:
    script = Path(sys.executable).parent / "any-stt"
    return subprocess.run([str(script), *args], capture_output=True, text=True, check=False)


def test_help_answers_and_changes_nothing(tmp_path: Path) -> None:
    before = sorted(tmp_path.iterdir())
    done = _script("--help")
    assert (done.returncode, "drain" in done.stdout) == (0, True)
    assert sorted(tmp_path.iterdir()) == before


def test_an_unknown_flag_exits_2() -> None:
    assert _script("transcribe", "a.wav", "--engine", "fluidaudio", "--no-such-flag").returncode == 2


def test_text_prints_the_markdown_view_of_a_stored_transcript(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x")
    main(["transcribe", str(audio)], build=_build, leases_root=_lock(tmp_path))
    capsys.readouterr()
    assert main(["text", str(tmp_path / "a.stt.json")], build=_build, leases_root=_lock(tmp_path)) == 0
    assert capsys.readouterr().out == str(Transcript.load(tmp_path / "a.stt.json").to_markdown())


def test_a_transcription_only_install_imports_and_prints_help_without_numpy() -> None:
    """numpy belongs to the tts extra; with it blocked, `import any_stt` and `--help` must still work."""
    code = "import sys; sys.modules['numpy'] = None; import any_stt; from any_stt.cli import main; main(['--help'])"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert "transcribe" in done.stdout + done.stderr
    assert "ModuleNotFoundError" not in done.stderr
    assert "ImportError" not in done.stderr


def test_a_failed_diarizer_says_why_and_the_fix_on_stderr_and_keeps_exit_code_zero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def build(_s: Settings) -> Pipeline:
        error = MemoryBudgetError("child group is using 5.10 GB, over the 4.00 GB budget: killed")
        return Pipeline(FakeTranscriber((Word("да", 0.0, 0.5),)), FakeDiarizer(error=error), probe=lambda _p: 1.0)

    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x")
    assert main(["transcribe", str(audio), "--diarize"], build=build, leases_root=_lock(tmp_path)) == 0
    err = capsys.readouterr().err
    assert "diarizer failed: 5.10 GB used, budget 4.00 GB" in err
    assert "--budget-gb 7" in err


def test_agent_flag_prints_the_agent_text_instead_of_the_path(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    audio = tmp_path / "a.m4a"
    audio.write_bytes(b"x")
    assert main(["transcribe", str(audio), "--engine", "fluidaudio", "--agent"], build=_build, leases_root=_lock(tmp_path)) == 0
    assert capsys.readouterr().out.endswith("---\n[00:00] да\n")
    assert main(["text", str(tmp_path / "a.stt.json"), "--agent"], build=_build, leases_root=_lock(tmp_path)) == 0
    assert capsys.readouterr().out.endswith("---\n[00:00] да\n")
