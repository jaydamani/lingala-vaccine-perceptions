"""Synthesize a small Lingala vaccine-topic test set with ElevenLabs TTS.

A cross-check on FLEURS, which is Google's own dataset. The reference text is
exactly what we send to TTS, so it's correct by construction.

    python scripts/make_tts_lingala.py   # needs ELEVENLABS_API_KEY (read from .env)

Writes data/tts_ln/clips/*.mp3 and data/tts_ln/manifest.csv.
"""

import csv
import json
import os
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "tts_ln"
MODEL = "eleven_v4_turbo"  # cheapest v4: half the credits of eleven_v4
VOICES = ["JBFqnCBsd6RMkjVDRZzb", "EXAVITQu4vr4xnSDxMaL"]  # premade voices, alternated

# ponytail: written by a non-native speaker; fine for STT scoring since the audio says exactly this text.
SENTENCES = [
    "Mbote, nazali kobenga yo mpo na kotuna yo mituna mike na ntina ya mangwele.",
    "Ozwaki mangwele ya bokono ya COVID-19?",
    "Bato mingi na quartier na biso balingaka te kozwa mangwele.",
    "Nazali kobanga ete mangwele ekoki kopesa ngai bokono.",
    "Monganga alobaki ete mangwele ebatelaka bana mpo na bokono ya rougeole.",
    "Mama na ngai akendaki na lopitalo mpo bana na ye bazwa mangwele.",
    "Soki mangwele ezali ofele, nakozwa yango na esengo.",
    "Bato basusu balobaka ete mangwele ezali na ntina te.",
    "Je pense que le vaccin ezali malamu, kasi nazali na mituna.",
    "Bapanzaka nsango ya lokuta na WhatsApp na ntina ya mangwele.",
]


def api_key() -> str:
    if key := os.environ.get("ELEVENLABS_API_KEY"):
        return key
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("ELEVENLABS_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("ELEVENLABS_API_KEY not set")


def main() -> None:
    key = api_key()
    (OUT / "clips").mkdir(parents=True, exist_ok=True)
    rows = []
    for i, text in enumerate(SENTENCES, 1):
        path = OUT / "clips" / f"{i:02d}.mp3"
        if not path.exists():
            req = urllib.request.Request(
                f"https://api.elevenlabs.io/v1/text-to-speech/{VOICES[i % len(VOICES)]}"
                "?output_format=mp3_44100_128",
                data=json.dumps({"text": text, "model_id": MODEL}).encode(),
                headers={"xi-api-key": key, "Content-Type": "application/json"},
            )
            path.write_bytes(urllib.request.urlopen(req).read())
        rows.append({"audio": f"clips/{path.name}", "text": text})
        print(path.name, text)
    with (OUT / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["audio", "text"])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
