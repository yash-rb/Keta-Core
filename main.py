import sys
import threading
import traceback
from PyQt6.QtWidgets import QApplication

from body_ui.keta_canvas import KetaAvatar
from modules.brain.llm_engine import KetaBrain
from modules.mouth_tts.player import KetaBridge, LivePipelineWorker
from modules.mouth_tts.tts_engine import warmup_tts

# Ensure PyQt6 slots always print tracebacks to the terminal instead of failing silently
sys.excepthook = traceback.print_exception


def main():
    app = QApplication(sys.argv)
    brain = KetaBrain()
    # Pre-warm Kokoro in the background so reply #1 has no cold-start delay
    threading.Thread(target=brain.warmup, daemon=True).start()
    threading.Thread(target=warmup_tts, daemon=True).start()

    keta = KetaAvatar()
    keta.show()

    bridge = KetaBridge()
    bridge.state_changed.connect(keta.set_worker_state)
    bridge.audio_level_changed.connect(keta.set_audio_level)
    bridge.engaged_changed.connect(keta.set_engaged)
    bridge.animation_triggered.connect(keta.trigger_animation)
    bridge.gesture_triggered.connect(keta.trigger_gesture)

    brain = KetaBrain()

    threading.Thread(target=brain.warmup, daemon=True).start()

    active_workers = {}

    def handle_user_prompt(text: str):
        print(f"[You] {text}")
        if "pipeline" in active_workers and active_workers["pipeline"].isRunning():
            active_workers["pipeline"].stop()
            active_workers["pipeline"].wait(1500)

        worker = LivePipelineWorker(text, brain, bridge)
        active_workers["pipeline"] = worker
        worker.start()

    keta.prompt_submitted.connect(handle_user_prompt)

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
