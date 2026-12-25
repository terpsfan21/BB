"""Run read-only host checks or compare private snapshots. Requires Python 3.11+."""
import json
from pathlib import Path
import sys
from datetime import datetime, timezone

from .evidence import BOUNDARIES, compare, host


def main(args):
    if args in (["-h"], ["--help"]):
        print("python3 -B -m research_v5.ops host RAW_DIR | compare FROZEN_RAW_DIR RESTORED_RAW_DIR")
        return 0
    try:
        if len(args) == 2 and args[0] == "host":
            result = host(Path(args[1]), datetime.now(timezone.utc))
        elif len(args) == 3 and args[0] == "compare":
            result = compare(Path(args[1]), Path(args[2]))
        else:
            raise ValueError
    except Exception:
        # Even parser, OS and decompression failures may contain private paths or records.
        result = dict(checks_passed=False, error="invalid_arguments_or_unverifiable_input")
    print(json.dumps({**BOUNDARIES, **result}, indent=2, allow_nan=False))
    return 0 if result["checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
