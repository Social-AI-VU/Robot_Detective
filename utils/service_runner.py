"""
Keep the Robot Detective services (Redis, ElevenLabs TTS, GPT, Dialogflow) running.

The launcher (start_robot_detective.bat) uses this in two ways:

    python utils/service_runner.py <name> <command ...>
        Run one service in this window, e.g. `elevenlabs run-elevenlabs-tts`. Its output is shown
        here and also written to logs/service_<name>.log, so an error message is kept even when
        the service crashes. When the service stops, it is started again after a few seconds.
        Close the window (or press Ctrl+C) to stop it for good.

    python utils/service_runner.py --ensure <name> [<name> ...]
        Start, each in its own window, the services from the list that are not running yet.
        The launcher runs this before every episode, so a crashed or closed service is started
        again instead of the episode waiting for it forever.

    python utils/service_runner.py --restart <name> [<name> ...]
        Restart these services (fresh, without leftovers from an earlier episode). The launcher does
        this for Dialogflow and GPT before every episode: an episode that was stopped with Ctrl+C can
        leave its component behind, and that leftover then also answers every request of the next
        episode (Dialogflow: an empty transcript; GPT: a second reply that can win the race), which
        shows up as "sorry, ik verstond je niet" in a loop.

A SIC service registers under the laptop's network address at the moment it starts. After switching
networks (home, university, a router) a service that was left running is still listed under the old
address, so the episode cannot reach it ("Could not connect to ElevenLabsTTSService"). --ensure
therefore also restarts every running service whose recorded address (logs/service_ips.json) differs
from the laptop's current address, or that has no recorded address.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
LOG_DIR = REPO / "logs"
IP_FILE = LOG_DIR / "service_ips.json"  # name -> laptop address the running service registered under

# name -> (window title, command)
SERVICES = {
    "redis": ("Redis", ["python", "run_datastore.py", "--data-dir", "RAG_Vectors"]),
    "elevenlabs": ("ElevenLabs TTS", ["run-elevenlabs-tts"]),
    "gpt": ("GPT", ["run-gpt"]),
    "dialogflow": ("Dialogflow", ["run-dialogflow"]),
    # Voice detection for nardial's vad_endpointing (stop listening when a child goes quiet).
    "vad": ("Voice Detection", ["run-voice-detection"]),
}
QUICK_FAIL_SECONDS = 15   # a service that stops sooner than this is restarted more slowly


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def current_ip():
    """The laptop address SIC registers services under (the same function SIC itself uses)."""
    try:
        from sic_framework.core.utils import get_ip_adress
        return get_ip_adress()
    except Exception:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]


def _read_ips():
    try:
        return json.loads(IP_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_ip(name, ip):
    ips = _read_ips()
    ips[name] = ip
    try:
        IP_FILE.write_text(json.dumps(ips, indent=2), encoding="utf-8")
    except Exception:
        pass


def run_forever(name, command):
    LOG_DIR.mkdir(exist_ok=True)
    log_path = LOG_DIR / f"service_{name}.log"
    exe = shutil.which(command[0]) or command[0]
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    while True:
        started = time.monotonic()
        ip = current_ip()
        _write_ip(name, ip)
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n[{now()}] starting: {' '.join(command)}  (laptop address {ip})\n")
            log.flush()
            proc = subprocess.Popen([exe] + command[1:], cwd=REPO, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
            try:
                for line in proc.stdout:
                    sys.stdout.write(line)
                    sys.stdout.flush()
                    log.write(line)
                    log.flush()
                code = proc.wait()
            except KeyboardInterrupt:
                proc.terminate()
                log.write(f"[{now()}] {name} stopped with Ctrl+C\n")
                return
            ran = time.monotonic() - started
            wait = 3 if ran > QUICK_FAIL_SECONDS else 15
            message = f"[{now()}] {name} stopped (exit code {code}) after {ran:.0f} s; restarting in {wait} s"
            log.write(message + "\n")
        print("\n" + message + "  (close this window to stop it for good)", flush=True)
        try:
            time.sleep(wait)
        except KeyboardInterrupt:
            return


def _service_processes():
    """(pid, command line) of every running service process; the guard (service_runner.py) itself excluded."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe' OR Name LIKE 'run-%'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    procs = []
    for line in out.splitlines():
        pid, _, cmd = line.partition("\t")
        if pid.strip().isdigit() and "service_runner.py" not in cmd:
            procs.append((int(pid), cmd))
    return procs


def _guard_pids(name):
    """pids of the service_runner.py windows that keep this service running."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    pids = []
    for line in out.splitlines():
        pid, _, cmd = line.partition("\t")
        if pid.strip().isdigit() and f"service_runner.py {name} " in cmd + " ":
            pids.append(int(pid))
    return pids


def _marker(name):
    return "run_datastore.py" if name == "redis" else SERVICES[name][1][0]


def running_services():
    """Names of the services that are running now (by their command line)."""
    procs = _service_processes()
    return {name for name in SERVICES if any(_marker(name) in cmd for _, cmd in procs)}


def restart(names):
    """Stop the service processes; a guarded window starts them again, otherwise start a new window."""
    stopped = []
    for name in names:
        pids = [pid for pid, cmd in _service_processes() if _marker(name) in cmd]
        for pid in pids:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        if pids:
            stopped.append(name)
            print(f"[services] restarting {SERVICES[name][0]}...", flush=True)
    # wait for the guards to bring them back (they restart after 3 s); start the ones without a guard
    deadline = time.monotonic() + 12
    while stopped and time.monotonic() < deadline and not set(stopped) <= running_services():
        time.sleep(1)
    ensure([n for n in names if n not in running_services()], check_address=False)
    return stopped


def ensure(names, check_address=True):
    running = running_services()
    if check_address:
        ip, ips = current_ip(), _read_ips()
        stale = [n for n in names if n in running and ips.get(n) != ip]
        for n in stale:
            was = ips.get(n)
            print(f"[services] {SERVICES[n][0]} was started on " + (f"address {was}" if was else "an unknown address")
                  + f", the laptop is now on {ip}: restarting it", flush=True)
        if stale:
            # Stop the guard window too (not only the service in it): a window started before the
            # address was recorded would keep restarting the service without recording it.
            for n in stale:
                for pid in _guard_pids(n) + [pid for pid, cmd in _service_processes() if _marker(n) in cmd]:
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
            time.sleep(2)
            running = running_services()
    missing = [n for n in names if n not in running]
    for name in missing:
        title, command = SERVICES[name]
        inner = (f'cd /d "{REPO}" && call .venv\\Scripts\\activate.bat && '
                 f'python utils\\service_runner.py {name} {" ".join(command)}')
        subprocess.Popen(f'start "{title}" cmd /k "{inner}"', shell=True, cwd=REPO)
        print(f"[services] {title} was not running; started it again", flush=True)
    if not missing:
        print("[services] all needed services are running", flush=True)
    return missing


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1
    if args[0] == "--restart":
        if restart([a for a in args[1:] if a in SERVICES]):
            print("[services] giving them 5 seconds to start...", flush=True)
            time.sleep(5)
        return 0
    if args[0] == "--ensure":
        missing = ensure([a for a in args[1:] if a in SERVICES])
        if missing:
            print("[services] giving them 10 seconds to start...", flush=True)
            time.sleep(10)
        return 0
    name, command = args[0], args[1:] or SERVICES[args[0]][1]
    run_forever(name, command)
    return 0


if __name__ == "__main__":
    sys.exit(main())
