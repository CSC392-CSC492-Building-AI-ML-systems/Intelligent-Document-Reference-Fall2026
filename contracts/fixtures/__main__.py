"""python -m contracts.fixtures build [OUT_DIR]   (default: data/samples/schema_v1_sessions)"""

import argparse
import sys
from pathlib import Path

from .build import write
from .replay import DATA


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m contracts.fixtures", description="Regenerate the schema-v1 test sessions.")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write the test sessions and recorded model replies (byte-identical)")
    b.add_argument("out_dir", nargs="?", type=Path, default=DATA)
    a = p.parse_args(argv)
    for path in write(a.out_dir):
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
