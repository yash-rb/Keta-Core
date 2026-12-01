import threading
import time
from pathlib import Path
from typing import Iterator
import numpy as np
import soundfile as sf
from pedalboard import Pedalboard, PitchShift
from pocket_tts import TTSModel

# Snappier built-in voices: "azelma" or "alba" (faster cadence than "cosette")
VOICE_SOURCE = "alba"

# Independent controls:
# VOICE_SPEED: 1.00 = original | 1.08–1.12 = lively & crisp | 1.20+ = too fast
# VOICE_PITCH_SEMITONES: extra pitch lift on top of speed (1.5–2.5 works well with 1.10 speed)
VOICE_SPEED = 1.05
VOICE_PITCH_SEMITONES = 0

_LOCK = threading.Lock()
_MODEL: TTSModel | None = None
_VOICE_STATE = None
_PITCH_BOARD = Pedalboard([PitchShift(semitones=VOICE_PITCH_SEMITONES)])


def _resample_speed(samples: np.ndarray, speed: float) -> np.ndarray:
    if abs(speed - 1.0) <= 1e-3 or samples.size < 2:
        return samples
    new_len = max(1, int(round(samples.size / speed)))
    x_old = np.arange(samples.size, dtype=np.float32)
    x_new = np.linspace(0.0, samples.size - 1, new_len, dtype=np.float32)
    return np.interp(x_new, x_old, samples).astype(np.float32)


def _get_engine() -> tuple[TTSModel, dict]:
    global _MODEL, _VOICE_STATE
    if _MODEL is None or _VOICE_STATE is None:
        _MODEL = TTSModel.load_model()
        _VOICE_STATE = _MODEL.get_state_for_audio_prompt(VOICE_SOURCE)
    return _MODEL, _VOICE_STATE


def warmup_tts() -> None:
    """Loads Pocket TTS and warms up CPU kernels at app startup."""
    t0 = time.perf_counter()
    with _LOCK:
        model, voice_state = _get_engine()
        for _ in model.generate_audio_stream(voice_state, "Hi."):
            break
    print(f"[mouth_tts] Pocket TTS warmed up in {time.perf_counter() - t0:.2f}s")


def synthesize_chunk_stream(text: str) -> Iterator[tuple[np.ndarray, int]]:
    """Generates one short clause on CPU, adjusts pitch + speed, and yields 80 ms frames."""
    clean = text.strip()
    if not clean:
        return

    with _LOCK:
        model, voice_state = _get_engine()
        sample_rate = model.sample_rate
        use_pitch = abs(VOICE_PITCH_SEMITONES) > 1e-3
        use_speed = abs(VOICE_SPEED - 1.0) > 1e-3

        if not use_pitch and not use_speed:
            for frame in model.generate_audio_stream(voice_state, clean):
                samples = frame.detach().cpu().numpy().astype(np.float32).reshape(-1)
                if samples.size > 0:
                    yield samples, sample_rate
            return

        frames = []
        for frame in model.generate_audio_stream(voice_state, clean):
            samples = frame.detach().cpu().numpy().astype(np.float32).reshape(-1)
            if samples.size > 0:
                frames.append(samples)

        if not frames:
            return

        audio = np.ascontiguousarray(np.concatenate(frames), dtype=np.float32)

        if use_pitch:
            try:
                shifted = _PITCH_BOARD(audio[np.newaxis, :], sample_rate, reset=True)
                shifted = np.ascontiguousarray(shifted.reshape(-1), dtype=np.float32)
                if shifted.size > 0 and float(np.max(np.abs(shifted))) > 1e-4:
                    audio = shifted
            except Exception as exc:
                print(f"[mouth_tts] PitchShift fallback to raw voice: {exc}")

        if use_speed:
            audio = _resample_speed(audio, VOICE_SPEED)

        step = int(sample_rate * 0.08)
        for i in range(0, audio.size, step):
            yield audio[i : i + step], sample_rate

def synthesize_chunk(text: str) -> tuple[np.ndarray, int]:
    """Compatibility helper returning a single combined chunk."""
    chunks = list(synthesize_chunk_stream(text))
    if not chunks:
        return np.zeros(0, dtype=np.float32), 24000
    sample_rate = chunks[0][1]
    return np.concatenate([c[0] for c in chunks]), sample_rate


def synthesize_speech(text: str, out_path: str | Path) -> Path:
    """Single-file fallback helper."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    samples, sample_rate = synthesize_chunk(text)
    sf.write(str(target), samples, sample_rate)
    return target