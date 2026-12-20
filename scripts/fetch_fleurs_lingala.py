"""Fetch a small Lingala baseline set from Google FLEURS (CC-BY-4.0, no login).

Streams the FLEURS `ln_cd` audio archive from Hugging Face and stops as soon as
it has N clips, one per distinct sentence, so you download a fraction of the
481 MB archive. Writes clips plus a manifest.csv in the format that
stt-benchmark/scripts/import_samples.py reads:

    audio,text
    clips/<file>.wav,"<human transcription>"

Usage (stdlib only, any Python 3.9+):
    python scripts/fetch_fleurs_lingala.py                 # 50 clips -> data/fleurs_ln
    python scripts/fetch_fleurs_lingala.py --n 20 --out data/fleurs_ln_small
"""

import argparse
import csv
import io
import tarfile
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/datasets/google/fleurs/resolve/main/data/ln_cd"
SAMPLE_RATE = 16_000


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=50, help="number of clips to keep")
    p.add_argument("--split", default="test", choices=["test", "dev", "train"])
    p.add_argument("--out", type=Path, default=Path("data/fleurs_ln"))
    p.add_argument("--max-seconds", type=float, default=20.0, help="skip longer clips")
    args = p.parse_args()

    # TSV columns: sentence id, wav name, raw transcription, normalized, phonemes, num_samples, gender
    tsv = urllib.request.urlopen(f"{BASE}/{args.split}.tsv").read().decode("utf-8")
    meta = {}
    for line in tsv.splitlines():
        cols = line.split("\t")
        if len(cols) >= 7:
            meta[cols[1]] = {"sid": cols[0], "text": cols[2], "secs": int(cols[5]) / SAMPLE_RATE, "gender": cols[6]}

    clips = args.out / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    seen, rows = set(), []

    print(f"Streaming {args.split}.tar.gz until {args.n} clips are found...")
    with urllib.request.urlopen(f"{BASE}/audio/{args.split}.tar.gz") as resp, tarfile.open(fileobj=resp, mode="r|gz") as tar:
        for member in tar:
            name = Path(member.name).name  # never trust archive paths
            m = meta.get(name)
            if not member.isfile() or m is None or m["sid"] in seen or m["secs"] > args.max_seconds:
                continue
            (clips / name).write_bytes(tar.extractfile(member).read())
            seen.add(m["sid"])
            rows.append({"audio": f"clips/{name}", "text": m["text"], "seconds": f"{m['secs']:.1f}", "gender": m["gender"]})
            print(f"  [{len(rows)}/{args.n}] {name} ({m['secs']:.1f}s)")
            if len(rows) >= args.n:
                break

    with (args.out / "manifest.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["audio", "text", "seconds", "gender"])
        w.writeheader()
        w.writerows(rows)
    (args.out / "ATTRIBUTION.txt").write_text(
        "Audio and transcriptions: FLEURS (Conneau et al., 2022), Lingala ln_cd config,\n"
        "https://huggingface.co/datasets/google/fleurs, licensed CC-BY-4.0.\n"
        "Subset selected by scripts/fetch_fleurs_lingala.py; files unmodified.\n",
        encoding="utf-8",
    )
    total = sum(float(r["seconds"]) for r in rows)
    print(f"Wrote {len(rows)} clips ({total / 60:.1f} min of audio) and {args.out / 'manifest.csv'}")


if __name__ == "__main__":
    main()
