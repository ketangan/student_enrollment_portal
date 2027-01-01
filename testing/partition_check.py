"""Fail release checks if any collected test is missing, duplicated or unexpected."""
import argparse
from collections import Counter
import json
from pathlib import Path


def validate_manifests(manifests, *, collection_only=False):
    if not manifests:
        raise ValueError("No partition manifests")
    universe = manifests[0]["universe"]
    if len(universe) != len(set(universe)):
        raise ValueError("Duplicate collected test IDs")
    expected = set()
    for group in ("application", "migrations", "browser"):
        counts = {m["shards"] for m in manifests if m["group"] == group}
        if len(counts) != 1 or next(iter(counts)) < 1:
            raise ValueError(f"Missing or inconsistent {group} shards")
        count = next(iter(counts))
        expected.update((group, i, count) for i in range(count))
    actual = [(m["group"], m["shard"], m["shards"]) for m in manifests]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError("Missing, duplicate or unexpected partition")
    selected = Counter()
    for manifest in manifests:
        if manifest["universe"] != universe:
            raise ValueError("Partition collections differ")
        if not manifest["selected"]:
            raise ValueError("Empty partition")
        if not collection_only and (manifest.get("exit_status") != 0
                                    or manifest.get("executed") != manifest["selected"]):
            raise ValueError("Partition did not successfully execute its complete selection")
        selected.update(manifest["selected"])
    if set(selected) != set(universe) or any(n != 1 for n in selected.values()):
        raise ValueError("Tests omitted, duplicated or outside collected inventory")
    return len(universe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifests", nargs="+", type=Path)
    parser.add_argument("--collection-only", action="store_true", help="Audit selection without claiming execution")
    args = parser.parse_args()
    total = validate_manifests([json.loads(path.read_text()) for path in args.manifests], collection_only=args.collection_only)
    print(f"All {total} collected tests assigned exactly once.")


if __name__ == "__main__":
    main()
