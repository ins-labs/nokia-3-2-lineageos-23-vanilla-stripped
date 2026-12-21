#!/usr/bin/env python3
"""A frame that is captured but cannot be written anywhere must fail the run by name.

Why this exists: run 50827258708 captured the first real frame of the flashed image, 351246 bytes,
1280x800, sha256 1d5552fcc3c84ea0cbc0099e2dfb46af59e624acc5917047eb88832f1d33e76f, and the line
beside it said

  HARNESS-WIN-KEPT attempt=1 path=none bytes=351246 reason=host-share-unwritable

Two things were wrong with that. The per-attempt copy mounted /mnt/host without creating the
directory first, so the mount went nowhere and cp wrote into a directory that was not there; the
final copy, which does mkdir first, mounted and wrote the same bytes on the same guest, which is
the only reason the frame survived at all. And the failure was recorded as a keep with an empty
path, so a run could produce bytes and a hash, write no file, and still read as a success.

host_share_ready() now creates the directory, mounts only when the target is not already a mount,
probes the result and keeps mount's stderr. The keep path falls back to a guest path and prints
that path, and a guest copy that fails sets keep_failed, which fails the run.
"""
import os, pathlib, shlex, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n  }\n", start) + 4
    return text[start:end]


def run_ready(target, mountpoint_rc, mount_rc):
    tmp = pathlib.Path(tempfile.mkdtemp())
    errfile = tmp / "err"
    body = (f"HOST_SHARE_ERR={shlex.quote(str(errfile))}\n"
            'HOST_SHARE_DIR="${HOST_SHARE_DIR:-/mnt/host}"\n'
            + extract_function(SCRIPT.read_text(), "host_share_ready")
            + "\nhost_share_ready\n")
    script = tmp / "func.sh"
    script.write_text(body)
    binp = tmp / "bin"
    binp.mkdir()
    for name, rc, msg in (("mountpoint", mountpoint_rc, ""),
                          ("mount", mount_rc, "mount: no channels available for device hostshare")):
        f = binp / name
        f.write_text("#!/bin/sh\n" + (f"echo {msg!r} >&2\n" if msg else "") + f"exit {rc}\n")
        f.chmod(0o755)
    env = dict(os.environ, PATH=str(binp) + os.pathsep + os.environ.get("PATH", ""),
               HOST_SHARE_DIR=str(target))
    out = subprocess.run(["sh", str(script)], capture_output=True, text=True, env=env)
    return out.returncode, (errfile.read_text() if errfile.exists() else ""), out.stderr


def main():
    text = SCRIPT.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    tmp = pathlib.Path(tempfile.mkdtemp())

    # Already a mountpoint and writable: the copy path is usable.
    ok_dir = tmp / "host"
    ok_dir.mkdir()
    rc, err, _ = run_ready(ok_dir, 0, 0)
    check("a writable share: ready", rc == 0, f"rc={rc} err={err[:120]}")

    # Not a mountpoint and the mount fails: the failure is reported, not swallowed.
    rc, err, _ = run_ready(tmp / "host2", 1, 32)
    check("a mount that fails: not ready", rc != 0, f"rc={rc}")
    check("a mount that fails: mount's own message is kept", "no channels available" in err, err[:160])

    # The directory cannot be created (its parent is a regular file): not ready, and it says so.
    blocker = tmp / "notadir"
    blocker.write_text("x")
    rc, err, _ = run_ready(blocker / "sub", 0, 0)
    check("a directory that cannot be created: not ready", rc != 0, f"rc={rc}")

    # The regression itself: no keep line may claim an empty path.
    emits = [l for l in text.splitlines() if "say " in l and "path=none" in l]
    check("no line prints path=none", not emits, "|".join(emits)[:160])
    check("a guest copy that fails sets keep_failed", "keep_failed=yes" in text)
    check("keep_failed fails the run by name", "HARNESS-WIN-FAIL keep-path-failed" in text)
    check("the kept path is printed when the share is not writable",
          "path=guest:$kept_guest" in text)
    check("the PNG line carries the kept path", "kept=${kept_last:-none}" in text)
    check("the keep logic is a function the suites can run", "keep_attempt() {" in text)
    check("the call site passes the capture and the kept guest path",
          'keep_attempt "$n" "$fbytes" /data/local/tmp/harness-win.png '
          '/data/local/tmp/harness-win-kept-$n.png' in text)
    check("guest-kept attempts are exported before the run can fail",
          text.index("export_kept_attempts /data/local/tmp")
          < text.index('if [ "${keep_failed:-no}" = yes ]'))

    # Every 9p mount of the share goes through the guarded helper, so none can run without the
    # directory existing.
    mounts = [l for l in text.splitlines() if "mount -t 9p" in l]
    check("one 9p mount, inside the guarded helper", len(mounts) == 1, str(len(mounts)))
    check("no 9p mount writes the literal /mnt/host path",
          all("/mnt/host" not in l for l in mounts), "|".join(mounts)[:200])
    check("the helper creates the directory before mounting",
          'mkdir -p "$HOST_SHARE_DIR"' in extract_function(text, "host_share_ready"))

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
