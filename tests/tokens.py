"""Cross-check the JS prompt counts with Python tiktoken, entirely offline."""
import json
import os
import subprocess
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from unittest.mock import patch

import tiktoken
import tiktoken.load

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "node_modules" / "gpt-tokenizer" / "data"


def fixture(script, model):
    return json.loads(subprocess.check_output(["node", str(HERE / script), "--text", model]))


def local_encoding(name):
    # Keep tiktoken's own SHA-256 checks, without relying on a warm cache or HTTP.
    ranks = (DATA / (name + ".tiktoken")).read_bytes()
    with TemporaryDirectory() as cache, patch.dict(os.environ, TIKTOKEN_CACHE_DIR=cache), \
            patch.object(tiktoken.load, "read_file", return_value=ranks):
        return tiktoken.get_encoding(name)


def check(model, encoding):
    encoder = local_encoding(encoding)

    def count(text):
        return len(encoder.encode_ordinary(text))

    sample = fixture("benchmark.js", model)
    print(encoding, "600 lines", {k: count(v) for k, v in sample.items()})
    assert sample["auto"] == sample["manual"] == sample["bounded"]
    cases = fixture("cases.js", model)
    for c in cases:
        assert count(c["question"]) == c["input"]
        assert count(c["auto"]) == c["total"]
        assert count(c["full"]) == c["fullTokens"]
        assert 0 <= count(c["auto"]) - count(c["question"]) == c["extra"] <= 50
    facts = [c for c in cases if c["question"] != c["reference"]]
    assert len(facts) >= 100
    assert all(c["hit"] for c in cases if c not in facts)
    for method in ("legacy", "auto"):
        hits = sum(c[method] == c["reference"] for c in facts)
        print(method, "exact required evidence", hits, "/", len(facts))
        for group, rows in (("all", cases), ("requires evidence", facts)):
            ratios = sorted(count(c[method]) / count(c["manual"]) for c in rows)
            print(group, "median", round(median(ratios), 4),
                  "p95", round(ratios[ceil(len(ratios)*.95)-1], 4))
            if method == "auto":
                assert hits / len(facts) >= .90 and median(ratios) <= 1.10


if __name__ == "__main__":
    check("gpt-4o", "o200k_base")
    check("gpt-4", "cl100k_base")
