#!/bin/bash
# Test that the background gentle dance stops cleanly with a given signal.
# Run on the Pi:  bash ~/robot/test_stop.sh INT   (or TERM)
SIG=${1:-INT}
PAT='^\.venv/bin/python -u gentle_dance'
cd ~/robot || exit 1

pgrep -f "$PAT" >/dev/null && { echo "a dance is already running; stop it first"; exit 1; }
(setsid nohup .venv/bin/python -u gentle_dance.py > test_stop.log 2>&1 < /dev/null &)
sleep 10
pgrep -f "$PAT" >/dev/null || { echo "RESULT: dance exited before the stop test"; cat test_stop.log; exit 1; }
pkill -"$SIG" -f "$PAT"
for _ in $(seq 1 20); do pgrep -f "$PAT" >/dev/null || break; sleep 0.5; done
pgrep -f "$PAT" >/dev/null && echo "RESULT: still running after SIG$SIG" || echo "RESULT: stopped by SIG$SIG"
echo "--- dance log:"; cat test_stop.log
echo "--- motors now:"; .venv/bin/python read_motors.py | grep -E "^ID|torque"
