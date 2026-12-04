"""Synthetic, slowly moving values for the showcase pages (no real data)."""
import math
import time

NAME = "show"
T0 = time.time()


def w(base, amp, period, phase=0.0):
    """base +- amp, smooth sine wobble"""
    return base + amp * math.sin((time.time() - T0) / period + phase)


def make():
    def poll():
        t = time.time() - T0
        return True, {
            "ai_gpu": w(88, 10, 4), "ai_tps": w(56, 4, 6), "ai_temp": w(71, 3, 9), "ai_ctx": w(210, 8, 7),
            "ai_users": 1, "ai_mem": w(91, 1, 11), "ai_slots": 2,
            "pc_gpu": w(34, 20, 5), "pc_cpu": w(18, 10, 3), "pc_gpu_t": w(61, 3, 8), "pc_cpu_t": w(55, 4, 6),
            "pc_ram": w(23, 1, 13), "pc_load": w(1.4, 0.4, 5),
            "w_temp": w(18, 1, 20), "w_feels": w(16, 1, 20), "w_hum": w(64, 3, 15), "w_wind": w(12, 4, 7),
            "w_sky": 3, "w_press": w(1013, 2, 30), "w_rain": w(2.4, 0.3, 9),
            "n_down": w(880, 60, 3), "n_up": w(410, 40, 4), "n_ping": w(9, 2, 2), "n_loss": 0,
            "n_wan": 4, "n_clients": 23, "n_dns": w(4.2, 0.6, 5),
            "s_pool": 71, "s_free": 8, "s_disk_t": w(38, 1, 12), "s_iops": w(1200, 300, 3),
            "s_scrub": 5, "s_up": 41, "s_load": w(1.3, 0.3, 6),
            "g_stars": 128, "g_forks": 12, "g_issues": 3, "g_prs": 2, "g_ci": 6, "g_commits": 412,
            "h_room": w(22, 0.5, 25), "h_co2": w(640, 40, 10), "h_hum": w(48, 2, 18), "h_power": w(340, 60, 4),
            "h_door": 7, "h_lights": 4, "h_kitchen": w(21.5, 0.3, 14),
            "m_btc": w(97, 2, 6), "m_eth": w(3, 0.3, 7), "m_gold": 3, "m_usd": 41, "m_trend": 8,
            "m_portf": w(3, 1, 9),
            "y_1": 42, "y_2": 42, "y_3": 42, "y_4": 42, "y_word": 9, "y_5": 42, "y_6": 42,
        }
    return poll
