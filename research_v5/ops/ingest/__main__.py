"""python -m research_v5.ops.ingest run [--days 4]"""
import argparse
import os
import sys

for k in ("OPENBLAS", "OMP", "MKL", "NUMEXPR"):
    os.environ.setdefault(k + "_NUM_THREADS", "1")

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("command", choices=["run"])
parser.add_argument("--days", type=int, default=4, choices=range(1, 5), help="slates to build, today included")
args = parser.parse_args()

from .run import main  # noqa: E402

sys.exit(main(args.days))
