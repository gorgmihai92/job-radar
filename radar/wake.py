"""Is the computer really awake and online? A Mac with its lid closed wakes for a few seconds now and then
(a "dark wake"): macOS runs a missed daily search then, and it loses the internet half way."""
import socket
import subprocess
import sys
import time


def awake():
    """False in a dark wake (the screen cannot be on); True when it cannot tell, or not on a Mac."""
    if sys.platform != "darwin":
        return True
    try:
        out = subprocess.run(["pmset", "-g", "systemstate"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return True
    caps = next((l.split(":", 1)[-1] for l in out.splitlines() if "Capabilities" in l), "").split()
    return not caps or "Graphics" in caps


def online(hosts=("api.anthropic.com", "treg.to"), timeout=5):
    for h in hosts:
        try:
            socket.create_connection((h, 443), timeout=timeout).close()
        except OSError:
            return False
    return True


def ready(wait=0, every=30):
    """Awake and online, checking again for up to `wait` seconds."""
    until = time.time() + wait
    while True:
        if awake() and online():
            return True
        if time.time() >= until:
            return False
        time.sleep(every)


OFFLINE = ("nodename nor servname", "Network is unreachable", "Connection error", "No route to host")


def offline_run(errors):
    """The run lost the internet (most of what it asked failed for that)."""
    errors = errors or []
    return sum(any(w in str(x) for w in OFFLINE) for x in errors) >= 2
