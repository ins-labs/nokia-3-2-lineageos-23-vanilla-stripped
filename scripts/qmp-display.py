#!/usr/bin/env python3
"""Local-only display and input for this harness's disposable QEMU guest."""
import argparse
import json
import socket
import sys
import time
from pathlib import Path


class QMP:
    def __init__(self, wire):
        self.wire = wire
        self.next_id = 0
        if "QMP" not in self.receive():
            raise RuntimeError("missing QMP greeting")
        self.call("qmp_capabilities")

    def receive(self):
        data = self.wire.readline(65536)
        if not data:
            raise RuntimeError("QMP socket closed")
        return json.loads(data)

    def call(self, command, **arguments):
        self.next_id += 1
        request = {"execute": command, "arguments": arguments, "id": self.next_id}
        self.wire.write(json.dumps(request).encode() + b"\r\n")
        self.wire.flush()
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            reply = self.receive()
            if reply.get("id") != self.next_id:
                continue
            if "error" in reply:
                raise RuntimeError(f"{command}: {reply['error']}")
            if "return" in reply:
                return reply["return"]
            raise RuntimeError(f"invalid reply to {command}")
        raise TimeoutError(f"QMP timed out: {command}")


def point(x, y, width, height):
    if not (width > 1 and height > 1 and 0 <= x < width and 0 <= y < height):
        raise ValueError("pointer is outside the given framebuffer")
    return [
        {"type": "abs", "data": {"axis": axis, "value": round(pos * 32767 / (size - 1))}}
        for axis, pos, size in (("x", x, width), ("y", y, height))
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outdir", type=Path, help="the running harness VM's output directory")
    commands = parser.add_subparsers(dest="action", required=True)
    shot = commands.add_parser("shot")
    shot.add_argument("name", help="new PPM basename, stored in outdir/qmp-private/frames")
    for action in ("move", "tap", "route"):
        p = commands.add_parser(action)
        for key in ("x", "y", "width", "height"):
            p.add_argument(key, type=int)
    key = commands.add_parser("key")
    key.add_argument("qcode", help="QEMU qcode such as tab, ret, esc")
    args = parser.parse_args()
    private = args.outdir.resolve() / "qmp-private"
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(8)
        sock.connect(str(private / "control.sock"))
        with sock.makefile("rwb") as wire:
            qmp = QMP(wire)
            if args.action == "shot":
                if Path(args.name).name != args.name or not args.name.endswith(".ppm"):
                    raise ValueError("supply a PPM basename, not a path")
                frames = private / "frames"
                frames.mkdir(mode=0o700, exist_ok=True)
                frame = frames / args.name
                if frame.exists() or frame.is_symlink():
                    raise ValueError("use a new frame filename")
                qmp.call("screendump", filename=str(frame))
                if not frame.is_file() or frame.stat().st_size == 0:
                    raise RuntimeError("QEMU did not write a framebuffer")
                print(frame)
            elif args.action in ("move", "tap", "route"):
                events = point(args.x, args.y, args.width, args.height)
                if args.action in ("tap", "route"):
                    devices = qmp.call("query-mice")
                    print(json.dumps({
                        "current_pointer": [device for device in devices if device.get("current")],
                        "pointer_devices": devices,
                        "protocol_abs_range": [0, 32767],
                        "per_device_axis_range_reported_by_qmp": False,
                        "screen_xy": [args.x, args.y],
                        "qmp_abs_xy": [e["data"]["value"] for e in events],
                    }, separators=(",", ":")), flush=True)
                if args.action == "route":
                    return
                qmp.call("input-send-event", events=events)
                if args.action == "tap":
                    for down in (True, False):
                        qmp.call("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
                        if down:
                            time.sleep(0.08)
            else:
                for down in (True, False):
                    qmp.call("input-send-event", events=[{"type": "key", "data": {"key": {"type": "qcode", "data": args.qcode}, "down": down}}])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
