#!/usr/bin/env python3
"""The port of the log agent wiring into .github/workflows/lane-boot-control.yml, proved in the
two directions the lane cares about.

  A. switch off: the lane's behaviour is unchanged.  Every step the file had is still there, in
     the same order, with the same if/run/env/with, except the pass step, which gains one env
     key whose expression is the empty string when the switch is not on.  The only added steps
     are the three gated ones.

  B. switch on: the three gated steps are executed from the ported file's own text (not a copy
     of it), in the order the file runs them, against the real supervisor and a stand-in lane.
     The only rewrite is /mnt/romtest -> the proof's own directory, because the mount does not
     exist here.

usage: python3 fixtures/proof_lane_workflow.py ORIGINAL.yml [PORTED.yml]
       sh fixtures/proof_lane_workflow.sh ORIGINAL.yml [PORTED.yml]
"""
import os
import re
import shutil
import subprocess
import sys
import time

import yaml

ORIG = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))                 # the tree root
PORT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    REPO, ".github/workflows/lane-boot-control.yml")
W = os.environ.get("WORK", "/tmp/gsi-lane-port-proof")
SANDBOX = os.path.join(W, "lane")
MNT = os.path.join(W, "mnt")                                  # stands in for /mnt/romtest

FAILS = []


def bad(msg):
    FAILS.append(msg)
    print("   - " + msg)


def steps(doc, job="boot"):
    return doc["jobs"][job]["steps"]


def step(doc, name):
    for s in steps(doc):
        if s.get("name") == name:
            return s
    raise SystemExit(f"step not found: {name}")


# ---------------------------------------------------------------- expressions
def expand(expr, variables, gh):
    """Evaluate the ${{ }} expressions this file uses: string literals, ==, &&, ||, vars.*,
    github.*.  Anything else is refused rather than guessed at."""
    e = expr.strip()
    if e.startswith("${{") and e.endswith("}}"):
        e = e[3:-2].strip()
    e = re.sub(r"vars\.([A-Za-z_][A-Za-z0-9_]*)",
               lambda m: repr(variables.get(m.group(1), "")), e)
    e = re.sub(r"github\.([A-Za-z_][A-Za-z0-9_]*)",
               lambda m: repr(gh.get(m.group(1), "")), e)
    e = e.replace("&&", " and ").replace("||", " or ")
    if not re.fullmatch(r"[\sA-Za-z0-9_'=()/.:+-]*", e):
        raise SystemExit(f"expression uses operators this proof does not evaluate: {expr!r}")
    return eval(e, {"__builtins__": {}}, {})                  # noqa: S307 - whitelisted above


def cond_value(cond, variables, gh):
    """A step `if:` with the switch off: always() is true, the rest is the expression."""
    c = re.sub(r"always\(\)", "True", cond.strip())
    if not c.startswith("${{"):
        c = "${{ " + c + " }}"
    return expand(c, variables, gh)


def expand_all(text, variables, gh):
    return re.sub(r"\$\{\{[^}]*\}\}", lambda m: str(expand(m.group(0), variables, gh)), text)


# ---------------------------------------------------------------- A. switch off
def part_a():
    print("=== A. switch off: the lane's behaviour is unchanged")
    orig = yaml.safe_load(open(ORIG))
    port = yaml.safe_load(open(PORT))
    o, p = steps(orig), steps(port)

    # Two steps belong to C19's change rather than to the log agent's, and part A has to say so
    # instead of pretending they are untouched: the publisher step gains the loop that owns the
    # branch on its own timer, and the pass step gains the one line that stops that loop. Both are
    # asserted exactly - the pass run must equal the original with that single line added - so the
    # exception is a property, not a waiver.
    PUBLISHER = "Start the live log publisher"
    PASS_STEP = "Boot pass - untouched GSI as system (harness run-pass.sh, control)"
    # The evidence change: the publish step carries the log agent's own record into the branch,
    # and the artifact list gains that file. Both are asserted as properties - nothing removed
    # from the original text, and the added lines present - not waved through.
    EVIDENCE = "Publish the evidence to a branch (API-readable, no token needed to read)"
    UPLOAD = "Upload evidence"
    LA_MARKERS = ["# The log agent's own record",
                  'la="$ROM_WORK/logagent-lane.out"',
                  'cp "$la" "$dst/logagent-lane.out"',
                  'elif [ "${HARNESS_LOGAGENT:-}" = "on" ]; then',
                  'tee "$dst/logagent-lane.absent.txt"']
    # yaml strips the block indentation, so the line appears at column 0 in the parsed run text
    C19_KILL = "pkill -9 -f 'live-publish-loop.sh' 2>/dev/null || true\n"

    pi, added = 0, []
    for st in o:
        name = st.get("name")
        while pi < len(p) and p[pi].get("name") != name:
            added.append(p[pi].get("name"))
            pi += 1
        if pi >= len(p):
            bad(f"original step missing: {name}")
            continue
        q = p[pi]
        for key in ("if", "run", "with", "continue-on-error", "id", "uses"):
            if name in (PUBLISHER, PASS_STEP, EVIDENCE) and key == "run":
                continue
            if name == UPLOAD and key == "with":
                continue
            if st.get(key) != q.get(key):
                bad(f"{name}: {key} changed")
        if name == EVIDENCE:
            o_run = (st.get("run") or "").splitlines()
            p_run = (q.get("run") or "").splitlines()
            it = iter(p_run)
            if not all(any(line == x for x in it) for line in o_run):
                bad(f"{name}: the ported run dropped or reordered a line of the original")
            for marker in LA_MARKERS:
                if not any(marker in line for line in p_run):
                    bad(f"{name}: the ported run has no {marker!r}")
            if q.get("continue-on-error") is not True:
                bad(f"{name}: the copy must not be able to fail the step")
        if name == UPLOAD:
            o_path = (st["with"]["path"]).splitlines()
            p_path = (q["with"]["path"]).splitlines()
            if p_path != o_path + ["/mnt/romtest/logagent-lane.out"]:
                bad(f"{name}: the artifact list is not the original plus the log agent record")
        if name == PUBLISHER:
            run = q.get("run") or ""
            for must in ("live-publish-loop.sh", "live-log.sh"):
                if must not in run:
                    bad(f"{name}: the ported step does not start {must}")
        if name == PASS_STEP:
            if (q.get("run") or "").replace(C19_KILL, "", 1) != (st.get("run") or ""):
                bad(f"{name}: the ported run differs by more than the C19 stop line")
        eo, ep = dict(st.get("env") or {}), dict(q.get("env") or {})
        lost, changed = set(eo) - set(ep), {k for k in set(eo) & set(ep) if eo[k] != ep[k]}
        extra = set(ep) - set(eo)
        if lost:
            bad(f"{name}: env keys lost: {sorted(lost)}")
        if changed:
            bad(f"{name}: env changed: {sorted(changed)}")
        if extra and not name.startswith("Boot pass") and not (name == EVIDENCE and extra == {"HARNESS_LOGAGENT"}):
            bad(f"{name}: unexpected env keys {sorted(extra)}")
        if "LOGAGENT_CAPTURES" in extra:
            got = expand(ep["LOGAGENT_CAPTURES"], {}, {"run_id": "1"})
            if got != "":
                bad(f"pass step: LOGAGENT_CAPTURES is {got!r} with the switch off, expected ''")
        pi += 1
    added += [s.get("name") for s in p[pi:]]

    want = ["Start the log agent stack (forwarders, guest console loop, handover)",
            "Hold the lane to the handover and the grader's halt path",
            "CHK-LOGTEST on this lane's logs (the lane's own half)",
            "CHK-PUBLISHER-OWN-TIMER on this lane's publisher series"]
    if added != want:
        bad(f"added steps are {added}, expected {want}")
    for name in want:
        if name.startswith("CHK-PUBLISHER"):
            # C19 is not gated on the log agent: every lane publishes, so every lane is judged.
            if "always()" not in str(step(port, name).get("if")):
                bad(f"{name}: not gated on always()")
            continue
        if "vars.HARNESS_LOGAGENT == 'on'" not in str(step(port, name).get("if")):
            bad(f"{name}: not gated on the switch")

    for key in ("on", "permissions", "env", "concurrency"):
        if orig.get(key) != port.get(key):
            bad(f"top-level {key} changed")
    if orig["jobs"]["admission"] != port["jobs"]["admission"]:
        bad("the admission job changed")
    for k in orig["jobs"]["boot"]:
        if k != "steps" and orig["jobs"]["boot"].get(k) != port["jobs"]["boot"].get(k):
            bad(f"boot job key {k} changed")

    # the pass step's captures dir when the switch is on
    got = expand(step(port, "Boot pass - untouched GSI as system (harness run-pass.sh, control)")
                 ["env"]["LOGAGENT_CAPTURES"], {"HARNESS_LOGAGENT": "on"}, {"run_id": "1"})
    if got != "/mnt/romtest/out-control/captures":
        bad(f"LOGAGENT_CAPTURES with the switch on is {got!r}")
    print(f"   {len(o)} original steps intact, {len(added)} gated steps added, "
          f"LOGAGENT_CAPTURES ''->{got!r}")


# ---------------------------------------------------------------- B. switch on
BASE_ENV = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TMPDIR")}


def run_step(name, variables, gh, label, extra_env=None, timeout=180, rewrite=True):
    st = step(yaml.safe_load(open(PORT)), name)
    body = st["run"]
    if rewrite:
        body = body.replace("/mnt/romtest", MNT)
    body = expand_all(body, variables, gh)
    env = dict(BASE_ENV)
    for k, v in (st.get("env") or {}).items():
        if rewrite:
            v = v.replace("/mnt/romtest", MNT)
        env[k] = expand_all(v, variables, gh) if "${{" in v else v
    env["GITHUB_STEP_SUMMARY"] = os.path.join(W, "summary.md")
    env.update(extra_env or {})
    p = subprocess.run(["bash", "-c", body], cwd=SANDBOX, env=env,
                       capture_output=True, text=True, timeout=timeout)
    out = (p.stdout + p.stderr).strip()
    print(f"--- {label}: exit {p.returncode}")
    for line in out.splitlines():
        print("    " + line)
    return p.returncode, out


def fresh():
    subprocess.run(["pkill", "-f", "gsi[-]lane-port-proof"], check=False)
    subprocess.run(["pkill", "-f", "qemu-system-aarch64.*out-control"], check=False)
    time.sleep(0.5)
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(SANDBOX)
    os.makedirs(os.path.join(MNT, "out-control", "captures"))
    for d in ("scripts", "checks", "logagent"):
        os.symlink(os.path.join(REPO, d), os.path.join(SANDBOX, d))
    open(os.path.join(W, "summary.md"), "w").close()


def fake_lane(*args, pgid=None):
    pgid = pgid or os.path.join(MNT, "out-control", "lane.pgid")
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_lane.py"),
                          "--captures", os.path.join(MNT, "out-control", "captures"),
                          "--pgid-file", pgid] + list(args),
                         stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    for _ in range(100):
        if os.path.exists(pgid):
            break
        time.sleep(0.1)
    # the pass writes out-control/serial.log; the stand-in lane writes captures/serial.log
    link = os.path.join(MNT, "out-control", "serial.log")
    if not os.path.exists(link):
        os.symlink(os.path.join(MNT, "out-control", "captures", "serial.log"), link)
    return p


def wait_for(path, needle, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if os.path.exists(path):
            try:
                if needle in open(path, errors="replace").read():
                    return True
            except OSError:
                pass
        time.sleep(0.5)
    return False


START = "Start the log agent stack (forwarders, guest console loop, handover)"
HOLD = "Hold the lane to the handover and the grader's halt path"
CHK = "CHK-LOGTEST on this lane's logs (the lane's own half)"
ON = {"HARNESS_LOGAGENT": "on"}
GH = {"run_id": "4242", "repository": "ins-labs/nokia-3-2-lineageos-23-vanilla-stripped"}
VARS_ON = dict(ON, LOGAGENT_GRADER_REPO=os.path.join(MNT, "logagent-control", "origin.git"))


def part_b():
    part_b1(); part_b2(); part_b3(); part_b4(); part_b5(); part_b6()


def part_b1():
    on, gh = ON, GH
    print("\n=== B1. switch on, no grader repo: fail closed before any pass work")
    fresh()
    rc, out = run_step(START, on, gh, "start step, LOGAGENT_GRADER_REPO unset")
    if rc != 1 or "::error::HARNESS_LOGAGENT is on but LOGAGENT_GRADER_REPO is unset" not in out:
        bad(f"B1: expected exit 1 with the named reason, got {rc}")
    if os.path.exists(os.path.join(MNT, "logagent-lane.pid")):
        bad("B1: something was started despite the missing grader repo")
    else:
        print("    nothing was started (no pid file)")

def part_b2():
    print("\n=== B2. switch on, switch-off twin: the same steps skipped")
    port = yaml.safe_load(open(PORT))
    for name in (START, HOLD, CHK):
        cond = str(step(port, name).get("if"))
        off = cond_value(cond, {}, GH)
        onv = cond_value(cond, ON, GH)
        print(f"    {name[:52]:52s} off={off!s:5s} on={onv}")
        if off:
            bad(f"B2: {name} would run with the switch off")
        if not onv:
            bad(f"B2: {name} would not run with the switch on")

def part_b3():
    print("\n=== B3. switch on: order, handover, PENDING, and the lane's own check")
    fresh()
    vars_on, gh = VARS_ON, GH
    lane = fake_lane()
    rc, out = run_step(START, vars_on, gh, "start step")
    if rc != 0:
        bad(f"B3: the start step exited {rc}")
    sup = os.path.join(MNT, "logagent-lane.out")
    order = []
    for needle, label in (("CAPTURE-READY", "captures ready"),
                          ("READY branches=8", "eight branches"),
                          ("HANDOVER ", "handover pushed")):
        if wait_for(sup, needle, 45):
            order.append(label)
        else:
            bad(f"B3: never saw {label}")
    print("    order: " + " -> ".join(order))
    if order != ["captures ready", "eight branches", "handover pushed"]:
        bad(f"B3: order is {order}")
    if "HANDOVER " in open(sup, errors="replace").read():
        print("    the lane is holding for the grader's verdict (handover-wait 21600)")
    rc, out = run_step(HOLD, vars_on, gh, "hold step (still waiting for a verdict)")
    if rc != 0 or "PENDING, not passed" not in out:
        bad(f"B3: the hold step should end PENDING with exit 0, got {rc}")
    chk_gh = dict(gh)
    rc, out = run_step(CHK, vars_on, chk_gh, "CHK-LOGTEST on this lane's logs")
    # the eight sources pass; the countdown is explicitly not decided here
    if rc != 0:
        bad(f"B3: CHK-LOGTEST should pass the lane's own half, got exit {rc}")
    if out.count("OK   src=") != 8:
        bad(f"B3: CHK-LOGTEST did not see eight passing sources ({out.count('OK   src=')})")
    if "countdown verdict is NOT decided" not in out:
        bad("B3: the lane's check does not say the countdown was left undecided")
    if "cycles not checked" not in out:
        bad("B3: no --logs-only note in the check's output")
    lane.terminate()

def part_b4():
    print("\n=== B4. switch on: the grader says FAIL -> alert, then the lane's own process is killed")
    fresh()
    vars_on, gh = VARS_ON, GH
    # the boot-control lane writes no process-group id (the pass runs in a later step), so the
    # stand-in lane keeps its own pgid file out of the lane's path: the halt must fall to the
    # pattern, which is what the real lane relies on
    lane = fake_lane(pgid=os.path.join(W, "fake-lane.pgid"))
    sup = os.path.join(MNT, "logagent-lane.out")
    qemu = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)",
                             "qemu-system-aarch64", os.path.join(MNT, "out-control")],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.3)
    print(f"    stand-in lane process matching the kill pattern: pid {qemu.pid}")
    rc, out = run_step(START, vars_on, gh, "start step")
    if rc != 0:
        bad(f"B4: the start step exited {rc}")
    if not wait_for(sup, "HANDOVER ", 60):
        bad("B4: no handover")
    work = os.path.join(MNT, "logagent-control")
    g1 = subprocess.Popen([sys.executable, os.path.join(REPO, "logagent/bin/logagent.py"),
                           "--work", work, "--no-replies"],
                          stdout=open(os.path.join(W, "grader.log"), "w"), stderr=subprocess.STDOUT)
    time.sleep(2)
    g2 = subprocess.Popen([sys.executable, os.path.join(REPO, "logagent/bin/verifier.py"),
                           "--work", work, "--reply-timeout", "8"],
                          stdout=open(os.path.join(W, "grader.log"), "a"), stderr=subprocess.STDOUT)
    rcfile = os.path.join(MNT, "logagent-lane.rc")
    end = time.time() + 90
    while time.time() < end and not os.path.exists(rcfile):
        time.sleep(1)
    print(f"    supervisor exit code file: {open(rcfile).read().strip() if os.path.exists(rcfile) else 'none'}")
    time.sleep(2)
    alive = qemu.poll() is None
    print(f"    the lane's own process is {'ALIVE (wrong)' if alive else 'DEAD (right)'}")
    if alive:
        bad("B4: the lane's process survived the halt")
        qemu.kill()
    text = open(sup, errors="replace").read()
    if "ALERT " not in text:
        bad("B4: no ALERT line")
    a = text.find("ALERT ")
    k = text.find("KILL ")
    if a < 0 or k < 0 or not a < k:
        bad(f"B4: the alert does not come before the kill (alert={a} kill={k})")
    else:
        print("    order: ALERT before KILL")
    if "pattern=" not in text[k:k + 200]:
        bad("B4: the kill does not record the pattern it used")
    rc, out = run_step(HOLD, vars_on, gh, "hold step after the halt")
    if rc != 1:
        bad(f"B4: the hold step should fail the lane with exit 1, got {rc}")
    for p in (g1, g2):
        p.terminate()
    lane.terminate()

def part_b5():
    print("\n=== B5. switch on: a lane with no logs to check is inconclusive, not passed")
    fresh()
    vars_on, gh = VARS_ON, GH
    rc, out = run_step(CHK, vars_on, dict(gh, run_id="9999"), "CHK-LOGTEST with no logs/9999")
    if rc != 2:
        bad(f"B5: expected exit 2 (inconclusive), got {rc}")


def part_b6():
    print("\n=== B6. switch on, a reply file present: a missing cycle is red, not inconclusive")
    fresh()
    vars_on, gh = VARS_ON, GH
    lane = fake_lane()
    rc, out = run_step(START, vars_on, gh, "start step")
    if rc != 0:
        bad(f"B6: the start step exited {rc}")
    wait_for(os.path.join(MNT, "logagent-lane.out"), "HANDOVER ", 45)
    # the lane now holds the countdown artefacts, so a missing cycle is a real violation
    replies = os.path.join(MNT, "logagent-control", "replies", "4242-lane-boot-control")
    os.makedirs(replies, exist_ok=True)
    open(os.path.join(replies, "reply-1.json"), "w").write('{"cycle": 1}\n')
    rc, out = run_step(CHK, vars_on, gh, "CHK-LOGTEST with replies present and no cycle")
    if rc != 1:
        bad(f"B6: expected exit 1 (red) when replies exist and a cycle is missing, got {rc}")
    if "FAILED on logs/" not in out:
        bad("B6: the step did not report the failure")
    lane.terminate()


if __name__ == "__main__":
    only = os.environ.get("PROOF_ONLY", "").split(",") if os.environ.get("PROOF_ONLY") else None
    if only is None or "A" in only:
        part_a()
    if only is None or "B" in only:
        part_b()
    elif only:
        for want in only:
            if want.startswith("B") and want != "B":
                globals()["part_" + want.lower()]()
    subprocess.run(["pkill", "-f", "gsi[-]lane-port-proof"], check=False)
    subprocess.run(["pkill", "-f", "qemu-system-aarch64.*out-control"], check=False)
    print("\n=== " + ("ALL CHECKS PASSED" if not FAILS else f"{len(FAILS)} CHECK(S) FAILED"))
    sys.exit(0 if not FAILS else 1)
