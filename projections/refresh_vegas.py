"""Refresh and publish weekly Vegas data without running product QA.

Run every two hours through Windows Task Scheduler. Existing scoring stays unchanged.
"""
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".agents/artifacts/vegas-refresh"
TARGET = "site/data/weekly-rankings.js"


def run(*args, capture=False):
    return subprocess.run(args, cwd=ROOT, check=True, timeout=1800,
                          text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE if capture else None).stdout


def publish(sha):
    """Replay the data commit onto origin/main in a temp worktree; local main can drift from origin."""
    import tempfile
    run("git", "fetch", "-q", "origin")
    wt = Path(tempfile.mkdtemp(prefix="vegas-push-"))
    run("git", "worktree", "add", "-q", "--detach", str(wt), "origin/main")
    try:
        g = lambda *a, **k: subprocess.run(("git", "-C", str(wt)) + a, check=k.get("check", True),
                                           text=True, capture_output=True)
        if g("cherry-pick", sha, check=False).returncode:
            g("checkout", "--theirs", "--", TARGET)
            g("add", "--", TARGET)
            subprocess.run(("git", "-C", str(wt), "cherry-pick", "--continue"), check=True,
                           env={**__import__("os").environ, "GIT_EDITOR": "true"})
        g("push", "-q", "origin", "HEAD:main")
        return g("rev-parse", "HEAD").stdout.strip()
    finally:
        run("git", "worktree", "remove", "--force", str(wt))


def deployment_mode(revision):
    """Patch only a weekly-file delta whose base matches the published mirror."""
    mirror = ROOT.parent / "deploy" / "trevor-apps-source"
    full = ["-FantasyFootballOnly", "-FantasyFootballRef", revision]
    published_path = "site/ff/data/weekly-rankings.js"
    try:
        run("git", "-C", str(mirror), "fetch", "-q", "origin", "main")
        published = run("git", "-C", str(mirror), "rev-parse", "--verify",
                        f"refs/remotes/origin/main:{published_path}", capture=True).strip()
        parent = run("git", "rev-parse", revision + "^", capture=True).strip()
        # A failed previous deploy may leave the published file several data commits
        # behind. Locate the ancestor that introduced that exact blob.
        candidates = [parent]
        if run("git", "rev-parse", f"{parent}:{TARGET}", capture=True).strip() != published:
            candidates.extend(run("git", "log", "--format=%H", f"--find-object={published}",
                                  parent, "--", TARGET, capture=True).splitlines())
        known_base = False
        for base in dict.fromkeys(candidates):
            if run("git", "rev-parse", f"{base}:{TARGET}", capture=True).strip() != published:
                continue
            known_base = True
            status = run("git", "diff", "--no-renames", "--name-status", base, revision,
                         capture=True).splitlines()
            if status == [f"M\t{TARGET}"]:
                return ["-PatchOnly", "-PatchApp", "ff", "-PatchBase", base, "-PatchRef", revision]
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Cannot establish published FF data lineage for {revision}: {exc}") from exc
    if known_base:
        # A known merged ancestor matches the published file, but other merged
        # source changes intervened. The existing full-FF route applies its gates.
        return full
    raise RuntimeError(f"Published weekly data blob {published} has no matching ancestor of {revision}; deployment stopped.")


def main():
    STATE.mkdir(parents=True, exist_ok=True)
    # ponytail: one local writer; the existing deployment command also locks its bundle.
    with (STATE / "owner.lock").open("a+b") as lock:
        import msvcrt
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if run("git", "branch", "--show-current", capture=True).strip() != "main":
            raise RuntimeError("Vegas refresh requires the owning checkout on main")
        if run("git", "diff", "--cached", "--name-only", capture=True).strip():
            raise RuntimeError("Another writer has staged files; refresh stopped")
        if run("git", "status", "--porcelain", "--", TARGET, capture=True).strip():
            raise RuntimeError("Weekly rankings have unpublished edits; refresh stopped")
        with (STATE / "run.log").open("w", encoding="utf-8") as log:
            subprocess.run([sys.executable, "-u", "projections/build_weekly_rankings.py"],
                           cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                           check=True, timeout=1200)
        run("git", "add", "--", TARGET)
        staged = run("git", "diff", "--cached", "--name-only", capture=True).splitlines()
        if any(path != TARGET for path in staged):
            raise RuntimeError("Another writer staged files during refresh; publish stopped")
        if not run("git", "diff", "--cached", "--name-only", capture=True).strip():
            (STATE / "status.json").write_text(json.dumps({
                "status": "unchanged", "time": dt.datetime.now(dt.timezone.utc).isoformat()}), encoding="utf-8")
            return
        run("git", "commit", "-m", "Refresh current week Vegas player projections", "--", TARGET)
        revision = publish(run("git", "rev-parse", "HEAD", capture=True).strip())
        evidence = STATE / dt.datetime.now().strftime("deploy-%Y%m%d-%H%M%S")
        run("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
            str(ROOT.parent / ".agents/scripts/deploy-phone-apps.ps1"),
            "-Deploy", *deployment_mode(revision),
            "-EvidenceDir", str(evidence))
        (STATE / "status.json").write_text(json.dumps({
            "status": "deployed", "completed": dt.datetime.now(dt.timezone.utc).isoformat(),
            "commit": revision, "evidence": str(evidence)}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / "status.json").write_text(json.dumps({
            "status": "failed", "time": dt.datetime.now(dt.timezone.utc).isoformat(),
            "error": str(exc)}, indent=2), encoding="utf-8")
        raise
