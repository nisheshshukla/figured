"""Convert one RAGBench parquet file to the JSONL `ragbench_suite.py` reads (docs/loop/round-15-review.md).

figured keeps no dependencies, so this runs in a separate environment that has pyarrow, never the repo's:

    python3 -m venv /tmp/pq && /tmp/pq/bin/pip install pyarrow
    /tmp/pq/bin/python -I benchmarks/ragbench_convert.py IN.parquet OUT.jsonl

Download (revision pinned; sha256 of the LFS object in parentheses):
    https://huggingface.co/datasets/galileo-ai/ragbench/resolve/97808f3e5fd16ede40bbff6c2949af8139b2eb7b/<subset>/<split>-00000-of-00001.parquet
    finqa/validation (df0e1974...ecb553), tatqa/validation (b620dd85...96e7d7),
    finqa/test (b55bd373741fbe65933191690267421183f898c8253f5db2a4a4703360ecf94d),
    tatqa/test (136d245b28fc6381abe00946ca1f7cab5f3d64ba1847e49e54a2585ec0ec4dab)
into benchmarks/data/ragbench/raw/, and convert to benchmarks/data/ragbench/<subset>-<split>.jsonl. The test
files are the held split: download and convert them only for the one held read.
"""

from __future__ import annotations

import json
import sys

import pyarrow.parquet as pq


def main() -> None:
    src, dst = sys.argv[1], sys.argv[2]
    rows = pq.read_table(src).to_pylist()
    with open(dst, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, default=str) + "\n")
    print(src, len(rows))


if __name__ == "__main__":
    main()
