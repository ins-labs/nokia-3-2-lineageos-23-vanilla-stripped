#!/system/bin/sh
# The four live evidence lines a lane has to produce, one helper each, so harness-win.sh
# stays readable and each line can be tested on its own.
#
# 1. frame: bytes, sha256 and a content verdict for the captured PNG. The guest image has no
#    PNG decoder (no python3, no zlib tool), so the guest prints bytes+hash and the verdict is
#    computed by the host from the same bytes; the line says source=host|guest so a reader knows
#    which half came from where. When no decoder is reachable the line says verdict=unknown and
#    why, rather than guessing a page out of a byte count.
# 2. focus: resumed activity (no head) plus mCurrentFocus/mFocusedApp from dumpsys window.
# 3. anr: the /data/anr listing and the head of the newest trace file, not a logcat line about it.
# 4. logcat: one durable file per boot plus a heartbeat carrying a timestamp and the last line id.

SELF_DIR=$(cd "$(dirname "$0")" 2>/dev/null && pwd)

frame_line() { # $1=png path, $2=attempt
  png=$1; attempt=$2
  if [ ! -s "$png" ]; then
    echo "attempt=$attempt verdict=absent bytes=0 sha256=none reason=no PNG at $png"
    return 0
  fi
  bytes=$(wc -c < "$png" | tr -d ' ')
  hash=$(sha256sum "$png" 2>/dev/null | cut -d' ' -f1)
  if command -v python3 >/dev/null 2>&1; then
    verdict=$(python3 "$SELF_DIR/frame-verdict.py" "$png" 2>/dev/null)
    echo "attempt=$attempt bytes=$bytes sha256=${hash:-unreadable} verdict=${verdict:-unknown} source=host"
  else
    echo "attempt=$attempt bytes=$bytes sha256=${hash:-unreadable} verdict=unknown source=guest reason=no PNG decoder on the guest image; the host computes the verdict from these bytes"
  fi
}

focus_line() { # $1=attempt
  resumed=$(dumpsys activity activities 2>/dev/null | grep -aE 'mResumedActivity|topResumedActivity' | tr -d '\r' | tr '\n' '|' | cut -c1-600)
  focus=$(dumpsys window 2>/dev/null | grep -aE 'mCurrentFocus|mFocusedApp' | tr -d '\r' | tr '\n' '|' | cut -c1-400)
  echo "attempt=$1 resumed=${resumed:-none} focus=${focus:-none}"
}

anr_line() { # $1=attempt
  ls=$(ls -1 /data/anr 2>/dev/null | tr '\n' ',')
  newest=$(ls -t /data/anr 2>/dev/null | head -1)
  if [ -n "$newest" ]; then
    head=$(head -3 "/data/anr/$newest" 2>/dev/null | tr -d '\r' | tr '\n' '|' | cut -c1-400)
  else
    head="none - no file in /data/anr"
  fi
  echo "attempt=$1 ls=${ls:-none} newest=${newest:-none} head=${head}"
}

logcat_start() { # $1=out dir, $2=boot tag
  mkdir -p "$1/logcat" 2>/dev/null
  f="$1/logcat/logcat-$2.log"
  logcat -b all -v threadtime >> "$f" 2>/dev/null &
  echo $! > "$1/logcat/logcat-$2.pid"
  echo "HARNESS-LOGCAT-START boot=$2 file=logcat-$2.log pid=$(cat "$1/logcat/logcat-$2.pid" 2>/dev/null) at=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}

logcat_heartbeat() { # $1=out dir, $2=boot tag
  f="$1/logcat/logcat-$2.log"
  last=$(tail -1 "$f" 2>/dev/null | cut -c1-160)
  echo "HARNESS-LOGCAT-BEAT boot=$2 at=$(date -u +%Y-%m-%dT%H:%M:%SZ) bytes=$(wc -c < "$f" 2>/dev/null | tr -d ' ') last=[$last]"
}
