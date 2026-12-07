"""Collect a separate one-attempt development retest, preserving the published comparison."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor

from eval import comparison_v2 as bench

VARIANTS = json.loads((bench.ROOT / "eval/questions_revision.json").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", help="New local receipt directory name, e.g. next_check")
    args = parser.parse_args()
    if not args.batch.isidentifier():
        parser.error("Use a simple receipt directory name")
    bench.CACHE = bench.ROOT / "tmp" / args.batch
    bench.CACHE.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(bench.governed, [*bench.QUESTIONS, *VARIANTS]))


if __name__ == "__main__":
    main()
