from pathlib import Path
import numpy as np
import sounddevice as sd
import soundfile as sf
from PyQt6.QtCore import QObject, QThread, pyqtSignal


class KetaBridge(QObject):
    """Thread-safe signal bridge connecting background AI workers to KetaAvatar."""

    state_changed = pyqtSignal(str)
    audio_level_changed = pyqtSignal(float)
    engaged_changed = pyqtSignal(bool)
    animation_triggered = pyqtSignal(str)
    gesture_triggered = pyqtSignal(str, float, bool)


class AudioPlaybackWorker(QThread):
    """Plays WAV/MP3 audio in a background thread and streams live RMS volume to Keta."""

    def __init__(self, audio_path: str | Path, bridge: KetaBridge):
        super().__init__()
        self.audio_path = Path(audio_path)
        self.bridge = bridge
        self._stop_requested = False

    def stop(self):
        self._stop_requested = True

    def run(self):
        if not self.audio_path.exists():
            print(f"[mouth_tts] Audio file not found: {self.audio_path}")
            return

        self.bridge.state_changed.emit("speaking")

        try:
            with sf.SoundFile(str(self.audio_path), mode="r") as sf_file:
                sample_rate = sf_file.samplerate
                channels = sf_file.channels
                chunk_frames = int(sample_rate * 0.02)

                with sd.OutputStream(
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="float32",
                ) as stream:
                    while not self._stop_requested:
                        block = sf_file.read(chunk_frames, dtype="float32", always_2d=True)
                        if block.size == 0:
                            break

                        stream.write(block)
                        rms = float(np.sqrt(np.mean(block ** 2)))
                        normalized = min(1.0, rms * 4.5)
                        self.bridge.audio_level_changed.emit(normalized)

        except Exception as exc:
            print(f"[mouth_tts] Playback error: {exc}")

        finally:
            self.bridge.audio_level_changed.emit(0.0)
            self.bridge.state_changed.emit("active")