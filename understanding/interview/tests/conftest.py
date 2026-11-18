"""Lets pytest import the pipeline packages from the repo root, and keeps tests away from real settings."""

import sys
from pathlib import Path

import pytest

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data" / "samples").is_dir())
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTODOCS_SETTINGS", str(tmp_path / "privacy-settings.json"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Spoken-answer tests fake Whisper; a real model is loaded with local_files_only. Nothing may download."""
    import socket

    real_connect = socket.socket.connect

    def guarded(self, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise RuntimeError(f"test tried to reach the network: {address!r}")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)


def write_wav(path: Path, seconds: float = 1.0, rate: int = 16000, freq: float = 440.0) -> Path:
    """A mono 16-bit sine tone, generated in the test's tmp_path. No audio is ever read from the repository."""
    import math
    import struct
    import wave

    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate)))
                               for i in range(int(seconds * rate))))
    return path


class FakeWhisper:
    """Stands in for faster-whisper: reads the WAV header with the stdlib (so a corrupt file fails like it
    would), then returns the text scripted for the clip's file stem."""

    def __init__(self, texts: dict[str, str] | None = None, default: str = "I was checking the obvious thing first.",
                 avg_logprob: float = -0.2, no_speech_prob: float = 0.05):
        self.texts, self.default = texts or {}, default
        self.avg_logprob, self.no_speech_prob = avg_logprob, no_speech_prob
        self.calls: list[dict] = []

    def __call__(self, audio_path, *, model, language, download):
        import wave

        from understanding.interview.transcribe import NoSpeech, Segment

        self.calls.append({"audio": Path(audio_path), "model": model, "language": language, "download": download})
        try:
            with wave.open(str(audio_path), "rb") as w:
                duration = w.getnframes() / w.getframerate()
        except (wave.Error, EOFError) as e:
            raise NoSpeech(f"could not decode {Path(audio_path).name}") from e
        text = self.texts.get(Path(audio_path).stem, self.default)
        return [Segment(0.0, duration, text, self.avg_logprob, self.no_speech_prob)], "en", duration


@pytest.fixture
def wav(tmp_path):
    return lambda name="clip.wav", **kw: write_wav(tmp_path / name, **kw)


@pytest.fixture
def fake_whisper():
    return FakeWhisper
