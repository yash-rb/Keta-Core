import json
import re
import time
from pathlib import Path
from typing import Callable, Iterator
import requests
from modules.hands_mcp.tools import OLLAMA_TOOLS, execute_tool

PERSONA_PATH = Path(__file__).resolve().parents[2] / "docs" / "01_SOUL_AND_PERSONA.md"


class KetaBrain:
    """100% offline LLM brain with native Ollama tool-calling."""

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
        self.history: list[dict] = [
            {"role": "system", "content": self._load_system_prompt()}
        ]

    def _load_system_prompt(self) -> str:
        persona = PERSONA_PATH.read_text(encoding="utf-8") if PERSONA_PATH.exists() else ""
        if not persona:
            print(f"[Keta Brain] Warning: persona file not found at {PERSONA_PATH}")

        identity_and_voice = (
            "\n\n## Runtime Identity & Voice Rules\n"
            "- You are Keta, a local offline desktop AI assistant living directly on the user's Windows PC.\n"
            "- Use your available tools whenever the user asks for time, PC stats, opening apps, searching web/YouTube, saving notes, setting timers, or changing your avatar form.\n"
            "- Never invent system stats or pretend you opened an app without calling the tool.\n"
            "- Replies are spoken aloud via TTS. Keep answers crisp: 1 to 2 short conversational sentences.\n"
            "- Never use markdown, bullets, asterisks, or code fences.\n"
        )
        return persona + identity_and_voice

    def _build_options(self, num_predict: int = 90) -> dict:
        return {
            "num_ctx": self.num_ctx,
            "num_predict": num_predict,
            "temperature": 0.5,
        }

    def warmup(self) -> None:
        """Pre-loads weights at the exact num_ctx + tools schema and caches KV prefix."""
        t0 = time.perf_counter()
        payload = {
            "model": self.model,
            "messages": [self.history[0]],
            "tools": OLLAMA_TOOLS,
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

    def _stream_ollama(
        self,
        messages: list[dict],
        use_tools: bool = True,
    ) -> tuple[Iterator[str], list[dict]]:
        """Helper generator wrapper is handled inline in ask_stream_chunks."""
        raise NotImplementedError

    def ask_stream_chunks(
        self,
        user_text: str,
        on_ui_action: Callable[[str, str], None] | None = None,
    ) -> Iterator[str]:
        """Streams Ollama tokens; seamlessly executes local tools when requested."""
        self.history.append({"role": "user", "content": user_text})
        if len(self.history) > 9:
            self.history = [self.history[0]] + self.history[-8:]

        turn_messages = list(self.history)
        full_reply: list[str] = []

        def _stream_pass(msgs: list[dict], allow_tools: bool):
            payload = {
                "model": self.model,
                "messages": msgs,
                "stream": True,
                "think": False,
                "keep_alive": self.keep_alive,
                "options": self._build_options(num_predict=90),
            }
            if allow_tools:
                payload["tools"] = OLLAMA_TOOLS

            buf = ""
            first_chunk = True
            tool_calls: list[dict] = []

            with requests.post(self.url, json=payload, stream=True, timeout=90) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines(decode_unicode=True):
                    if not line:
                        continue
                    data = json.loads(line)
                    msg = data.get("message", {})

                    if msg.get("tool_calls"):
                        tool_calls.extend(msg["tool_calls"])

                    token = msg.get("content", "")
                    if token:
                        full_reply.append(token)
                        buf += token

                        if first_chunk and len(buf) >= 6 and re.search(r"[.!?,;:\n]\s*$", buf):
                            clean = re.sub(r"[*`#]+", "", buf).strip()
                            if clean:
                                yield ("text", clean)
                                first_chunk = False
                            buf = ""
                        elif len(buf) >= 18 and re.search(r"[.!?\n]\s*$", buf):
                            clean = re.sub(r"[*`#]+", "", buf).strip()
                            if clean:
                                yield ("text", clean)
                                first_chunk = False
                            buf = ""
                        elif len(buf) >= 100 and re.search(r"[,;:\s]$", buf):
                            clean = re.sub(r"[*`#]+", "", buf).strip()
                            if clean:
                                yield ("text", clean)
                                first_chunk = False
                            buf = ""

                    if data.get("done"):
                        load_s = data.get("load_duration", 0) / 1e9
                        prefill_s = data.get("prompt_eval_duration", 0) / 1e9
                        print(f"[Ollama] load={load_s:.2f}s | prefill={prefill_s:.2f}s")
                        break

            tail = re.sub(r"[*`#]+", "", buf).strip()
            if tail:
                yield ("text", tail)

            if tool_calls:
                yield ("tool_calls", tool_calls)

        pending_tools: list[dict] = []
        for kind, payload_item in _stream_pass(turn_messages, allow_tools=True):
            if kind == "text":
                yield payload_item
            elif kind == "tool_calls":
                pending_tools = payload_item

        if pending_tools:
            turn_messages.append({"role": "assistant", "content": "", "tool_calls": pending_tools})
            for call in pending_tools:
                fn = call.get("function", {})
                fn_name = fn.get("name", "")
                fn_args = fn.get("arguments", {})
                if isinstance(fn_args, str):
                    try:
                        fn_args = json.loads(fn_args)
                    except json.JSONDecodeError:
                        fn_args = {}
                result = execute_tool(fn_name, fn_args, on_ui_action=on_ui_action)
                print(f"[Keta Tool] {fn_name}({fn_args}) -> {result}")
                turn_messages.append(
                    {"role": "tool", "tool_name": fn_name, "content": result}
                )

            for kind, payload_item in _stream_pass(turn_messages, allow_tools=False):
                if kind == "text":
                    yield payload_item

        final_text = "".join(full_reply).strip()
        if final_text:
            self.history.append({"role": "assistant", "content": final_text})
