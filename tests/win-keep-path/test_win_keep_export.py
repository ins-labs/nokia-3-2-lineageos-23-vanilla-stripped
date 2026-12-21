#!/usr/bin/env python3
"""A frame kept only on the guest is not evidence, and a failed guest copy must not fail the run.

Why this exists: the keep path printed a real path for every attempt, but the path it printed for a
guest-only attempt was one the verifier never opens - verify_win_capture grades
hostshare/guest-settings-attempt-<n>.png and hostshare/guest-settings.png, and the final copy
carries only the accepted PNG. And the keep_failed branch set keep_failed=yes on a failed guest
copy without trying the host share at all, then exited before the final copy at the end of the
script, so a frame the share would have accepted was thrown away.

These run the real keep_attempt() and export_kept_attempts() out of
scripts/harness-vendor/harness-win.sh with a shimmed say, a shimmed host_share_ready, and a cp that
fails on the calls the case names. They assert on the markers and on which file each cp targeted,
not on the presence of a string in the script.
"""
import os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"

CP_SHIM = """#!/bin/sh
printf '%s\\n' "$*" >> "$CPLOG"
c=$(cat "$CPN" 2>/dev/null || echo 0)
c=$((c + 1))
printf '%s' "$c" > "$CPN"
for f in $FAILCALLS; do
  [ "$f" = "$c" ] && exit 1
done
exec /bin/cp "$@"
"""


def extract_function(text, name):
    start = text.index(f"{name}() {{")
    end = text.index("\n  }\n", start) + 5
    return text[start:end]


def run(body, failcalls="", ready="0"):
    tmp = pathlib.Path(tempfile.mkdtemp())
    binp = tmp / "bin"
    binp.mkdir()
    (binp / "cp").write_text(CP_SHIM)
    (binp / "cp").chmod(0o755)
    host = tmp / "host"
    host.mkdir()
    guest = tmp / "guest"
    guest.mkdir()
    png = tmp / "harness-win.png"
    png.write_bytes(b"P" * 100)
    kept = tmp / "harness-win-kept-1.png"
    saylog = tmp / "say.txt"
    saylog.write_text("")
    cplog = tmp / "cp.txt"
    cplog.write_text("")
    text = SCRIPT.read_text()
    funcs = ('say() { printf "%s\\n" "$*" >> "$SAYLOG"; }\n'
             'host_share_ready() { return ${READY:-0}; }\n'
             'host_share_reason() { printf "no share in this test"; }\n'
             + extract_function(text, "keep_attempt")
             + extract_function(text, "export_kept_attempts"))
    (tmp / "func.sh").write_text(funcs)
    env = dict(os.environ, SAYLOG=str(saylog), CPLOG=str(cplog), CPN=str(tmp / "cpn"),
               FAILCALLS=failcalls, READY=ready, HOST_SHARE_DIR=str(host),
               PNG=str(png), KEPT=str(kept), GUEST=str(guest),
               PATH=str(binp) + os.pathsep + os.environ.get("PATH", ""))
    out = subprocess.run(
        ["sh", "-c",
         '. "$1"; %s; printf "keep_failed=%%s\\n" "${keep_failed:-no}"' % body,
         "sh", str(tmp / "func.sh")],
        capture_output=True, text=True, env=env)
    return dict(tmp=tmp, host=host, guest=guest, png=png, kept=kept,
                lines=saylog.read_text().splitlines(),
                cps=cplog.read_text().splitlines(), out=out)


def main():
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    keep = 'keep_attempt 1 100 "$PNG" "$KEPT"'

    # 1. Both copies work: the attempt is kept and exported, the run is not marked failed.
    r = run(keep)
    check("both copies work: the attempt lands on the share",
          any(l.startswith("HARNESS-WIN-KEPT attempt=1 path=guest-settings-attempt-1.png")
              for l in r["lines"]), "|".join(r["lines"])[:200])
    check("both copies work: keep_failed is not set",
          "keep_failed=no" in r["out"].stdout, r["out"].stdout[-80:])
    check("both copies work: the second cp targets the share file",
          len(r["cps"]) == 2 and r["cps"][1].split()[-1].endswith("guest-settings-attempt-1.png"),
          repr(r["cps"]))
    check("both copies work: the file is really on the share",
          (r["host"] / "guest-settings-attempt-1.png").exists()
          and (r["host"] / "guest-settings-attempt-1.png").stat().st_size == 100,
          str(list(r["host"].iterdir())))

    # 2. The guest copy fails, the share answers: the capture is exported and the run goes on.
    r = run(keep, failcalls="1")
    check("guest copy fails, share answers: the capture is exported, not dropped",
          any("path=guest-settings-attempt-1.png" in l and "reason=guest-copy-failed" in l
              for l in r["lines"]), "|".join(r["lines"])[:240])
    check("guest copy fails, share answers: keep_failed is not set",
          "keep_failed=no" in r["out"].stdout, r["out"].stdout[-80:])
    check("guest copy fails, share answers: the second cp targeted the share file",
          len(r["cps"]) == 2 and r["cps"][1].split()[-1].endswith("guest-settings-attempt-1.png"),
          repr(r["cps"]))
    check("guest copy fails, share answers: the bytes are on the share",
          (r["host"] / "guest-settings-attempt-1.png").exists()
          and (r["host"] / "guest-settings-attempt-1.png").stat().st_size == 100,
          str(list(r["host"].iterdir())))

    # 3. Both copies fail: the run fails by name, and no line claims a path it does not hold.
    r = run(keep, failcalls="1 2")
    check("both copies fail: KEEP-FAIL is printed",
          any(l.startswith("HARNESS-WIN-KEEP-FAIL attempt=1") for l in r["lines"]),
          "|".join(r["lines"])[:200])
    check("both copies fail: keep_failed is set",
          "keep_failed=yes" in r["out"].stdout, r["out"].stdout[-80:])
    check("both copies fail: no line claims an exported path",
          not any("path=guest-settings-attempt" in l for l in r["lines"]),
          "|".join(r["lines"])[:200])

    # 4. The guest copy works, the share does not: the guest path is printed, nothing is claimed.
    r = run(keep, failcalls="2")
    check("share unwritable: the guest path is printed with the reason",
          any("path=guest:" in l and "share=host-unwritable" in l for l in r["lines"]),
          "|".join(r["lines"])[:200])
    check("share unwritable: keep_failed is not set",
          "keep_failed=no" in r["out"].stdout, r["out"].stdout[-80:])

    # 5. The end of the loop exports what the share missed, and only what it missed.
    prep = ('for a in 1 2; do printf "%s" "PPPP" > "$GUEST/harness-win-kept-$a.png"; done; '
            'printf "%s" "PPPP" > "$HOST_SHARE_DIR/guest-settings-attempt-2.png"; '
            'export_kept_attempts "$GUEST"')
    r = run(prep)
    exports = [l for l in r["lines"] if l.startswith("HARNESS-WIN-KEPT-EXPORT ")]
    check("the export pass exports the attempt the share is missing",
          len(exports) == 1 and "attempt=1 " in exports[0] + " ",
          "|".join(r["lines"])[:240])
    check("the export pass leaves an attempt the share already has alone",
          not any("attempt=2 " in l for l in exports), "|".join(exports)[:160])
    check("the export pass really wrote the missing file",
          (r["host"] / "guest-settings-attempt-1.png").stat().st_size == 4,
          str(list(r["host"].iterdir())))

    print("")
    print(f"suites: {fails} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
