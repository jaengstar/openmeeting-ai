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
