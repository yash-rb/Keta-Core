import json
import re
import time
from pathlib import Path
from typing import Iterator
import requests

PERSONA_PATH = Path(__file__).resolve().parents[2] / "docs" / "01_SOUL_AND_PERSONA.md"


class KetaBrain:
    """100% offline LLM brain powered by local Ollama."""

    def __init__(
        self,
        model: str = "qwen3.5:2b-q4_K_M",
        base_url: str = "http://localhost:11434",
        num_ctx: int = 2048,
        keep_alive: str = "15m",
    ):
        self.model = model
        self.url = f"{base_url}/api/chat"
        self.num_ctx = num_ctx
        self.keep_alive = keep_alive
        self.history: list[dict[str, str]] = [
            {"role": "system", "content": self._load_system_prompt()}
        ]

    def _load_system_prompt(self) -> str:
        persona = PERSONA_PATH.read_text(encoding="utf-8") if PERSONA_PATH.exists() else ""
        if not persona:
            print(f"[Keta Brain] Warning: persona file not found at {PERSONA_PATH}")

        identity_and_voice = (
            "\n\n## Runtime Identity & Voice Rules\n"
            "- You are Keta, a local offline desktop AI assistant living directly on the user's Windows PC.\n"
            "- Never mention Alibaba Cloud, ChatGPT API, or web browsers unless the user asks.\n"
            "- Replies are spoken aloud via TTS. Keep answers crisp: 1 to 2 short conversational sentences.\n"
            "- Never use markdown, bullets, asterisks, or code fences.\n"
        )
        return persona + identity_and_voice

    def _build_options(self, num_predict: int = 80) -> dict:
        return {
            "num_ctx": self.num_ctx,
            "num_predict": num_predict,
            "temperature": 0.7,
        }

    def warmup(self) -> None:
        """Pre-loads weights at the exact num_ctx and caches the system prompt KV prefix."""
        t0 = time.perf_counter()
        payload = {
            "model": self.model,
            "messages": [self.history[0]],
            "stream": False,
            "think": False,
            "keep_alive": self.keep_alive,
            "options": self._build_options(num_predict=1),
        }
        try:
            resp = requests.post(self.url, json=payload, timeout=45)
            resp.raise_for_status()
            data = resp.json()
            load_s = data.get("load_duration", 0) / 1e9
            prefill_s = data.get("prompt_eval_duration", 0) / 1e9
            print(
                f"[Keta Brain] Ready in {time.perf_counter() - t0:.2f}s "
                f"(load={load_s:.2f}s, sys_prefill={prefill_s:.2f}s, ctx={self.num_ctx})"
            )
        except Exception as exc:
            print(f"[Keta Brain] Warmup skipped: {exc}")

    def ask(self, user_text: str) -> str:
        self.history.append({"role": "user", "content": user_text})
        if len(self.history) > 9:
            self.history = [self.history[0]] + self.history[-8:]

        payload = {
            "model": self.model,
            "messages": self.history,
            "stream": False,
            "think": False,
            "keep_alive": self.keep_alive,
            "options": self._build_options(num_predict=80),
        }

        resp = requests.post(self.url, json=payload, timeout=90)
        resp.raise_for_status()
        reply = resp.json()["message"]["content"].strip()
        self.history.append({"role": "assistant", "content": reply})
        return reply

    def ask_stream_chunks(self, user_text: str) -> Iterator[str]:
        """Streams Ollama tokens and flushes the first short clause immediately."""
        self.history.append({"role": "user", "content": user_text})
        if len(self.history) > 9:
            self.history = [self.history[0]] + self.history[-8:]

        payload = {
            "model": self.model,
            "messages": self.history,
            "stream": True,
            "think": False,
            "keep_alive": self.keep_alive,
            "options": self._build_options(num_predict=80),
        }

        full_reply: list[str] = []
        buf = ""
        first_chunk = True

        with requests.post(self.url, json=payload, stream=True, timeout=90) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines(decode_unicode=True):
                if not line:
                    continue
                data = json.loads(line)
                token = data.get("message", {}).get("content", "")
                if token:
                    full_reply.append(token)
                    buf += token

                    if first_chunk and len(buf) >= 10 and re.search(r"[.!?,;:\n]\s*$", buf):
                        clean = re.sub(r"[*`#]+", "", buf).strip()
                        if clean:
                            yield clean
                            first_chunk = False
                        buf = ""
                    elif len(buf) >= 18 and re.search(r"[.!?\n]\s*$", buf):
                        clean = re.sub(r"[*`#]+", "", buf).strip()
                        if clean:
                            yield clean
                            first_chunk = False
                        buf = ""
                    elif len(buf) >= 100 and re.search(r"[,;:\s]$", buf):
                        clean = re.sub(r"[*`#]+", "", buf).strip()
                        if clean:
                            yield clean
                            first_chunk = False
                        buf = ""

                if data.get("done"):
                    load_s = data.get("load_duration", 0) / 1e9
                    prefill_s = data.get("prompt_eval_duration", 0) / 1e9
                    print(f"[Ollama] load={load_s:.2f}s | prefill={prefill_s:.2f}s")
                    break

        tail = re.sub(r"[*`#]+", "", buf).strip()
        if tail:
            yield tail

        final_text = "".join(full_reply).strip()
        if final_text:
            self.history.append({"role": "assistant", "content": final_text})
