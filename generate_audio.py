#!/usr/bin/env python3
"""Generate MP3 news bulletin audio from docs/data.json using normalized spoken miền Tây Vietnamese."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from fetch_prices import normalize_for_speech

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "docs" / "data.json"
OUT_PATH = ROOT / "docs" / "audio" / "bulletin.mp3"
VOICE = "vi-VN-HoaiMyNeural"
RATE = "-6%"


async def gen_edge_tts(text: str, out_path: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=VOICE, rate=RATE)
    await comm.save(str(out_path))


def gen_gtts(text: str, out_path: Path) -> None:
    from gtts import gTTS

    tts = gTTS(text=text, lang="vi", slow=False)
    tts.save(str(out_path))


def main() -> int:
    if not DATA_PATH.exists():
        print(f"Missing {DATA_PATH}", file=sys.stderr)
        return 1
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    raw_text = (data.get("bulletin_text") or "").strip()
    if not raw_text:
        print("Empty bulletin_text", file=sys.stderr)
        return 1
    text = normalize_for_speech(raw_text)
    print(f"[TTS TEXT] {text}")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = OUT_PATH.with_suffix(".tmp.mp3")

    try:
        asyncio.run(gen_edge_tts(text, tmp_path))
        if tmp_path.exists() and tmp_path.stat().st_size > 2000:
            tmp_path.replace(OUT_PATH)
            print(f"[OK] edge-tts ({VOICE}, {RATE}) -> {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")
            return 0
    except Exception as e:
        print(f"[WARN] edge-tts failed: {e}", file=sys.stderr)

    try:
        gen_gtts(text, tmp_path)
        if tmp_path.exists() and tmp_path.stat().st_size > 2000:
            tmp_path.replace(OUT_PATH)
            print(f"[OK] gTTS fallback -> {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")
            return 0
    except Exception as e:
        print(f"[WARN] gTTS fallback failed: {e}", file=sys.stderr)

    if tmp_path.exists():
        tmp_path.unlink(missing_ok=True)
    if OUT_PATH.exists():
        print("[WARN] Kept previous bulletin.mp3")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
