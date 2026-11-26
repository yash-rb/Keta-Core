import sys
from pathlib import Path
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from body_ui.keta_canvas import KetaAvatar
from modules.mouth_tts.player import KetaBridge, AudioPlaybackWorker


def main():
    app = QApplication(sys.argv)

    # 1. Initialize Keta's translucent desktop orb
    keta = KetaAvatar()
    keta.show()

    # 2. Wire thread-safe signal bridge to the UI
    bridge = KetaBridge()
    bridge.state_changed.connect(keta.set_state)
    bridge.audio_level_changed.connect(keta.set_audio_level)
    bridge.animation_triggered.connect(keta.trigger_animation)

    # 3. Test playback 1 second after launch if test_voice.wav exists
    test_wav = Path(__file__).parent / "test_voice.wav"
    worker_holder = {}

    def trigger_test_speech():
        if test_wav.exists():
            print(f"Speaking: {test_wav.name}")
            worker = AudioPlaybackWorker(test_wav, bridge)
            worker_holder["current"] = worker  # Keep reference alive during playback
            worker.start()
        else:
            print("Drop a 16-bit WAV file named 'test_voice.wav' in Keta-Core/ to test live sync.")

    QTimer.singleShot(1000, trigger_test_speech)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
