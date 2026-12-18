#!/usr/bin/env python3
"""One test pass over a booted Android device, driven only through adb.

Every test returns {name, status, detail}. status is pass, fail or partial. partial is
used where the platform may legitimately lack the surface (an audio player app, for
example) and the honest result is "the framework was there, the app was not"; a partial is
never silently treated as a pass, and the release notes list it as it happened.
"""
import argparse
import json
import os
import re
import struct
import subprocess
import sys
import time
import wave
import xml.etree.ElementTree as ET
import zlib


def run(args, timeout=180, binary=False):
    try:
        p = subprocess.run(args, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, b"" if binary else "", "timeout"
    out = p.stdout if binary else p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    return p.returncode, out, err


class Device:
    def __init__(self, serial):
        self.serial = serial

    def adb(self, *args, timeout=180, binary=False):
        return run(["adb", "-s", self.serial] + list(args), timeout=timeout, binary=binary)

    def shell(self, cmd, timeout=180):
        rc, out, err = self.adb("shell", cmd, timeout=timeout)
        return out.strip(), err.strip()

    def prop(self, name):
        out, _ = self.shell("getprop %s" % name, timeout=60)
        return out.strip()

    def props(self):
        out, _ = self.shell("getprop", timeout=120)
        props = {}
        for line in out.splitlines():
            m = re.match(r"^\[(.+?)\]: \[(.*)\]$", line.strip())
            if m:
                props[m.group(1)] = m.group(2)
        return props

    def resumed(self):
        out, _ = self.shell("dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity' | head -3")
        for line in out.splitlines():
            m = re.search(r"([A-Za-z0-9_.]+)/([A-Za-z0-9_.$]+)", line)
            if m:
                return "%s/%s" % (m.group(1), m.group(2))
        return ""

    def ui(self):
        self.shell("rm -f /sdcard/ui.xml; uiautomator dump --compressed /sdcard/ui.xml >/dev/null 2>&1")
        rc, data, _ = self.adb("exec-out", "cat /sdcard/ui.xml", timeout=120, binary=True)
        if rc != 0 or not data:
            return None
        try:
            return ET.fromstring(data.decode("utf-8", "replace"))
        except ET.ParseError:
            return None

    def nodes(self, root):
        if root is None:
            return []
        return [n for n in root.iter("node")]

    @staticmethod
    def label(n):
        return (n.get("text") or "").strip() or (n.get("content-desc") or "").strip()

    @staticmethod
    def center(n):
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds") or "")
        if not m:
            return None
        x1, y1, x2, y2 = map(int, m.groups())
        return (x1 + x2) // 2, (y1 + y2) // 2

    def tap_node(self, n):
        c = self.center(n)
        if not c:
            return False
        self.shell("input tap %d %d" % c, timeout=60)
        return True

    def tap_text(self, text, contains=True):
        root = self.ui()
        for n in self.nodes(root):
            lab = self.label(n)
            if (text in lab) if contains else (lab == text):
                if self.tap_node(n):
                    return True
        return False

    def key(self, code):
        self.shell("input keyevent %s" % code, timeout=60)

    def screenshot(self, path):
        rc, data, err = self.adb("exec-out", "screencap -p", timeout=180, binary=True)
        if rc != 0 or not data.startswith(b"\x89PNG"):
            return None, "screencap failed: rc=%s bytes=%d %s" % (rc, len(data or b""), err[:200])
        open(path, "wb").write(data)
        return png_stats(data), None


def png_stats(data):
    """(width, height, distinct-byte proxy, bytes) for a PNG produced by screencap."""
    pos, w, h, idat = 8, 0, 0, b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            w, h = struct.unpack(">II", chunk[:8])
        elif ctype == b"IDAT":
            idat += chunk
        elif ctype == b"IEND":
            break
        pos += 12 + length
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        return {"width": w, "height": h, "distinct": 0, "bytes": len(data)}
    sample = raw[:200000]
    return {"width": w, "height": h, "distinct": len(set(sample)), "bytes": len(data)}


def wait_boot(dev, timeout):
    start = time.time()
    while time.time() - start < timeout:
        out, _ = dev.shell("getprop sys.boot_completed", timeout=60)
        if out.strip() == "1":
            return int(time.time() - start)
        time.sleep(10)
    return None


def logcat_crashes(dev):
    out, _ = dev.shell("logcat -b all -d -v brief", timeout=240)
    fatal, anr = [], []
    for line in out.splitlines():
        if "FATAL EXCEPTION" in line:
            fatal.append(line.strip()[:300])
        m = re.search(r"ANR in ([A-Za-z0-9_.]+)", line)
        if m:
            anr.append(m.group(1))
    return {"fatal_exception_lines": fatal[:40], "fatal_count": len(fatal),
            "anr_packages": sorted(set(anr)), "anr_count": len(set(anr))}


def audio_players(dev):
    out, _ = dev.shell("dumpsys audio", timeout=120)
    players = 0
    in_players = False
    for line in out.splitlines():
        if line.strip().startswith("players:"):
            in_players = True
            continue
        if in_players:
            if line.strip().startswith("player piid:") or " piid:" in line:
                players += 1
            elif line.strip() == "":
                continue
    return players


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--serial", required=True)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--screens", required=True)
    ap.add_argument("--apk", required=True)
    ap.add_argument("--apk-package", required=True)
    ap.add_argument("--marker-path", required=True)
    ap.add_argument("--marker-expect", choices=["present", "absent"], required=True)
    ap.add_argument("--expected-release", required=True)
    ap.add_argument("--image-fingerprint", default="")
    ap.add_argument("--boot-timeout", type=int, default=5400)
    args = ap.parse_args()

    os.makedirs(args.screens, exist_ok=True)
    dev = Device(args.serial)
    tests = []

    def record(name, status, detail):
        tests.append({"name": name, "status": status, "detail": detail})
        print("[%s] %s: %s" % (status, name, detail), flush=True)

    def guarded(name, fn):
        t0 = time.time()
        try:
            status, detail = fn()
        except Exception as exc:  # a broken test is a failed test, never a silent skip
            status, detail = "fail", "exception: %r" % (exc,)
        detail = dict(detail) if isinstance(detail, dict) else {"note": str(detail)}
        detail["seconds"] = round(time.time() - t0, 1)
        record(name, status, detail)
        return status

    boot_seconds = wait_boot(dev, args.boot_timeout)
    if boot_seconds is None:
        record("boot_to_sys_boot_completed", "fail", {"note": "sys.boot_completed never became 1"})
        json.dump({"variant": args.variant, "tests": tests, "passed": False},
                  open(args.out, "w"), indent=2)
        return 1
    record("boot_to_sys_boot_completed", "pass", {"seconds_to_boot_completed": boot_seconds})

    props = dev.props()
    identity = {
        "ro.build.version.release": props.get("ro.build.version.release"),
        "ro.build.version.sdk": props.get("ro.build.version.sdk"),
        "ro.lineage.build.version": props.get("ro.lineage.build.version"),
        "ro.lineage.releasetype": props.get("ro.lineage.releasetype"),
        "ro.system.build.fingerprint": props.get("ro.system.build.fingerprint"),
        "ro.build.fingerprint": props.get("ro.build.fingerprint"),
        "ro.product.cpu.abi": props.get("ro.product.cpu.abi"),
        "ro.vndk.version": props.get("ro.vndk.version"),
        "ro.boot.hardware": props.get("ro.boot.hardware"),
        "ro.sf.lcd_density": props.get("ro.sf.lcd_density"),
    }

    def t_identity():
        ok = identity["ro.build.version.release"] == args.expected_release
        if args.image_fingerprint and identity["ro.system.build.fingerprint"]:
            ok = ok and identity["ro.system.build.fingerprint"] == args.image_fingerprint
        return ("pass" if ok else "fail"), {"expected_release": args.expected_release,
                                            "expected_fingerprint": args.image_fingerprint,
                                            "actual": identity}

    def t_marker():
        present = os.path.exists  # placeholder to keep linters quiet
        rc, out, _ = dev.shell("ls -d %s 2>/dev/null" % args.marker_path, timeout=60)
        is_present = bool(out.strip())
        ok = is_present == (args.marker_expect == "present")
        return ("pass" if ok else "fail"), {
            "path": args.marker_path, "expected": args.marker_expect, "found": is_present,
            "note": "present means the untouched source image is running; absent means the stripped one"}

    def t_launcher():
        dev.key("KEYCODE_WAKEUP")
        dev.key("KEYCODE_HOME")
        time.sleep(3)
        resumed = dev.resumed()
        root = dev.ui()
        labels = [Device.label(n) for n in dev.nodes(root) if Device.label(n)]
        icons = len([n for n in dev.nodes(root) if n.get("clickable") == "true"])
        dev.shell("input swipe 540 1700 540 600 400", timeout=60)
        time.sleep(3)
        drawer = dev.ui()
        drawer_items = len([n for n in dev.nodes(drawer) if Device.label(n)])
        shot, err = dev.screenshot(os.path.join(args.screens, "launcher.png"))
        dev.key("KEYCODE_HOME")
        ok = bool(resumed) and icons > 0 and drawer_items > 5 and shot is not None
        return ("pass" if ok else "fail"), {
            "resumed_activity": resumed, "home_clickable_nodes": icons,
            "home_labels_sample": labels[:10], "drawer_labels": drawer_items,
            "screenshot": shot, "screenshot_error": err}

    def t_wallpaper():
        dev.shell("am start -a android.intent.action.SET_WALLPAPER", timeout=120)
        time.sleep(4)
        resumed = dev.resumed()
        root = dev.ui()
        labels = [Device.label(n) for n in dev.nodes(root) if Device.label(n)][:10]
        shot, err = dev.screenshot(os.path.join(args.screens, "wallpaper.png"))
        dev.key("KEYCODE_BACK")
        ok = "wallpaper" in resumed.lower() and len(labels) > 0
        return ("pass" if ok else "fail"), {"resumed_activity": resumed, "labels": labels,
                                            "screenshot": shot, "screenshot_error": err}

    def t_shade():
        before, _ = dev.screenshot(os.path.join(args.screens, "shade-before.png"))
        dev.shell("cmd statusbar expand-notifications", timeout=60)
        time.sleep(3)
        after, err = dev.screenshot(os.path.join(args.screens, "shade-open.png"))
        dev.shell("cmd statusbar collapse", timeout=60)
        time.sleep(1)
        window, _ = dev.shell("dumpsys window windows | grep -i -m3 statusbar", timeout=120)
        changed = bool(before and after and before["distinct"] != after["distinct"])
        return ("pass" if changed else "fail"), {
            "screen_changed": changed, "before": before, "after": after,
            "statusbar_windows": window[:400], "screenshot_error": err}

    def t_settings():
        dev.shell("am start -a android.settings.SETTINGS -W", timeout=180)
        time.sleep(4)
        root = dev.ui()
        entries = []
        for n in dev.nodes(root):
            if n.get("clickable") == "true" and Device.label(n):
                entries.append(n)
        seen, pages, failures = set(), [], []
        for n in entries[:30]:
            name = Device.label(n)
            if name in seen:
                continue
            seen.add(name)
            dev.shell("am start -a android.settings.SETTINGS -W", timeout=180)
            time.sleep(2)
            if not dev.tap_text(name):
                failures.append({"page": name, "why": "row not found on a fresh Settings root"})
                continue
            time.sleep(4)
            resumed = dev.resumed()
            shot, err = dev.screenshot(os.path.join(
                args.screens, "settings-%02d.png" % len(pages)))
            opened = bool(resumed) and resumed != "com.android.settings/.Settings"
            pages.append({"page": name, "resumed_activity": resumed, "opened": opened,
                          "screenshot": shot, "screenshot_error": err})
            if not opened:
                failures.append({"page": name, "why": "tap did not change the activity",
                                 "resumed": resumed})
            dev.key("KEYCODE_BACK")
            time.sleep(2)
        ok = len(pages) >= 10 and not failures
        return ("pass" if ok else "fail"), {"top_level_rows": len(seen), "pages_visited": len(pages),
                                            "pages": pages, "failures": failures}

    def t_camera():
        dev.shell("am start -a android.media.action.STILL_IMAGE_CAMERA", timeout=120)
        time.sleep(6)
        resumed = dev.resumed()
        cam, _ = dev.shell("dumpsys media.camera | grep -i -m5 -E 'Device [0-9]|Number of camera'", timeout=120)
        shot, err = dev.screenshot(os.path.join(args.screens, "camera.png"))
        dev.key("KEYCODE_BACK")
        ok = bool(re.search(r"camera", resumed, re.I)) and shot is not None
        return ("pass" if ok else "fail"), {"resumed_activity": resumed,
                                            "camera_service": cam[:600],
                                            "screenshot": shot, "screenshot_error": err}

    def t_files():
        dev.shell("am start -a android.intent.action.OPEN_DOCUMENT -c android.intent.category.OPENABLE -t '*/*'", timeout=120)
        time.sleep(4)
        resumed = dev.resumed()
        root = dev.ui()
        labels = [Device.label(n) for n in dev.nodes(root) if Device.label(n)][:12]
        shot, err = dev.screenshot(os.path.join(args.screens, "files.png"))
        dev.key("KEYCODE_BACK")
        ok = "documentsui" in resumed.lower() and len(labels) > 0
        return ("pass" if ok else "fail"), {"resumed_activity": resumed, "labels": labels,
                                            "screenshot": shot, "screenshot_error": err}

    def t_contacts():
        dev.shell("am start -a android.intent.action.VIEW -t 'vnd.android.cursor.dir/contact'", timeout=120)
        time.sleep(5)
        resumed = dev.resumed()
        shot, err = dev.screenshot(os.path.join(args.screens, "contacts.png"))
        dev.key("KEYCODE_BACK")
        ok = "contact" in resumed.lower() and shot is not None
        return ("pass" if ok else "fail"), {"resumed_activity": resumed,
                                            "screenshot": shot, "screenshot_error": err}

    def t_dialer():
        dev.shell("am start -a android.intent.action.DIAL", timeout=120)
        time.sleep(5)
        resumed = dev.resumed()
        dev.shell("input text 5551234", timeout=60)
        time.sleep(1)
        root = dev.ui()
        labels = [Device.label(n) for n in dev.nodes(root) if Device.label(n)]
        shot, err = dev.screenshot(os.path.join(args.screens, "dialer.png"))
        dev.key("KEYCODE_BACK")
        typed = any("5551234" in l or "555 1234" in l for l in labels)
        ok = ("dial" in resumed.lower() or "dialer" in resumed.lower()) and typed
        return ("pass" if ok else "fail"), {"resumed_activity": resumed, "digits_visible": typed,
                                            "labels_sample": labels[:10],
                                            "screenshot": shot, "screenshot_error": err}

    def t_apk_install():
        dev.shell("pm uninstall %s" % args.apk_package, timeout=120)
        rc, out, err = dev.adb("install", "-r", "-g", args.apk, timeout=600)
        listed, _ = dev.shell("pm list packages %s" % args.apk_package, timeout=60)
        ok = "Success" in out and args.apk_package in listed
        return ("pass" if ok else "fail"), {"adb_install_rc": rc, "output": out.strip()[:600],
                                            "stderr": err.strip()[:300],
                                            "package_listed": args.apk_package in listed}

    def t_audio():
        flinger, _ = dev.shell("dumpsys media.audio_flinger | head -40", timeout=120)
        hal = "HAL" in flinger or "Output thread" in flinger
        wav = os.path.join(args.screens, "tone.wav")
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
            frames = b"".join(struct.pack("<h", int(12000 * __import__("math").sin(2 * 3.14159 * 440 * i / 44100)))
                              for i in range(44100))
            w.writeframes(frames)
        dev.shell("mkdir -p /sdcard/Download", timeout=60)
        dev.adb("push", wav, "/sdcard/Download/tone.wav", timeout=180)
        attempts = []
        before = audio_players(dev)
        dev.shell("am start -a android.intent.action.VIEW -d file:///sdcard/Download/tone.wav -t audio/x-wav", timeout=120)
        time.sleep(4)
        during_view = audio_players(dev)
        attempts.append({"method": "am start VIEW audio/x-wav", "players_before": before,
                         "players_during": during_view, "resumed": dev.resumed()})
        played = during_view > before
        if not played:
            which, _ = dev.shell("which stagefright tinyplay", timeout=60)
            for tool in [t for t in which.split() if t]:
                out, _ = dev.shell("%s -a -p /sdcard/Download/tone.wav >/dev/null 2>&1 &" % tool, timeout=60)
                time.sleep(2)
                now = audio_players(dev)
                attempts.append({"method": tool, "players_during": now})
                if now > before:
                    played = True
                    break
        if not played:
            # DTMF through the dialer: a system app present on every Android build, and a
            # real AudioTrack through the audio HAL.
            dev.shell("am start -a android.intent.action.DIAL", timeout=120)
            time.sleep(4)
            root = dev.ui()
            tapped = False
            for n in dev.nodes(root):
                if Device.label(n) in ("1", "2", "3", "4", "5"):
                    c = Device.center(n)
                    if c:
                        dev.shell("input swipe %d %d %d %d 900" % (c[0], c[1], c[0], c[1]), timeout=60)
                        tapped = True
                        break
            time.sleep(0.5)
            now = audio_players(dev)
            attempts.append({"method": "dialer DTMF key", "players_during": now, "tapped": tapped})
            played = now > before
            dev.key("KEYCODE_BACK")
        dev.shell("rm -f /sdcard/Download/tone.wav", timeout=60)
        status = "pass" if (hal and played) else ("partial" if hal else "fail")
        return status, {"audio_hal_loaded": hal, "playback_observed": played,
                        "attempts": attempts, "flinger_head": flinger[:500]}

    def t_screenshot():
        shot, err = dev.screenshot(os.path.join(args.screens, "final.png"))
        ok = bool(shot) and shot["bytes"] > 20000 and shot["distinct"] > 30
        return ("pass" if ok else "fail"), {"png": shot, "error": err}

    def t_crashes():
        crashes = logcat_crashes(dev)
        ok = crashes["fatal_count"] == 0 and crashes["anr_count"] == 0
        return ("pass" if ok else "fail"), crashes

    for name, fn in [
        ("identity_matches_image", t_identity),
        ("image_marker", t_marker),
        ("launcher_and_app_drawer", t_launcher),
        ("wallpaper_picker", t_wallpaper),
        ("notification_shade", t_shade),
        ("settings_top_level_pages", t_settings),
        ("camera", t_camera),
        ("files", t_files),
        ("contacts", t_contacts),
        ("dialer", t_dialer),
        ("apk_install", t_apk_install),
        ("audio_playback", t_audio),
        ("screenshot", t_screenshot),
        ("logcat_fatal_and_anr", t_crashes),
    ]:
        guarded(name, fn)

    failed = [t["name"] for t in tests if t["status"] == "fail"]
    partial = [t["name"] for t in tests if t["status"] == "partial"]
    result = {
        "variant": args.variant,
        "identity": identity,
        "boot_seconds": boot_seconds,
        "tests": tests,
        "failed": failed,
        "partial": partial,
        "passed": not failed,
    }
    json.dump(result, open(args.out, "w"), indent=2)
    print(json.dumps({"variant": args.variant, "passed": not failed, "failed": failed,
                      "partial": partial}, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
