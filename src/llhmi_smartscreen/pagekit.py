"""Shared bits of the paged dashboard: config loading, layout constants, word vocabulary.

Used by build_theme.py (bake fonts) and smartscreend.py (pick glyphs at runtime).

Config lives in $SMARTSCREEN_CONFIG (default ~/.config/smartscreen):
  pages.py     PAGES (required), optional WORDS, STATUS, ALERTS, DEMO, PAGE_SECONDS
  sources/     extra source plugins (*.py), next to the bundled ./sources
  build/       build output (img.dat, slots.json, vocab.json, preview.png, glyphs)
If there is no pages.py there, the bundled example is used (`smartscreen-init` copies it).
"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.expanduser(os.environ.get("SMARTSCREEN_CONFIG", "~/.config/smartscreen"))
EXAMPLE_DIR = os.path.join(HERE, "config_example")

# layout: fixed by the theme builder, the same on every page
ROWS = 7
WORD_ROW = 4  # value is a word (index into WORDS)
DEC_ROW = 6   # value shown with one decimal, max 31.9 (firmware fixed-point mode)


def config_dir():
    return CONFIG_DIR if os.path.exists(os.path.join(CONFIG_DIR, "pages.py")) else EXAMPLE_DIR


def build_dir():
    d = os.path.join(CONFIG_DIR, "build")
    os.makedirs(d, exist_ok=True)
    return d


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_pages():
    """The user's pages.py with defaults filled in."""
    m = load_module(os.path.join(config_dir(), "pages.py"), "smartscreen_pages")
    m.WORDS = getattr(m, "WORDS", [])
    m.STATUS = getattr(m, "STATUS", ["", "OFFLINE", "STALE", "HOT", "BUSY"])
    m.ALERTS = getattr(m, "ALERTS", {})
    m.DEMO = getattr(m, "DEMO", {})
    m.PAGE_SECONDS = getattr(m, "PAGE_SECONDS", 8)
    assert len(m.PAGES) <= 10, "max 10 pages"
    for p in m.PAGES:
        assert len(p["rows"]) == ROWS, f"{p['title']}: need exactly {ROWS} rows (use None for empty)"
    assert len(m.WORDS) <= 10, "max 10 WORDS"
    assert m.STATUS and m.STATUS[0] == "" and "OFFLINE" in m.STATUS, 'STATUS must start with "" and contain OFFLINE'
    return m


def load_sources():
    """{name: poll()} from ./sources and <config>/sources. A plugin module defines
    NAME and make() -> poll, where poll() returns (online: bool, {key: value or None})."""
    found = {}
    for d in (os.path.join(HERE, "sources"), os.path.join(config_dir(), "sources")):
        if not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith(".py") and not f.startswith("_"):
                m = load_module(os.path.join(d, f), "smartscreen_src_" + f[:-3])
                found[m.NAME] = m.make  # config dir wins on name clashes
    return {name: make() for name, make in found.items()}


def alts(x):
    return list(x) if isinstance(x, (list, tuple)) else [x]


def ram_total_gib():
    try:
        return round(int(open("/proc/meminfo").read().split()[1]) / 2**20)
    except OSError:  # not Linux
        try:
            import psutil
            return round(psutil.virtual_memory().total / 2**30)
        except ImportError:
            return 0


def fmt(s):
    """Placeholders usable in labels/units."""
    return s.format(RAM_TOTAL=ram_total_gib())


def vocab(P):
    """Per-widget word lists (index = glyph digit). Max 10 per widget."""
    v = {"title": [p["title"] for p in P.PAGES], "status": list(P.STATUS)}
    n = len(P.PAGES)
    v["page"] = [f"{i}/{j}" for j in range(1, n + 1) for i in range(1, j + 1)] if n <= 4 else \
        [f"{i}/{n}" for i in range(1, n + 1)]
    for r in range(ROWS):
        for part, idx in (("label", 0), ("unit", 2)):
            words = []
            for p in P.PAGES:
                row = p["rows"][r]
                if row:
                    for w in alts(row[idx]):
                        w = fmt(w)
                        if w not in words:
                            words.append(w)
            v[f"r{r}_{part}"] = words
    for k, words in v.items():
        assert len(words) <= 10, f"{k}: {len(words)} distinct words > 10: {words}"
    return v
