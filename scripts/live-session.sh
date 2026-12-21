#!/usr/bin/env bash
# Keep one runner alive and drive the same guest in place, instead of dispatching a new lane for
# every change (INS-ORDER-005).
#
# A GitHub-hosted runner belongs to exactly one job and cannot be reused afterwards, so "long
# lived" here means one job that stays up (the job ceiling is 6h) and keeps the guest running
# while commands arrive. The command channel is the run's own branch, which the pass already
# publishes to: a controller pushes control/<run>.cmd, this loop executes each new line, and
# results go back to control/<run>.out in the same push.
#
# Commands, one per line:
#   capture                 re-run the guest capture script and report the PNG markers
#   restart                 reboot the guest (framework comes back on the same runner)
#   setprop KEY VALUE       set a guest property through the console
#   state                   print boot_completed, bootanim, system_server and the window list
#   digest                  re-run the incident digest over the logcat collected so far
#   stop                    leave the loop and let the pass finish normally
#
# usage: live-session.sh <outdir> <deadline-epoch-seconds>
set -uo pipefail
# live_publish comes from its own file: this shell must not inherit lib.sh, whose `set -e` would
# turn every tolerated failure below into a fatal one.
. "$(cd "$(dirname "$0")" && pwd)/live-publish.sh"

OUT=${1:?outdir}
DEADLINE=${2:-0}
BR="run-logs/${GITHUB_RUN_ID:-local}"
REPO_DIR="$OUT/live-state/repo"
CMD_REL="control/${GITHUB_RUN_ID:-local}.cmd"
OUT_REL="control/${GITHUB_RUN_ID:-local}.out"
SERIAL="$OUT/serial.log"

say() { printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" | tee -a "$OUT/live-session.out" >&2; }
guest() { printf '%s\r' "$1" > "$OUT/console-in.fifo" 2>/dev/null; }
guest_marker() { # marker text that the guest prints to its own console, so the host can read it
  guest "sh -c 'echo $1=\$(...) > /dev/ttyAMA0'"
}

# The guest side of every command is a single shell line that writes its answer to ttyAMA0, which
# is the console the pass already records. Nothing here changes a setting the harness would not
# change itself; a controller asking for setprop gets exactly that and the line is recorded.
state_cmd='printf "HARNESS-LIVE-STATE boot_completed=%s bootanim=%s system_server=%s\n" "$(getprop sys.boot_completed)" "$(getprop init.svc.bootanim)" "$(pidof -s system_server)" > /dev/ttyAMA0; dumpsys window windows 2>/dev/null | grep -a "Window{" | sed "s/.*u0 //; s/}.*//" | head -8 | tr "\n" "," > /dev/ttyAMA0'

last_line=0
say "live session started, branch $BR, deadline ${DEADLINE:-none}"

while :; do
  [ -f "$OUT/live-state/stop" ] && { say "stop file seen"; break; }
  if [ "${DEADLINE:-0}" -gt 0 ] && [ "$(date +%s)" -ge "$DEADLINE" ]; then say "deadline reached"; break; fi
  # Pull the command file from the branch the pass already owns.
  if [ -d "$REPO_DIR/.git" ]; then
    git -C "$REPO_DIR" fetch -q origin "$BR" >/dev/null 2>&1 || true
    if git -C "$REPO_DIR" show "origin/$BR:$CMD_REL" > "$OUT/live-state/cmd.txt" 2>/dev/null; then
      total=$(wc -l < "$OUT/live-state/cmd.txt" 2>/dev/null || echo 0)
      if [ "${total:-0}" -gt "$last_line" ]; then
        tail -n +$((last_line + 1)) "$OUT/live-state/cmd.txt" | while IFS= read -r line; do
          [ -n "$line" ] || continue
          say "command: $line"
          case "$line" in
            capture)
              guest 'sh /vendor/etc/harness-win.sh'
              printf '%s capture issued at %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$(grep -aoE '^\[ *[0-9]+\.[0-9]+\]' "$SERIAL" | tail -1)" >> "$OUT/live-session.out"
              ;;
            restart)
              guest 'reboot'
              printf '%s restart issued\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" >> "$OUT/live-session.out"
              ;;
            state)
              guest "$state_cmd"
              ;;
            sh\ *)
              # One shell line in the guest's own root console, output on that console where the
              # pass records it. This is the channel Round 2 needs: pm install, input tap,
              # dumpsys cpuinfo, all of it on a disposable VM with no adb.
              cmd=${line#sh }
              guest "$cmd"
              printf '%s sh issued: %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$cmd" >> "$OUT/live-session.out"
              ;;
            guestlog*)
              # The full log lives in the guest (logcat -f) because streaming every line to the
              # console cost a vCPU during boot. Walk it out 400 lines at a time: `guestlog <line>`.
              from=$(printf '%s' "$line" | awk '{print $2}')
              from=${from:-1}
              guest "sh -c 'f=/data/local/tmp/harness-logcat.txt; echo HARNESS-GUESTLOG start=$from total=\$(wc -l < \$f) > /dev/ttyAMA0; sed -n "${from},$((from + 399))p" \$f > /dev/ttyAMA0'"
              printf '%s guestlog from line %s requested\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$from" >> "$OUT/live-session.out"
              ;;
            tombstones)
              # The abort message lives in /data/tombstones, which only the guest can read.
              guest 'f=$(ls -t /data/tombstones 2>/dev/null | head -1); { echo "HARNESS-TOMBSTONE file=$f"; head -60 "/data/tombstones/$f" 2>/dev/null; } > /dev/ttyAMA0'
              printf '%s tombstones requested\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" >> "$OUT/live-session.out"
              ;;
            digest)
              python3 "$(dirname "$0")/stability-digest.py" "$OUT" >> "$OUT/live-session.out" 2>&1 || true
              ;;
            setprop\ *)
              key=$(printf '%s' "$line" | awk '{print $2}')
              value=$(printf '%s' "$line" | awk '{print $3}')
              if printf '%s' "$key" | grep -qE '^[A-Za-z0-9_.-]+$' && printf '%s' "$value" | grep -qE '^[A-Za-z0-9_.:/-]*$'; then
                guest "setprop $key $value"
                printf '%s setprop %s=%s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$key" "$value" >> "$OUT/live-session.out"
              else
                printf '%s refused setprop with unexpected characters: %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$line" >> "$OUT/live-session.out"
              fi
              ;;
            stop)
              say "stop command"
              touch "$OUT/live-state/stop"
              ;;
            *)
              printf '%s unknown command: %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$line" >> "$OUT/live-session.out"
              ;;
          esac
        done
        last_line=$total
      fi
    fi
  fi
  # Publish the console and the answers so the controller can read them from the same branch.
  live_publish "$OUT"
  sleep "${LIVE_SESSION_INTERVAL:-20}"
done
say "live session ended"
