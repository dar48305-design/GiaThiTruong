#!/usr/bin/env python3
"""Generate unified MP3 news bulletin & per-card summary clips using vi-VN-HoaiMyNeural."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from fetch_prices import normalize_for_speech

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "docs" / "data.json"
AUDIO_DIR = ROOT / "docs" / "audio"
VOICE = "vi-VN-HoaiMyNeural"
RATE = "+8%"


async def gen_edge_tts(text: str, out_path: Path) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=text, voice=VOICE, rate=RATE)
    await comm.save(str(out_path))


def gen_gtts(text: str, out_path: Path) -> None:
    from gtts import gTTS

    tts = gTTS(text=text, lang="vi", slow=False)
    tts.save(str(out_path))


def synthesize_one(key: str, raw_text: str, out_path: Path) -> bool:
    text = normalize_for_speech(raw_text)
    if not text:
        print(f"[SKIP] {key}: empty text")
        return False
    print(f"[TTS {key}] {text}")
    tmp_path = out_path.with_suffix(".tmp.mp3")

    try:
        asyncio.run(gen_edge_tts(text, tmp_path))
        if tmp_path.exists() and tmp_path.stat().st_size > 1500:
            tmp_path.replace(out_path)
            print(f"[OK] {key} edge-tts ({VOICE}, {RATE}) -> {out_path.name} ({out_path.stat().st_size} bytes)")
            return True
    except Exception as e:
        print(f"[WARN] {key} edge-tts failed: {e}", file=sys.stderr)

    try:
        gen_gtts(text, tmp_path)
        if tmp_path.exists() and tmp_path.stat().st_size > 1500:
            tmp_path.replace(out_path)
            print(f"[OK] {key} gTTS fallback -> {out_path.name} ({out_path.stat().st_size} bytes)")
            return True
    except Exception as e:
        print(f"[WARN] {key} gTTS fallback failed: {e}", file=sys.stderr)

    if tmp_path.exists():
        tmp_path.unlink(missing_ok=True)
    if out_path.exists():
        print(f"[WARN] {key}: kept previous {out_path.name}")
        return True
    return False


def main() -> int:
    if not DATA_PATH.exists():
        print(f"Missing {DATA_PATH}", file=sys.stderr)
        return 1
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    cards = data.get("card_summaries") or {}
    targets = [
        ("bulletin", data.get("bulletin_text") or "", AUDIO_DIR / "bulletin.mp3", True),
        ("gold", cards.get("gold") or "", AUDIO_DIR / "gold.mp3", False),
        ("dragon_fruit", cards.get("dragon_fruit") or "", AUDIO_DIR / "dragon_fruit.mp3", False),
        ("rice", cards.get("rice") or "", AUDIO_DIR / "rice.mp3", False),
        ("cup_dien", cards.get("cup_dien") or "", AUDIO_DIR / "cup_dien.mp3", False),
    ]

    failed_required = False
    for key, text, out_path, required in targets:
        ok = synthesize_one(key, text, out_path)
        if required and not ok:
            failed_required = True

    return 1 if failed_required else 0


if __name__ == "__main__":
    raise SystemExit(main())
