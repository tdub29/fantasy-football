"""Did this refresh's data break the site? Exit 0 to publish, 1 to stop.

Runs the site checks twice on origin/main code: with the data already published, then with this run's data on
top. Only the data differs, so a check that passes the first time and fails the second is the data's fault.
Many checks describe an older page and fail both times; comparing with a saved list of failures blocked good
data whenever the page or the checks changed (2027-01-01).

    python scripts/check_refresh_data.py             # from the checkout that holds the rebuilt data
    python scripts/check_refresh_data.py --self-check
"""
import concurrent.futures
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
VERIFY = ROOT.parent / ".agents" / "scripts" / "verify-app.py"
SHARDS, ALLOWED = 3, 3   # a broken data file fails dozens at once; a few can be timeouts


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), "-c", "core.quotepath=false", *args], capture_output=True, check=True).stdout.decode("utf-8").splitlines()


def parse(out, want):
    """{check name: passed}. Raises when the run did not report every check."""
    got = {n.strip(): s == "PASS" for s, n in re.findall(r"(?m)^\s*\[(PASS|FAIL)\] (.+?)\s*$", out)}
    done = re.search(r"(\d+)/(\d+) features pass", out)
    if not done or int(done[2]) != want or len(got) != want:
        raise RuntimeError(f"checks did not finish: {len(got)} of {want} reported\n{out[-600:]}")
    return got


def run(site, ids):
    args = [x for i in ids for x in ("-f", i)]
    r = subprocess.run([sys.executable, str(VERIFY), str(site), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return parse(r.stdout + r.stderr, len(ids))


def check(site, ids):
    def shard(part):
        try:
            return run(site, part)
        except RuntimeError:   # one retry: a page timeout has crashed a whole run before
            return run(site, part)
    size = -(-len(ids) // SHARDS)
    with concurrent.futures.ThreadPoolExecutor(SHARDS) as pool:
        parts = pool.map(shard, [ids[i:i + size] for i in range(0, len(ids), size)])
    return {k: v for p in parts for k, v in p.items()}


def broken(before, after):
    return [n for n, ok in after.items() if not ok and before[n]]


def main():
    site = pathlib.Path(tempfile.gettempdir()) / f"ff-sched-check-{subprocess.os.getpid()}"
    git("worktree", "add", "-q", "--detach", str(site), "refs/remotes/origin/main")
    try:
        (site / ".agents").mkdir(exist_ok=True)
        for name in ("feature-map.json", "verify-seed.js"):
            shutil.copy(ROOT / ".agents" / name, site / ".agents" / name)
        features = json.loads((site / ".agents" / "feature-map.json").read_text(encoding="utf-8"))["features"]
        names = {f["name"]: f["id"] for f in features}
        before = check(site, list(names.values()))
        built = git("diff", "--name-only", "--relative", "HEAD", "--", "site/data/*.js") + git(
            "ls-files", "--others", "--exclude-standard", "--", "site/data/games-*.js")
        for path in built:
            if (ROOT / path).exists():
                shutil.copy(ROOT / path, site / path)
        after = check(site, list(names.values()))
        new = broken(before, after)
        if new:
            new = broken(before, run(site, [names[n] for n in new]))   # twice, or it was a timeout
        print(f"{len(names)} checks. Published data: {sum(before.values())} pass. New data ({len(built)} files): {sum(after.values())} pass. Broken by the data: {len(new)}")
        for n in new:
            print("  broken:", n)
        return int(len(new) > ALLOWED)
    finally:
        git("worktree", "remove", "--force", str(site))


def self_check():
    out = "  [PASS] a\n  [FAIL] b: x\n   Error: y\n\n1/2 features pass. NOT VERIFIED\n"
    assert parse(out, 2) == {"a": True, "b: x": False}
    for bad, want in ((out, 3), ("initScript not found", 2), ("  [PASS] a\n1/2 features pass", 2)):
        try:
            parse(bad, want)
        except RuntimeError:
            continue
        raise AssertionError("an unfinished run must not pass")
    assert broken({"a": True, "b": False, "c": True}, {"a": False, "b": False, "c": True}) == ["a"]
    print("self-check ok")


if __name__ == "__main__":
    sys.exit(self_check() if "--self-check" in sys.argv else main())
