"""Power-station page for the showcase; goes OFFLINE every other 30 s cycle."""
import math
import time

NAME = "show_eco"
T0 = time.time()


def make():
    def poll():
        t = time.time() - T0
        if int(t // 30) % 2:          # offline half the time, to show the OFFLINE state
            return False, {}
        return True, {"eco_bat": 78, "eco_out": 412 + 15 * math.sin(t / 3), "eco_bat_t": 31, "eco_inv_t": 44,
                      "eco_state": 2, "eco_in": 630 + 25 * math.sin(t / 4), "eco_full": 1.4}
    return poll
