#!/usr/bin/env python3
"""Keep a client attached to the guest's second virtio console (hvc1) and pump lines in.

QEMU exposes hvc1 as a unix socket (-chardev socket,path=hvc1.sock,logfile=hvc-console.log).
QEMU only writes that logfile while a client is attached - a socket chardev with no client
writes nowhere - so something has to stay connected for the whole pass. This process does
that, and forwards every line the harness writes to console-in.fifo into the guest, which is
how a run types into the root shell on hvc1.

usage: console-tap.py <outdir>
"""
import errno
import os
import select
import socket
import sys
import time

out = sys.argv[1]
sock_path = os.path.join(out, "hvc1.sock")
fifo_path = os.path.join(out, "console-in.fifo")
state_path = os.path.join(out, "console-tap.state")


def note(msg):
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(state_path, "a") as fh:
        fh.write("%s %s\n" % (stamp, msg))


def main():
    if not os.path.exists(fifo_path):
        os.mkfifo(fifo_path, 0o600)
    # O_RDWR keeps the fifo open with no writer, so select() never sees a permanent EOF.
    fifo = os.open(fifo_path, os.O_RDWR | os.O_NONBLOCK)
    note("tap-started")
    while True:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        try:
            sock.connect(sock_path)
        except OSError as exc:
            note("connect-failed %s" % exc)
            sock.close()
            time.sleep(1)
            continue
        sock.setblocking(False)
        note("connected")
        try:
            while True:
                readable, _, _ = select.select([fifo, sock], [], [], 5)
                if sock in readable:
                    # Drain the guest side too: an unread socket would eventually block the
                    # guest's console writer. QEMU logs the same bytes to hvc-console.log.
                    try:
                        if not sock.recv(65536):
                            raise ConnectionError("guest closed the port")
                    except BlockingIOError:
                        pass
                if fifo in readable:
                    try:
                        line = os.read(fifo, 4096)
                    except OSError as exc:
                        if exc.errno == errno.EAGAIN:
                            continue
                        raise
                    if line:
                        sock.sendall(line)
        except (ConnectionError, OSError) as exc:
            note("disconnected %s" % exc)
        finally:
            sock.close()
            time.sleep(1)


main()
