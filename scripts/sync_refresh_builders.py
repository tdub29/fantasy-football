"""Bring the builders the scheduled refresh runs up to origin/main, without touching unsaved work.

The refresh builds from the local main checkout, which falls behind origin/main. An old builder then rebuilds
its data the old way: the 2026-12-24 mock draft fix was undone by every refresh after it. A file is replaced
only when it is missing or is an exact earlier origin/main version. Anything else holds local edits and is
kept and named in the log.

    python scripts/sync_refresh_builders.py            # from the checkout to update
    python scripts/sync_refresh_builders.py --self-check
"""
import pathlib
import subprocess
import sys
import tempfile

REF = "origin/main"
PATHS = ["projections/*.py", "site/data/*.py", "projections/prospect-styles.json"]   # the last is frozen by hand, not built


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)}: {r.stderr.decode(errors='replace').strip()}")
    return r.stdout.decode("utf-8", errors="replace")


def sync(root, ref=REF):
    """Returns (updated, kept) paths."""
    updated, kept = [], []
    for line in git(root, "ls-tree", "-r", "--format=%(objectname) %(path)", ref, "projections", "site/data").splitlines():
        want, path = line.split(" ", 1)
        if not any(pathlib.PurePosixPath(path).match(p) and path.count("/") == p.count("/") for p in PATHS):
            continue
        f = pathlib.Path(root) / path
        if f.exists():
            have = git(root, "hash-object", "--", path).strip()   # applies the repo's line-ending rule
            if have == want:
                continue
            past = git(root, "log", ref, "--format=", "--raw", "--no-abbrev", "--", path)
            if have not in {l.split()[3] for l in past.splitlines() if l.startswith(":")}:
                kept.append(path)
                continue
        body = subprocess.run(["git", "-C", str(root), "cat-file", "--filters", f"{ref}:{path}"], capture_output=True, check=True).stdout
        f.write_bytes(body)
        updated.append(path)
    return updated, kept


def self_check():
    with tempfile.TemporaryDirectory() as t:
        root = pathlib.Path(t)
        g = lambda *a: git(root, "-c", "user.name=t", "-c", "user.email=t@t", *a)
        g("init", "-q")
        (root / "projections").mkdir()
        (root / "site" / "data").mkdir(parents=True)
        old, edited, new = (root / "projections" / n for n in ("old.py", "edited.py", "new.py"))
        old.write_text("v = 1\n"), edited.write_text("v = 1\n")
        g("add", "-A"), g("commit", "-qm", "1")
        old.write_text("v = 2\n"), edited.write_text("v = 2\n"), new.write_text("v = 2\n")
        g("add", "-A"), g("commit", "-qm", "2")
        old.write_text("v = 1\n"), edited.write_text("v = 'mine'\n"), new.unlink()
        assert sync(root, "HEAD") == (["projections/new.py", "projections/old.py"], ["projections/edited.py"])
        assert old.read_text() == new.read_text() == "v = 2\n" and edited.read_text() == "v = 'mine'\n"
        assert sync(root, "HEAD") == ([], ["projections/edited.py"])
    print("self-check ok")


if __name__ == "__main__":
    if "--self-check" in sys.argv:
        self_check()
    else:
        up, keep = sync(pathlib.Path(__file__).resolve().parents[1])
        print("builders updated to origin/main:", ", ".join(up) or "none")
        print("builders kept with local edits:", ", ".join(keep) or "none")
