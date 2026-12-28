"""Measure local Korean transcription on private WAV clips. Print only aggregate metrics."""
import argparse
import json
import math
import statistics
import sys
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import local_whisper


def normalize(text):
    return "".join(c for c in unicodedata.normalize("NFC", text).casefold() if c.isalnum())


def score(rows, transcribe, root):
    root = root.resolve()
    elapsed = []
    matched = 0
    for row in rows:
        wanted = [normalize(x) for x in row["facts"]]
        if not wanted or not all(wanted):
            raise ValueError("missing reference facts")
        path = (root / row["file"]).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() != ".wav":
            raise ValueError("expected a local WAV next to the manifest")
        blob = path.read_bytes()
        start = time.perf_counter()
        result = normalize(transcribe(blob))
        elapsed.append(round((time.perf_counter() - start) * 1000))
        matched += all(x in result for x in wanted)
    if not elapsed:
        raise ValueError("no test clips")
    elapsed.sort()
    return dict(clips=len(elapsed), all_facts_present=matched,
                median_ms=statistics.median(elapsed), p95_ms=elapsed[math.ceil(.95 * len(elapsed)) - 1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    data = json.loads(args.manifest.read_text(encoding="utf-8"))
    print(json.dumps(score(data, local_whisper(args.model), args.manifest.resolve().parent)))
