#!/usr/bin/env python3
"""How are the robots doing? Run on the laptop, on the lab network:

    python3 shared/tools/checkup.py          # both robots, the last 7 days
    python3 shared/tools/checkup.py 1        # the last day

Only reads each robot's kip.log and service status. It never talks to the motors, so it's safe while KIP is dancing.
(It sends itself to each robot over ssh; nothing is saved there.)
"""
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

SSH = "/mnt/c/Windows/System32/OpenSSH/ssh.exe"             # WSL can't reach the lab network, Windows can
KEYS = "/mnt/c/Users/*/.ssh/kip_ed25519"
ROBOTS = {                                                  # name: (login, addresses to try, log)
    "kip1": ("milab-kip-white", ("kip1.local", "192.168.57.32"), "~/kip/kip.log"),
    "kip2": ("kip6", ("kip2.local", "192.168.56.208"), "~/robot/kip.log"),
}
SAME_EVENT = dt.timedelta(minutes=10)                       # repeats closer than this count as one

PROBLEMS = (                                                # what to look for in the log, old and new wording
    ("crash", re.compile(r"^Traceback \(most recent call last\)")),
    ("motor alarm", re.compile(r"MOTOR ALARM")),
    ("too hot", re.compile(r"\bhot \{|too hot|getting hot|motors (too )?warm|resting to cool down: ")),
    ("motor not answering", re.compile(r"motor read failed|check failed|can't read the temperature")),
    ("motor may still be on", re.compile(r"torque-off not confirmed|by hand")),
    ("not facing home", re.compile(r"not near home")),
    ("messy shutdown", re.compile(r"warning while ")),
)
STAMP = re.compile(r"^(?:(\d{4}-\d\d-\d\d) )?(\d\d:\d\d:\d\d)\s\s?")
TEMPS = re.compile(r"(?:temps|temperatures|hot|warm|down:|cooled to|start) \{1: (\d+), 2: (\d+)\}", re.IGNORECASE)
CHAINED = ("During handling of the above", "The above exception was")


# --- on the robot ---
def read_log(lines, since):
    """What happened after `since` (datetime): highest and last temperatures, problems, time of the last line.

    Old logs have lines with only a time, or nothing: those get the date, or the time, of the lines before them."""
    when, highest, latest, problems, crash, chained = None, None, None, {}, None, False
    for line in lines:
        line = line.rstrip("\n")
        while m := STAMP.match(line):                       # some lines carry two stamps
            day = m[1] or (when and when.date().isoformat())
            if day:
                new = dt.datetime.fromisoformat(f"{day} {m[2]}")
                if not m[1] and when - new > dt.timedelta(hours=1):
                    new += dt.timedelta(days=1)             # past midnight
                when = new
            line = line[m.end():]
        if when and when < since:
            crash, chained = None, False
            continue
        if crash and line and not line[0].isspace():        # the end of a crash's error text says what went wrong
            crash["text"], crash = line, None
        if line.startswith(CHAINED):
            chained = True
        if m := TEMPS.search(line):
            latest = max(int(m[1]), int(m[2]))
            highest = max(latest, highest or 0)
        for name, pattern in PROBLEMS:
            if not pattern.search(line):
                continue
            if name == "crash" and chained:                 # a second error while handling the first: same crash
                chained = False
                continue
            p = problems.setdefault(name, {"count": 0, "when": None})
            if name == "crash" or not (when and p["when"] and when - p["when"] < SAME_EVENT):
                p["count"] += 1
            p.update(when=when, text=line.strip())
            if name == "crash":
                crash = p
            break
    for p in problems.values():
        p["when"], p["text"] = p["when"] and p["when"].isoformat(" "), p["text"][:150]
    return {"highest": highest, "latest": latest, "problems": problems, "last_line": when and when.isoformat(" ")}


def on_robot(log, days):
    path = os.path.expanduser(log)
    env = {**os.environ, "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}", "LC_ALL": "C"}
    show = subprocess.run(["systemctl", "--user", "show", "kip", "-p", "ActiveState,ActiveEnterTimestamp"],
                          env=env, capture_output=True, text=True).stdout
    result = dict(line.split("=", 1) for line in show.splitlines() if "=" in line)
    if os.path.exists(path):
        with open(path, errors="replace") as f:
            result.update(read_log(f, dt.datetime.now() - dt.timedelta(days=days)))
        result["log_mb"] = os.path.getsize(path) / 1e6
    disk = os.statvfs(os.path.expanduser("~"))
    result["free_gb"] = disk.f_bavail * disk.f_frsize / 1e9
    print(json.dumps(result))


# --- on the laptop ---
def ask(robot, days, key, source):
    """The robot's answer, or {"error": why there is none}."""
    login, addresses, log = ROBOTS[robot]
    for address in addresses:
        cmd = [SSH, "-i", key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", f"{login}@{address}",
               f"python3 - --on-robot '{log}' {days}"]
        try:
            r = subprocess.run(cmd, input=source, capture_output=True, text=True, errors="replace", timeout=60)
        except subprocess.TimeoutExpired:
            return {"error": "connected too slowly (60 s)"}
        if r.returncode == 0:
            return json.loads(r.stdout.strip().splitlines()[-1])
        why = (r.stderr.strip().splitlines() or ["no reason given"])[-1]
        if r.returncode != 255:                             # 255 = ssh itself failed: try the next address
            break
    return {"error": why}


def report(robot, r, days):
    """(text to show, True if all is well)"""
    if "error" in r:
        return f"{robot}  NO ANSWER: {r['error']}\n      Is it switched on, and is this laptop on the lab Wi-Fi?", False
    running = r.get("ActiveState") == "active"
    lines = [f"{robot}  " + (f"running since {r.get('ActiveEnterTimestamp')}" if running
                             else f"NOT RUNNING (service is {r.get('ActiveState', 'unknown')})")]
    if "problems" not in r:
        return "\n".join(lines + ["      no log file found"]), False
    if r["highest"] is None:
        lines.append(f"      temperature: none in the log for the last {days:g} days")
    else:
        lines.append(f"      temperature: last {r['latest']} C, highest {r['highest']} C in {days:g} days (rests at 60)")
    lines.append(f"      last log line {r['last_line'] or 'has no date'}, log {r['log_mb']:.1f} MB, "
                 f"{r['free_gb']:.1f} GB free")
    for name, p in r["problems"].items():
        lines.append(f"      ! {name} x{p['count']}, last {p['when'] or '(no date)'}: {p['text']}")
    if not r["problems"]:
        lines.append("      no problems in the log")
    return "\n".join(lines), running and not r["problems"]


def main():
    if sys.argv[1:2] == ["--on-robot"]:
        return on_robot(sys.argv[2], float(sys.argv[3]))
    days = float(sys.argv[1]) if len(sys.argv) > 1 else 7
    keys = glob.glob(KEYS)
    if not keys:
        sys.exit(f"no ssh key found at {KEYS}")
    key = subprocess.run(["wslpath", "-w", keys[0]], capture_output=True, text=True, check=True).stdout.strip()
    with open(__file__) as f:
        source = f.read()
    with ThreadPoolExecutor() as pool:
        answers = list(pool.map(lambda robot: ask(robot, days, key, source), ROBOTS))
    all_well = True
    for robot, answer in zip(ROBOTS, answers):
        text, well = report(robot, answer, days)
        print(text)
        all_well = all_well and well
    sys.exit(not all_well)


if __name__ == "__main__":
    main()
