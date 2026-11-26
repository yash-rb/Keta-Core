import wave
from pathlib import Path
import numpy as np
import sounddevice as sd
from PyQt6.QtCore import QObject, QThread, pyqtSignal


class KetaBridge(QObject):
    state_changed = pyqtSignal(str)
    volume_changed = pyqtSignal(float)
    animation_triggered = pyqtSignal(str, float)  # (name, duration)

class AudioPlaybackWorker(QThread):
    """Plays a WAV file in a background thread and streams live volume levels to the UI."""

    def __init__(self, wav_path: str | Path, bridge: KetaBridge):
        super().__init__()
        self.wav_path = Path(wav_path)
        self.bridge = bridge
        self._stop_requested = False

    def stop(self):
        self._stop_requested = True

    def run(self):
        if not self.wav_path.exists():
            print(f"[mouth_tts] Audio file not found: {self.wav_path}")
            return

        self.bridge.state_changed.emit("speaking")

        try:
            with wave.open(str(self.wav_path), "rb") as wf:
                channels = wf.getnchannels()
                sample_width = wf.getsampwidth()
                sample_rate = wf.getframerate()

                if sample_width != 2:
                    raise ValueError(f"Expected 16-bit PCM WAV, got {sample_width * 8}-bit")

                # 20 ms chunks (~50 updates/sec for smooth orb lip-sync)
                chunk_frames = int(sample_rate * 0.02)

                with sd.RawOutputStream(
                    samplerate=sample_rate,
                    channels=channels,
                    dtype="int16",
                ) as stream:
                    while not self._stop_requested:
                        raw_bytes = wf.readframes(chunk_frames)
                        if not raw_bytes:
                            break

                        # Play audio chunk
                        stream.write(raw_bytes)

                        # Calculate normalized RMS amplitude for the UI orb
                        samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
                        if samples.size > 0:
                            rms = np.sqrt(np.mean(samples ** 2)) / 32768.0
                            # Boost speech dynamics slightly so normal talking hits 0.5 - 0.95
                            normalized = min(1.0, float(rms * 4.5))
                            self.bridge.audio_level_changed.emit(normalized)

        except Exception as exc:
            print(f"[mouth_tts] Playback error: {exc}")

        finally:
            self.bridge.audio_level_changed.emit(0.0)
            self.bridge.state_changed.emit("idle")
