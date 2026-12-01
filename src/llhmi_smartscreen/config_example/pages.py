"""Example dashboard config. Copy this folder to ~/.config/smartscreen/ and edit.

PAGES: up to 10 pages, exactly 7 rows each: (label, data key, unit) or None.
  src   name of the source plugin that feeds the page (see sources/); its online flag
        drives the red OFFLINE header and blank values.
  label / unit may be a list of alternatives: the first is the default; a source can switch
        live by returning "<key>.label" / "<key>.unit" (the text must be in the list).
Row kinds are fixed by position on every page:
  row 5 (index 4)  word row: the value is an index into WORDS
  row 7 (index 6)  one decimal, max 31.9
  others           whole numbers 0..32767
Placeholders: {RAM_TOTAL} = this machine's RAM in GiB.

Each widget holds at most 10 distinct words (one row's labels across ALL pages, one row's
units, titles, STATUS). build_theme.py checks this. Any text change = rebuild + flash.
"""
PAGE_SECONDS = 8

# word row vocabulary (max 10), index 0 should be "" if you want a blank
WORDS = ["", "IDLE", "BUSY", "CHARGING", "ON BATT"]

# red header words; must start with "" and contain "OFFLINE"
STATUS = ["", "OFFLINE", "STALE", "HOT", "BUSY"]

# red header alerts per source: (data key, threshold, above?, STATUS word)
ALERTS = {
    "pc": [("pc_cpu_temp", 90, True, "HOT"), ("pc_gpu_temp", 90, True, "HOT")],
}

PAGES = [
    # rows: 1 main load | 2 second load | 3 main temp | 4 second temp | 5 word | 6 memory | 7 decimal
    dict(title="THIS PC", src="pc", rows=[
        ("GPU", "pc_gpu", "%"),
        ("CPU", "pc_cpu", "%"),
        ("GPU T", "pc_gpu_temp", "C"),
        ("CPU T", "pc_cpu_temp", "C"),
        None,
        ("RAM", "pc_ram_gib", "/ {RAM_TOTAL} GiB"),
        ("LOAD", "pc_load", ""),
    ]),
    dict(title="EXAMPLE", src="example", rows=[
        ("SINE", "ex_sine", "%"),
        ("COUNT", "ex_count", ""),
        None,
        None,
        ("STATE", "ex_state", ""),
        None,
        ("DEC", "ex_dec", "x"),
    ]),
]

# staged values for photos / testing: `screenctl demo <name>`; {source: {key: value}}
DEMO = {
    "busy": {
        "pc": dict(pc_gpu=97, pc_cpu=64, pc_gpu_temp=71, pc_cpu_temp=68, pc_ram_gib=23.6, pc_load=7.4),
        "example": dict(ex_sine=88, ex_count=1234, ex_state=2, ex_dec=3.1),
    },
}
