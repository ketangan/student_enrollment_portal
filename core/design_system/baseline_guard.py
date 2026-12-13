"""CI guard: the design-debt baseline may only go down.

    python -m core.design_system.baseline_guard <base commit>

Compares core/design_system/baseline.json with its version at the base commit (the
commit a push or pull request builds on). Any raised count or new listed item fails,
unless a commit in the range carries the owner's recorded approval:

    Design-debt-raise-approved-by-owner: <the owner's words and date>

An agent adds that trailer only when the owner approved the raise explicitly. A rule
that did not exist at the base commit is a new measurement and starts from today's
counts. Plain Python and git, no Django: it runs before anything else is installed.
"""
import json
import subprocess
import sys

PATH = "core/design_system/baseline.json"
TRAILER = "Design-debt-raise-approved-by-owner:"
NO_COMMIT = "0" * 40


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def raises(old, new):
    """Entries in `new` that exceed `old`, for rules both versions measure."""
    found = []
    for rule, files in sorted(new.get("counts", {}).items()):
        if rule not in old.get("counts", {}):
            continue
        before = old["counts"][rule]
        found += [f"{rule}: {path} {before.get(path, 0)} -> {n}"
                  for path, n in sorted(files.items()) if n > before.get(path, 0)]
    for rule, items in sorted(new.get("lists", {}).items()):
        if rule in old.get("lists", {}):
            found += [f"{rule}: added {item}" for item in sorted(set(items) - set(old["lists"][rule]))]
    return found


def approved(messages):
    return any(line.strip().startswith(TRAILER) and line.strip()[len(TRAILER):].strip()
               for line in messages.splitlines())


def resolve_base(base):
    """The base commit, or HEAD's parent when the event gave none (new branch, force push)."""
    if base and base != NO_COMMIT and git("cat-file", "-e", f"{base}^{{commit}}").returncode == 0:
        return base
    parent = git("rev-parse", "--verify", "--quiet", "HEAD~1")
    return parent.stdout.strip() if parent.returncode == 0 else None


def main(argv):
    base = resolve_base(argv[1] if len(argv) > 1 else "")
    if base is None:
        print("baseline guard: no earlier commit to compare with")
        return 0
    old = git("show", f"{base}:{PATH}")
    if old.returncode != 0:
        print(f"baseline guard: {PATH} did not exist at {base[:12]}")
        return 0
    with open(PATH, encoding="utf-8") as handle:
        found = raises(json.loads(old.stdout), json.load(handle))
    if not found:
        print(f"baseline guard: no design debt raised since {base[:12]}")
        return 0
    for line in found:
        print(f"RAISED  {line}")
    if approved(git("log", "--format=%B", f"{base}..HEAD").stdout):
        print(f"baseline guard: {len(found)} raises carry the owner's approval ({TRAILER})")
        return 0
    print(f"baseline guard: {len(found)} raises since {base[:12]} without the owner's approval. "
          "Use pt- components instead of raising core/design_system/baseline.json; a raise the owner "
          f"approved needs the commit trailer '{TRAILER} <their words, date>'.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
