import os
import time
from pathlib import Path
from dotenv import load_dotenv
from google import genai

load_dotenv()

PERSONA_PATH = Path(__file__).resolve().parents[2] / "docs" / "01_SOUL_AND_PERSONA.md"

# Ordered from fastest/least congested to heaviest fallback
DEFAULT_MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
]


class KetaBrain:
    """Modular LLM brain using the Gemini Interactions API with 503 retry & model fallback."""

    def __init__(self, models: list[str] | None = None):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("Missing GEMINI_API_KEY in .env")

        self.client = genai.Client(api_key=api_key)
        self.models = models or DEFAULT_MODEL_CHAIN
        self.system_prompt = self._load_system_prompt()
        self.last_interaction_id: str | None = None
        self._active_model: str | None = None

    def _load_system_prompt(self) -> str:
        persona = PERSONA_PATH.read_text(encoding="utf-8") if PERSONA_PATH.exists() else ""
        voice_rules = (
            "\n\n## Runtime Voice Output Rules\n"
            "- Replies are spoken aloud through TTS. Keep responses crisp (1-3 short sentences unless asked for detail).\n"
            "- Never use markdown bullets, asterisks, or code fences in spoken answers.\n"
        )
        return persona + voice_rules

    def ask(self, user_text: str) -> str:
        last_error: Exception | None = None

        for model_name in self.models:
            # One quick retry per model for brief 503 hiccups
            for attempt in range(2):
                try:
                    kwargs = {
                        "model": model_name,
                        "input": user_text,
                        "system_instruction": self.system_prompt,
                        "generation_config": {"thinking_level": "low"},
                    }
                    # Only chain previous_interaction_id when staying on the same model
                    if self.last_interaction_id and self._active_model == model_name:
                        kwargs["previous_interaction_id"] = self.last_interaction_id

                    interaction = self.client.interactions.create(**kwargs)
                    self.last_interaction_id = interaction.id
                    self._active_model = model_name
                    return (interaction.output_text or "").strip()

                except Exception as exc:
                    last_error = exc
                    err_str = str(exc)
                    is_transient = any(code in err_str for code in ("503", "UNAVAILABLE", "service_unavailable", "429"))
                    if is_transient:
                        print(f"[Keta Brain] {model_name} busy (attempt {attempt + 1}), retrying/falling back...")
                        time.sleep(0.8 * (attempt + 1))
                        continue
                    # Non-transient error (e.g., bad parameter/model) -> try next model immediately
                    break

        raise RuntimeError(f"All Gemini models failed. Last error: {last_error}")