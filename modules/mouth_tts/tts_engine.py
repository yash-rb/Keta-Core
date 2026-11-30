import threading
import time
from pathlib import Path
from typing import Iterator
import numpy as np
import soundfile as sf
from pocket_tts import TTSModel

# Start with built-in English voice "alba", or point to a local .wav / .safetensors file
VOICE_SOURCE = "alba"

_LOCK = threading.Lock()
_MODEL: TTSModel | None = None
_VOICE_STATE = None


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
    """Yields ~80 ms float32 audio frames in real time on CPU (0 MB VRAM)."""
    clean = text.strip()
    if not clean:
        return

    with _LOCK:
        model, voice_state = _get_engine()
        sample_rate = model.sample_rate
        for frame in model.generate_audio_stream(voice_state, clean):
            samples = frame.detach().cpu().numpy().astype(np.float32).reshape(-1)
            if samples.size > 0:
                yield samples, sample_rate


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