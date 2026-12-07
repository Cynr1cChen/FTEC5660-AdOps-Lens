"""Record and verify the source and held-out snapshots independently."""

import argparse
import hashlib
import json
from datetime import datetime, timezone

from .protocol import DATA_LOCK, ROOT, RULE_LOCK, SCENARIOS


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hash_files(paths):
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in sorted(set(paths))}


def rule_files():
    return [*ROOT.joinpath("backend").glob("*.py"), *(ROOT / "eval" / name for name in
            ("freeze.py", "protocol.py", "runner.py", "scoring.py")), ROOT / "data" / "generate_cases.py",
            ROOT / "data" / "schema.py", ROOT / "pyproject.toml", ROOT / "uv.lock"]


def heldout_files():
    paths = [ROOT / "data" / "generate_heldout.py"]
    for scenario in SCENARIOS:
        if scenario.split in {"held_out", "variant"}:
            directory = scenario.case_root / scenario.case_id
            expected = {"metrics_hourly.csv", "data_metadata.json", "change_logs.csv",
                        *(f"{preset}.csv" for preset in scenario.presets)}
            if {path.name for path in directory.glob("*") if path.is_file()} != expected:
                raise ValueError(f"Incomplete or unexpected held-out files in {directory.relative_to(ROOT)}")
            paths.extend(directory.glob("*"))
            paths.append(scenario.truth_path)
    return paths


def write_lock(path, files, **details):
    fingerprints = hash_files(files)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump({"format": 1, "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
                   "files": fingerprints, **details}, file, indent=2)
        file.write("\n")
    return digest(path)


def verify(path, files):
    current = hash_files(files)
    locked = json.loads(path.read_text(encoding="utf-8"))["files"]
    changed = sorted(key for key in current.keys() | locked.keys() if current.get(key) != locked.get(key))
    if changed:
        raise ValueError(f"{path.name} no longer matches: {', '.join(changed)}")
    return digest(path)


def verify_rules():
    return verify(RULE_LOCK, rule_files())


def verify_heldout():
    rules = verify_rules()
    if json.loads(DATA_LOCK.read_text(encoding="utf-8"))["rules_sha256"] != rules:
        raise ValueError("Held-out inputs were locked against a different rule snapshot")
    return verify(DATA_LOCK, heldout_files())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("lock-rules", "lock-heldout", "verify"))
    action = parser.parse_args().action
    if action == "lock-rules":
        if any((item.case_root / item.case_id).exists() or item.truth_path.exists()
               for item in SCENARIOS if item.split in {"held_out", "variant"}):
            raise ValueError("Freeze rules before generating any held-out case")
        print("Rules SHA-256:", write_lock(RULE_LOCK, rule_files()))
    elif action == "lock-heldout":
        print("Held-out SHA-256:", write_lock(DATA_LOCK, heldout_files(), rules_sha256=verify_rules()))
    else:
        print("Verified held-out SHA-256:", verify_heldout())


if __name__ == "__main__":
    main()
