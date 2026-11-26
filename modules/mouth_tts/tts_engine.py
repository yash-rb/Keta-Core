import asyncio
from pathlib import Path
import edge_tts

# Swap between "en-IN-PrabhatNeural" or "en-US-AndrewMultilingualNeural"
DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"


async def _generate(text: str, out_path: Path, voice: str):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(str(out_path))


def synthesize_speech(text: str, out_path: str | Path, voice: str = DEFAULT_VOICE) -> Path:
    """Generates a speech audio file from text using edge-tts (0 MB VRAM)."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(_generate(text, target, voice))
    return target
