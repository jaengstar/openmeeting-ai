"""Local tokenizer check. Uses only the synthetic benchmark, never a real meeting."""
import json
import subprocess
from pathlib import Path

import tiktoken

fixture = Path(__file__).with_name("benchmark.js")
samples = json.loads(subprocess.check_output(["node", str(fixture), "--text"]))
encoder = tiktoken.get_encoding("o200k_base")
counts = {label: len(encoder.encode_ordinary(text)) for label, text in samples.items()}
print("o200k_base (content tokens only)", counts)
assert samples["lean"] == samples["manual"] == samples["bounded"]
assert counts["lean"] == counts["manual"] < counts["full"]

from statistics import median
from math import ceil

cases = json.loads(subprocess.check_output(["node", str(fixture.with_name("cases.js")), "--text"]))
def count(text):
    return len(encoder.encode_ordinary(text))

def report(label, baselines):
    ratios = sorted(count(c["auto"]) / count(b) for c,b in zip(cases,baselines))
    print(label, "median", round(median(ratios),3), "p95",round(ratios[ceil(len(ratios)*.95)-1],3))
    return median(ratios)

print("Fact hits",sum(c["hit"] for c in cases),"/",len(cases))
assert report("same excerpt", [c["manual"] for c in cases]) <= 1.10
# A person may omit the grammatical ending. Test a second baseline as well.
report("short manual", [c["manual"].replace("입니다.","") for c in cases])
