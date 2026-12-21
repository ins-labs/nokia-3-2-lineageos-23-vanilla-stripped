#!/usr/bin/env python3
"""Ordering: a real Settings surface is captured where it is found, and the intent goes out the
moment the animation stops.

Run 50810873822, in one lane, showed both halves of the defect this suite guards.

1. The window loop broke only when a real Settings surface existed AND init.svc.bootanim was not
   running. A real Settings surface existed at attempts 1-3 (settings_window=yes, component
   com.android.settings/.Settings$MyDeviceInfoActivity, settings=20, uptimes 822/840/857) under
   bootanim_svc=running, so the loop refused all three and kept polling. The animation stopped at
   925, after the window was gone, and the lane ended with no frame at all.

2. The animation wait keyed on service.bootanim.exit while the loop and the gate key on
   init.svc.bootanim. They disagreed for 167 seconds: exit=1 at uptime 758, init.svc.bootanim
   running until 925. The trigger and the code that acted on it were reading different switches.

This suite pins the shape of the fix in scripts/harness-vendor/harness-win.sh. It does not run the
loop (that needs a guest); it pins the conditions so a later edit cannot quietly put the animation
back in front of the picture.
"""
import pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "harness-vendor" / "harness-win.sh"


def main():
    text = SCRIPT.read_text()
    fails = 0

    def check(name, ok, detail=""):
        nonlocal fails
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""))
        if not ok:
            fails += 1

    check("the loop's break no longer tests the animation", '"${anim:-}" != running' not in text)
    break_at = text.index('  if [ -n "$surface" ]; then\n    win_state=found')
    check("the loop breaks on a real Settings surface", break_at > 0)
    marker = text.index("HARNESS-WIN-WINDOW-ANIM-RUNNING attempt=$attempt")
    check("the loop records that the surface was found under a running animation", marker > 0)
    check("the animation marker sits inside the break, before the break itself",
          break_at < marker < text.index("    break\n  fi", break_at))
    check("the wait reads init.svc.bootanim", 'case "$(getprop init.svc.bootanim)" in running) sleep 1' in text)
    check("the wait is bounded", 'while [ "$ba2" -lt 420 ]' in text)
    check("the wait says what it ended on", "HARNESS-WIN-BOOTANIM-SVC state=$(getprop init.svc.bootanim)" in text)
    check("the loop polls at one second while the animation is running",
          'w=0\n    while [ "$w" -lt 10 ]; do\n      sleep 1' in text)
    check("the fast poll ends early when the animation stops",
          '[ "$(getprop init.svc.bootanim)" != running ] && break' in text)
    check("the capture stage takes the picture without the settle delay when the loop found a surface",
          "HARNESS-WIN-CAPTURE-NOW attempt=$n" in text and '"${win_state:-missing}" = found' in text)
    check("the surface, not the resumed activity, decides the attempt",
          'if [ -z "$surface_now" ]; then' in text)
    check("a lost resumed activity after the screencap no longer discards the frame",
          "surface=yes keeping the frame" in text)
    after = text.index("surface=yes keeping the frame")
    check("that line is not followed by a continue",
          "continue" not in text[after:after + 400].split("\n")[1])

    print(f"{fails} failing")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
