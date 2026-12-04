"""Showcase config: 10 pages of made-up data, to show what one theme can do.

Run it without touching your own config:
  SMARTSCREEN_CONFIG=/path/to/showcase smartscreen-build
  smartscreen-upload /path/to/showcase/build/img.dat --yes
  SMARTSCREEN_CONFIG=/path/to/showcase smartscreend
All values come from sources/showcase.py (synthetic, animated). ECOFLOW's source drops
offline every other cycle to show the OFFLINE state.
"""
PAGE_SECONDS = 3

WORDS = ["", ".113 .200", "CHARGING", "SUNNY", "UP", "OK", "PASS", "SHUT", "RISING", "THING"]
STATUS = ["", "OFFLINE", "HOT", "BUSY"]
ALERTS = {"show": [("ai_slots", 3, True, "BUSY")]}

PAGES = [
    dict(title="AI RIG", src="show", rows=[
        ("GPU", "ai_gpu", "%"), ("TPS", "ai_tps", "avg"), ("TEMP", "ai_temp", "C"),
        ("CTX", "ai_ctx", "k / 786k"), ("USERS", "ai_users", ""), ("MEM", "ai_mem", "/ 128 GiB"),
        ("SLOTS", "ai_slots", "/ 3")]),
    dict(title="THIS PC", src="show", rows=[
        ("GPU", "pc_gpu", "%"), ("CPU", "pc_cpu", "%"), ("GPU T", "pc_gpu_t", "C"),
        ("CPU T", "pc_cpu_t", "C"), None, ("RAM", "pc_ram", "/ 32 GiB"), ("LOAD", "pc_load", "")]),
    dict(title="ECOFLOW", src="show_eco", rows=[
        ("BAT", "eco_bat", "%"), ("OUT", "eco_out", "W"), ("BAT T", "eco_bat_t", "C"),
        ("INV T", "eco_inv_t", "C"), ("STATE", "eco_state", ""), ("IN", "eco_in", "W"),
        ("FULL", "eco_full", "h")]),
    dict(title="WEATHER", src="show", rows=[
        ("TEMP", "w_temp", "C"), ("FEELS", "w_feels", "C"), ("HUMID", "w_hum", "%"),
        ("WIND", "w_wind", "km/h"), ("SKY", "w_sky", ""), ("PRESS", "w_press", "hPa"),
        ("RAIN", "w_rain", "mm")]),
    dict(title="NETWORK", src="show", rows=[
        ("DOWN", "n_down", "Mb/s"), ("UP", "n_up", "Mb/s"), ("PING", "n_ping", "ms"),
        ("LOSS", "n_loss", "%"), ("WAN", "n_wan", ""), ("CLIENTS", "n_clients", ""),
        ("DNS", "n_dns", "k/s")]),
    dict(title="NAS", src="show", rows=[
        ("POOL", "s_pool", "%"), ("FREE", "s_free", "TB"), ("DISK T", "s_disk_t", "C"),
        ("IOPS", "s_iops", ""), ("SCRUB", "s_scrub", ""), ("UPTIME", "s_up", "d"),
        ("LOAD", "s_load", "")]),
    dict(title="GITHUB", src="show", rows=[
        ("STARS", "g_stars", ""), ("FORKS", "g_forks", ""), ("ISSUES", "g_issues", ""),
        ("PRS", "g_prs", ""), ("CI", "g_ci", ""), ("COMMITS", "g_commits", ""), None]),
    dict(title="HOME", src="show", rows=[
        ("ROOM", "h_room", "C"), ("CO2", "h_co2", "ppm"), ("HUMID", "h_hum", "%"),
        ("POWER", "h_power", "W"), ("DOOR", "h_door", ""), ("LIGHTS", "h_lights", "on"),
        ("KITCHEN", "h_kitchen", "C")]),
    dict(title="MARKETS", src="show", rows=[
        ("BTC", "m_btc", "k$"), ("ETH", "m_eth", "k$"), ("GOLD", "m_gold", "k$"),
        ("USD", "m_usd", "UAH"), ("TREND", "m_trend", ""), ("PORTF", "m_portf", "%"), None]),
    dict(title="YOUR DATA", src="show", rows=[
        ("YOUR", "y_1", ""), ("DATA", "y_2", ""), ("GOES", "y_3", ""), ("HERE", "y_4", ""),
        ("ANY", "y_word", ""), ("SOURCE", "y_5", ""), ("PLUGIN", "y_6", "")]),
]
