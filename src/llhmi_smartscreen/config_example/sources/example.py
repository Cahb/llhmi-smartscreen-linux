"""Example source plugin: synthetic data. Copy it as a template for your own sources.

A plugin defines NAME and make(). make() returns poll(), which the daemon calls every
TICK seconds in a background thread. poll() returns (online, {key: value}):
  online False -> the page shows OFFLINE and blank values (and is skipped in the cycle by default)
  value None   -> that row is blank
Keep poll() reasonably fast; slow sources only delay their own data, never the screen.
Typical real sources: an HTTP /metrics endpoint, a Prometheus query, a file, a socket.
"""
import math
import time

NAME = "example"


def make():
    t0 = time.time()

    def poll():
        t = time.time() - t0
        return True, {
            "ex_sine": 50 + 45 * math.sin(t / 10),
            "ex_count": int(t),
            "ex_state": 1 if int(t / 20) % 2 else 2,  # index into WORDS: IDLE / BUSY
            "ex_dec": 1.5 + math.sin(t / 7),
        }

    return poll
