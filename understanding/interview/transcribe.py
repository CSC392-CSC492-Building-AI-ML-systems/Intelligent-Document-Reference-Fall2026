"""Local Whisper transcription for spoken answers (KAN-59).

    clip.wav (local, consented) -> transcribe() [faster-whisper, CPU, no network]
                                -> Transcript(text, confidence) -> answer(..., source="voice", confidence=...)

Whisper is speech-to-text, not a chat call, so it does not go through the router (runtime/README.md). The
engine is ``faster-whisper`` (MIT) with OpenAI's Whisper weights (MIT), installed from
``understanding/requirements-whisper.txt`` into its own venv; nothing else in the repository needs it.

* **No network at run time.** The model is loaded with ``local_files_only=True`` unless the caller asks to
  download it (``python -m understanding.interview transcribe --download``, once per machine). Weights go to
  ``$AUTODOCS_WHISPER_MODEL_DIR`` if set, else the Hugging Face cache.
* **Confidence** is ``mean(exp(avg_logprob))`` over the segments that hold speech, clipped to [0, 1]. A
  segment whose ``no_speech_prob`` is above ``NO_SPEECH`` is dropped; if nothing is left, ``NoSpeech``.
* **Testing without a model:** ``transcribe`` takes a ``backend`` callable with the same signature as
  ``faster_whisper_backend``; the tests pass a fake one.

The text returned here is *not* scrubbed. The interviewer's store scrubs it (``core.answer``), and the CLI
scrubs anything it prints or keeps.
"""

from __future__ import annotations

import math
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

DEFAULT_MODEL = "small"  # "base" or "tiny" on a weak CPU; "small" is about real time on a laptop CPU
NO_SPEECH = 0.8
MODEL_DIR_ENV = "AUTODOCS_WHISPER_MODEL_DIR"


class TranscriptionError(Exception):
    """Transcription could not run. ``exit_code`` is what the CLI returns (docs/KAN-10-interviewer.md)."""

    exit_code = 2


class BackendMissing(TranscriptionError):
    """faster-whisper is not installed, or the model is not on this machine."""


class NoSpeech(TranscriptionError):
    """The clip holds no speech Whisper could read (silence, noise, an empty or unreadable file)."""

    exit_code = 3


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    avg_logprob: float
    no_speech_prob: float = 0.0


@dataclass
class Transcript:
    text: str
    language: str | None
    confidence: float
    duration_s: float | None
    model: str
    segments: list[Segment] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


# backend(audio_path, model=..., language=..., download=...) -> (segments, language, duration_s)
Backend = Callable[..., "tuple[list[Segment], str | None, float | None]"]


def confidence_of(segments: list[Segment]) -> float:
    """mean(exp(avg_logprob)) over the segments, clipped to [0, 1]; 0.0 for no segments."""
    if not segments:
        return 0.0
    value = sum(math.exp(s.avg_logprob) for s in segments) / len(segments)
    return round(min(1.0, max(0.0, value)), 4)


def faster_whisper_backend(audio_path: Path, *, model: str = DEFAULT_MODEL, language: str | None = None,
                           download: bool = False) -> tuple[list[Segment], str | None, float | None]:
    """The real backend: faster-whisper on CPU, int8. Decodes and resamples any format PyAV reads."""
    try:
        from faster_whisper import WhisperModel  # router-exempt: Whisper is speech-to-text, not a chat call
    except ImportError as e:
        raise BackendMissing("faster-whisper is not installed: pip install -r understanding/requirements-whisper.txt"
                             ) from e
    root = os.environ.get(MODEL_DIR_ENV) or None
    try:
        whisper = WhisperModel(model, device="cpu", compute_type="int8", download_root=root,
                               local_files_only=not download)
    except Exception as e:  # huggingface_hub raises its own types; all mean "not on this machine"
        raise BackendMissing(f"Whisper model {model!r} is not on this machine; run once with --download "
                             f"({type(e).__name__})") from e
    try:
        raw, info = whisper.transcribe(str(audio_path), language=language, beam_size=5, vad_filter=False)
        segments = [Segment(s.start, s.end, s.text.strip(), s.avg_logprob, s.no_speech_prob) for s in raw]
    except Exception as e:  # PyAV raises on a corrupt or non-audio file
        raise NoSpeech(f"could not decode {Path(audio_path).name} ({type(e).__name__})") from e
    return segments, info.language, info.duration


def transcribe(audio_path: Path | str, *, model: str = DEFAULT_MODEL, language: str | None = None,
               download: bool = False, backend: Backend | None = None) -> Transcript:
    """Transcribe one local audio file. Raises ``BackendMissing`` or ``NoSpeech``; never touches the network
    unless ``download`` is set."""
    path = Path(audio_path)
    if not path.is_file():
        raise TranscriptionError(f"{path.name}: no such audio file")
    if path.stat().st_size == 0:
        raise NoSpeech(f"{path.name}: the audio file is empty")
    segments, lang, duration = (backend or faster_whisper_backend)(path, model=model, language=language,
                                                                     download=download)
    speech = [s for s in segments if s.text.strip() and s.no_speech_prob <= NO_SPEECH]
    text = " ".join(s.text.strip() for s in speech).strip()
    if not text:
        raise NoSpeech(f"{path.name}: no speech found")
    return Transcript(text=text, language=lang, confidence=confidence_of(speech), duration_s=duration,
                      model=model, segments=speech)
