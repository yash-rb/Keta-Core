import sys
import tempfile
from pathlib import Path
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import QApplication

from body_ui.keta_canvas import KetaAvatar
from modules.brain.llm_engine import KetaBrain
from modules.mouth_tts.player import KetaBridge, AudioPlaybackWorker
from modules.mouth_tts.tts_engine import synthesize_speech


class ConversationWorker(QThread):
    """Runs LLM reasoning + TTS synthesis off the UI thread."""

    audio_ready = pyqtSignal(str)

    def __init__(self, user_text: str, brain: KetaBrain, bridge: KetaBridge):
        super().__init__()
        self.user_text = user_text
        self.brain = brain
        self.bridge = bridge

    def run(self):
        self.bridge.engaged_changed.emit(True)
        self.bridge.state_changed.emit("active")
        self.bridge.gesture_triggered.emit("thinking", 4.0, True)

        try:
            reply = self.brain.ask(self.user_text)
            print(f"[Keta] {reply}")

            out_file = Path(tempfile.gettempdir()) / "keta_reply.mp3"
            synthesize_speech(reply, out_file)
            self.audio_ready.emit(str(out_file))
        except Exception as exc:
            print(f"[Keta Brain Error] {exc}")


def main():
    app = QApplication(sys.argv)

    keta = KetaAvatar()
    keta.show()

    bridge = KetaBridge()
    bridge.state_changed.connect(keta.set_state)
    bridge.audio_level_changed.connect(keta.set_audio_level)
    bridge.engaged_changed.connect(keta.set_engaged)
    bridge.animation_triggered.connect(keta.trigger_animation)
    bridge.gesture_triggered.connect(keta.trigger_gesture)

    brain = KetaBrain()
    active_workers = {}

    def play_reply(audio_path: str):
        if "audio" in active_workers and active_workers["audio"].isRunning():
            active_workers["audio"].stop()
            active_workers["audio"].wait()

        player = AudioPlaybackWorker(audio_path, bridge)
        active_workers["audio"] = player
        player.start()

    def handle_user_prompt(text: str):
        print(f"[You] {text}")
        worker = ConversationWorker(text, brain, bridge)
        worker.audio_ready.connect(play_reply)
        active_workers["brain"] = worker
        worker.start()

    keta.prompt_submitted.connect(handle_user_prompt)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
