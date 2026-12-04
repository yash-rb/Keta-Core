import datetime
import os
import subprocess
import threading
import urllib.parse
import webbrowser
from memory.memory_store import get_memory_store
from pathlib import Path
from typing import Callable

try:
    import psutil
except ImportError:
    psutil = None

PROJECT_ROOT = Path(__file__).resolve().parents[2]
NOTES_PATH = PROJECT_ROOT / "memory" / "notes.md"

# Safe Windows app launcher allowlist
APP_MAP = {
    "chrome": "chrome",
    "edge": "msedge",
    "notepad": "notepad",
    "calculator": "calc",
    "calc": "calc",
    "explorer": "explorer",
    "files": "explorer",
    "vscode": "code",
    "code": "code",
    "terminal": "wt",
    "powershell": "powershell",
    "task manager": "taskmgr",
    "settings": "ms-settings:",
    "spotify": "spotify:",
}

# Compact Ollama tool schemas (kept short so 2B models stay fast inside num_ctx=2048)
OLLAMA_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_time_and_date",
            "description": "Get the current local time, day, and date.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_system_stats",
            "description": "Get current Windows PC CPU, RAM, and battery usage.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "open_app",
            "description": "Open a Windows app such as chrome, notepad, calculator, vscode, explorer, terminal, settings, or spotify.",
            "parameters": {
                "type": "object",
                "properties": {
                    "app_name": {
                        "type": "string",
                        "description": "Name of the app to open",
                    }
                },
                "required": ["app_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": "Open a Google or YouTube search in the default browser.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "site": {
                        "type": "string",
                        "enum": ["google", "youtube"],
                        "description": "Search engine to open",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_note",
            "description": "Save a quick timestamped note or reminder text to Keta's local notes file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "note": {"type": "string", "description": "Text to save"}
                },
                "required": ["note"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_timer",
            "description": "Set a countdown timer in minutes or seconds.",
            "parameters": {
                "type": "object",
                "properties": {
                    "seconds": {
                        "type": "integer",
                        "description": "Total duration in seconds",
                    },
                    "label": {
                        "type": "string",
                        "description": "Short label for the timer",
                    },
                },
                "required": ["seconds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "control_avatar",
            "description": "Change Keta's visual form (badge, active, card, emo_robot, retro_tv) or trigger a spin animation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mode": {
                        "type": "string",
                        "enum": [
                            "badge",
                            "active",
                            "card",
                            "emo_robot",
                            "retro_tv",
                            "spin_360",
                        ],
                    }
                },
                "required": ["mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_fact",
            "description": "Permanently remember a fact, preference, name, or goal about Yash across restarts.",
            "parameters": {
                "type": "object",
                "properties": {
                    "key": {
                        "type": "string",
                        "description": "Short topic key, e.g. favorite_editor, exam_subject, mic_model",
                    },
                    "value": {
                        "type": "string",
                        "description": "The fact to store",
                    },
                },
                "required": ["key", "value"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memory",
            "description": "Search Keta's long-term memory and past chats for a specific topic.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Topic or keywords to look up",
                    }
                },
                "required": ["query"],
            },
        },
    },
]


def _get_time_and_date() -> str:
    now = datetime.datetime.now()
    return now.strftime("%A, %d %B %Y, %I:%M %p")


def _get_system_stats() -> str:
    if psutil is None:
        return "psutil is not installed. Run pip install psutil."
    cpu = psutil.cpu_percent(interval=0.2)
    ram = psutil.virtual_memory()
    parts = [
        f"CPU {cpu:.0f}%",
        f"RAM {ram.percent:.0f}% ({ram.used / (1024**3):.1f} of {ram.total / (1024**3):.1f} GB)",
    ]
    battery = psutil.sensors_battery()
    if battery is not None:
        plug = "plugged in" if battery.power_plugged else "on battery"
        parts.append(f"Battery {battery.percent:.0f}% ({plug})")
    return ", ".join(parts)


def _open_app(app_name: str) -> str:
    key = app_name.strip().lower()
    target = APP_MAP.get(key)
    if not target:
        return f"App '{app_name}' is not in my safe launcher list yet."
    try:
        if target.endswith(":"):
            os.startfile(target)
        else:
            subprocess.Popen(f"start {target}", shell=True)
        return f"Opened {key}."
    except Exception as exc:
        return f"Could not open {key}: {exc}"


def _web_search(query: str, site: str = "google") -> str:
    encoded = urllib.parse.quote_plus(query.strip())
    if site == "youtube":
        url = f"https://www.youtube.com/results?search_query={encoded}"
    else:
        url = f"https://www.google.com/search?q={encoded}"
    webbrowser.open(url)
    return f"Opened {site} search for '{query}'."


def _save_note(note: str) -> str:
    NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with NOTES_PATH.open("a", encoding="utf-8") as f:
        f.write(f"- [{stamp}] {note.strip()}\n")
    return f"Saved note to {NOTES_PATH.name}."


def _set_timer(
    seconds: int,
    label: str = "Timer",
    on_ui_action: Callable[[str, str], None] | None = None,
) -> str:
    secs = max(1, min(int(seconds), 86400))

    def _done():
        print(f"\a[Keta Timer] Done: {label} ({secs}s)")
        if on_ui_action:
            on_ui_action("animation", "spin_360")

    t = threading.Timer(secs, _done)
    t.daemon = True
    t.start()
    if secs >= 60 and secs % 60 == 0:
        return f"Timer set for {secs // 60} minute(s) ({label})."
    return f"Timer set for {secs} seconds ({label})."


def execute_tool(
    name: str,
    arguments: dict,
    on_ui_action: Callable[[str, str], None] | None = None,
) -> str:
    args = arguments or {}
    if name == "get_time_and_date":
        return _get_time_and_date()
    if name == "get_system_stats":
        return _get_system_stats()
    if name == "open_app":
        return _open_app(str(args.get("app_name", "")))
    if name == "web_search":
        return _web_search(str(args.get("query", "")), str(args.get("site", "google")))
    if name == "save_note":
        return _save_note(str(args.get("note", "")))
    if name == "set_timer":
        return _set_timer(
            int(args.get("seconds", 10)),
            str(args.get("label", "Timer")),
            on_ui_action=on_ui_action,
        )
    if name == "control_avatar":
        mode = str(args.get("mode", "active"))
        if on_ui_action:
            if mode == "spin_360":
                on_ui_action("animation", "spin_360")
            else:
                on_ui_action("state", mode)
        return f"Switched Keta avatar to {mode}."
    
    if name == "remember_fact":
        store = get_memory_store()
        return store.save_fact(str(args.get("key", "")), str(args.get("value", "")))
    if name == "recall_memory":
        store = get_memory_store()
        hits = store.search_memories(str(args.get("query", "")), limit=3)
        return " | ".join(hits) if hits else "No matching memory found."
    
    return f"Unknown tool: {name}"