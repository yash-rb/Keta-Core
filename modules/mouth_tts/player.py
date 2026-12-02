import queue
import threading
import time
import traceback
from pathlib import Path
import numpy as np
import sounddevice as sd
import soundfile as sf
from modules.mouth_tts.tts_engine import synthesize_chunk_stream
from PyQt6.QtCore import QObject, QThread, pyqtSignal


class KetaBridge(QObject):
    """Thread-safe signal bridge connecting background AI workers to KetaAvatar."""

    state_changed = pyqtSignal(str)
    audio_level_changed = pyqtSignal(float)
    engaged_changed = pyqtSignal(bool)
    animation_triggered = pyqtSignal(str)
    gesture_triggered = pyqtSignal(str, float, bool)


class AudioPlaybackWorker(QThread):
    """Plays a single WAV/MP3 file in a background thread with live RMS volume."""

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
                        self.bridge.audio_level_changed.emit(min(1.0, rms * 4.5))
        except Exception:
            traceback.print_exc()
        finally:
            self.bridge.audio_level_changed.emit(0.0)
            self.bridge.state_changed.emit("active")


class LivePipelineWorker(QThread):
    """Overlaps Ollama token streaming, Kokoro synthesis, and live RMS playback."""

    def __init__(self, user_text: str, brain, bridge: KetaBridge):
        super().__init__()
        self.user_text = user_text
        self.brain = brain
        self.bridge = bridge
        self._stop_requested = False

    def stop(self):
        self._stop_requested = True

    def run(self):
        stream = None
        try:
        

            self.bridge.engaged_changed.emit(True)
            self.bridge.state_changed.emit("active")
            self.bridge.gesture_triggered.emit("thinking", 4.0, True)

            text_q: queue.Queue[str | None] = queue.Queue(maxsize=4)
            audio_q: queue.Queue[tuple[np.ndarray, int] | None] = queue.Queue(maxsize=24)
            t0 = time.perf_counter()

            def put_safe(q: queue.Queue, item):
                while not self._stop_requested:
                    try:
                        q.put(item, timeout=0.1)
                        return
                    except queue.Full:
                        continue
                    
            def handle_ui_action(kind: str, value: str):
                if kind == "state":
                    self.bridge.state_changed.emit(value)
                elif kind == "animation":
                    self.bridge.animation_triggered.emit(value)
                    
            def llm_producer():
                first_logged = False
                try:
                    for chunk in self.brain.ask_stream_chunks(
                        self.user_text, on_ui_action=handle_ui_action
                    ):
                        if self._stop_requested:
                            break
                        if not first_logged:
                            print(f"[Timing] First LLM clause in {time.perf_counter() - t0:.2f}s")
                            first_logged = True
                        print(f"[Keta] {chunk}")
                        put_safe(text_q, chunk)
                except Exception:
                    print("[Keta Brain Error]")
                    traceback.print_exc()
                finally:
                    try:
                        text_q.put(None, timeout=0.2)
                    except queue.Full:
                        pass

            def tts_producer():
             first_logged = False
             try:
                 while not self._stop_requested:
                     try:
                         chunk = text_q.get(timeout=0.1)
                     except queue.Empty:
                         continue
                     if chunk is None:
                         break
                     t_tts = time.perf_counter()
                     for audio in synthesize_chunk_stream(chunk):
                         if self._stop_requested:
                             break
                         if not first_logged:
                             print(
                                 f"[Timing] Pocket TTS first frame took {time.perf_counter() - t_tts:.2f}s "
                                 f"(total wait: {time.perf_counter() - t0:.2f}s)"
                             )
                             first_logged = True
                         put_safe(audio_q, audio)
             except Exception:
                 print("[mouth_tts Synthesis Error]")
                 traceback.print_exc()
             finally:
                 try:
                     audio_q.put(None, timeout=0.2)
                 except queue.Full:
                     pass


            threading.Thread(target=llm_producer, daemon=True).start()
            threading.Thread(target=tts_producer, daemon=True).start()

            speaking_started = False
            while not self._stop_requested:
                try:
                    item = audio_q.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    break

                samples, sample_rate = item
                
                if not speaking_started:
                    self.bridge.state_changed.emit("speaking")
                    speaking_started = True

                if stream is None:
                    stream = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32")
                    stream.start()

                chunk_frames = int(sample_rate * 0.02)
                for idx in range(0, len(samples), chunk_frames):
                    if self._stop_requested:
                        break
                    block = samples[idx : idx + chunk_frames]
                    stream.write(block.reshape(-1, 1))
                    rms = float(np.sqrt(np.mean(block ** 2)))
                    self.bridge.audio_level_changed.emit(min(1.0, rms * 4.5))

        except Exception:
            print("[LivePipeline Error]")
            traceback.print_exc()
        finally:
            if stream is not None:
                stream.stop()
                stream.close()
            self.bridge.audio_level_changed.emit(0.0)
            self.bridge.state_changed.emit("active")
