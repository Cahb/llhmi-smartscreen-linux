#!/usr/bin/env python3
"""screenctl TUI: interactive control of the desk smartscreen (talks to smartscreend's HTTP API).

  up/down       move
  left/right    change (page, cycle speed, brightness preset, page auto-skip)
  - / + (=)     fine step on the focused row (brightness ±1, cycle ±1 s)
  enter         toggle (power, page enabled) / type exact brightness
  esc           cancel input       q  quit
Env SMARTSCREEN_URL (default http://localhost:9124).
"""
import json
import os
import urllib.error
import urllib.request

from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Input, Label, ListItem, ListView, Static

URL = os.environ.get("SMARTSCREEN_URL", "http://localhost:9124")
PRESETS = (10, 25, 50, 75, 100)
CYCLES = (3, 5, 8, 10, 15, 30, 60)
GREEN, DIM, RED = "#78ff8c", "#8ca58c", "#ff5046"


def api(path, body=None):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": json.load(e).get("error", str(e))}
    except OSError as e:
        return {"error": f"smartscreend not reachable at {URL} ({e})"}


class Row(ListItem):
    def __init__(self, key):
        self.lbl = Label("", markup=True)
        super().__init__(self.lbl)
        self.key = key

    def set(self, text):
        self.lbl.update(text)


class ScreenCtl(App):
    CSS = """
    Screen { background: #060906; }
    #menu { width: 46; border: round #3c553c; background: #060906; }
    #menu > ListItem { padding: 0 1; background: #060906; }
    #menu > ListItem.--highlight { background: #1e2e1e; }
    #mirror { width: 40; border: round #3c553c; padding: 0 1; }
    #msg { height: 1; padding: 0 1; color: #8ca58c; }
    #input { display: none; }
    """
    BINDINGS = [
        Binding("left", "change(-1)", "change", show=True),
        Binding("right", "change(1)", "change", show=False),
        Binding("minus", "fine(-1)", "-/+ fine step", show=True),
        Binding("plus", "fine(1)", "±1", show=False),
        Binding("equals_sign", "fine(1)", "±1", show=False),
        Binding("escape", "cancel", "back", show=True),
        Binding("q", "quit", "quit", show=True),
        Binding("ctrl+c", "quit", "quit", show=False, priority=True),
    ]

    def compose(self) -> ComposeResult:
        with Horizontal():
            with Vertical(id="left"):
                yield ListView(id="menu")
                yield Input(placeholder="brightness 1-100, enter to set, esc to cancel", id="input")
                yield Static("", id="msg")
            yield Static("", id="mirror")
        yield Footer()

    def on_mount(self):
        self.title = "smartscreen"
        self.ctl, self.status = {}, {}
        menu = self.query_one("#menu", ListView)
        for k in ("power", "page", "cycle", "brightness"):
            menu.append(Row(k))
        self.page_rows = False
        self.refresh_data()
        self.set_interval(1.0, self.refresh_data)
        menu.index = 0
        menu.focus()

    # ------------------------------------------------------------- data
    def refresh_data(self):
        c, s = api("/control"), api("/status")
        if "error" in c:
            self.msg(c["error"], RED)
            return
        self.ctl, self.status = c, s
        menu = self.query_one("#menu", ListView)
        if not self.page_rows:  # one row per page, added once
            for t in c["pages"]:
                menu.append(Row("pg:" + t))
            self.page_rows = True
        self.render_menu()
        self.render_mirror()

    def render_menu(self):
        c = self.ctl
        for row in self.query_one("#menu", ListView).children:
            k = row.key
            if k == "power":
                on = c["power"] == "on"
                row.set(f"Power        [{GREEN if on else RED}]{'● ON' if on else '○ OFF'}[/]   [dim](enter)[/]")
            elif k == "page":
                cur = c["page"] or "CYCLE"
                row.set(f"Page         ◂ [b]{cur}[/b] ▸")
            elif k == "cycle":
                row.set(f"Cycle        ◂ {c['cycle']:g} s ▸")
            elif k == "brightness":
                row.set(f"Brightness   ◂ {c['brightness']} ▸   [dim](enter: exact)[/]")
            elif k.startswith("pg:"):
                t = k[3:]
                o = c["pages"][t]
                src = self.page_online(t)
                dot = f"[{GREEN}]●[/]" if src else f"[{RED}]○[/]"
                en = f"[{GREEN}]✔[/]" if o["enabled"] else f"[{DIM}]✘[/]"
                auto = "auto-skip offline" if o["auto"] else "[dim]always show[/]"
                row.set(f"  {en} {dot} {t:<9} ◂ {auto} ▸")

    def page_online(self, title):
        src = self.ctl.get("sources", {}).get(title)
        return self.status.get("sources", {}).get(src, {}).get("online")

    def render_mirror(self):
        d = self.status.get("display")
        if not d:
            self.query_one("#mirror", Static).update("no data")
            return
        t = Text()
        t.append(f"{d['title']:<12}", style="bold #c8d7c8")
        t.append(f"{d['status']:>9} ", style=f"bold {RED}")
        t.append(f"{d['clock']:>6}\n", style=f"bold {GREEN}")
        t.append("─" * 34 + "\n", style="#3c553c")
        for lab, val, unit in d["rows"]:
            t.append(f"{lab:<7}", style=DIM)
            t.append(f"{val:<10}", style=f"bold {GREEN}")
            t.append(f"{unit}\n", style=DIM)
        t.append(f"{'':>28}{d['page']:>6}\n", style=DIM)
        dark = self.status.get("dark")
        t.append("\nscreen: ", style=DIM)
        t.append("connected" if self.status.get("screen") else "NOT CONNECTED",
                 style=GREEN if self.status.get("screen") else RED)
        if dark:
            t.append(f"\n        DARK: {dark}, nothing sent", style=f"bold {RED}")
        t.append(f"\ncycle:  {' → '.join(self.status.get('cycle', []))}", style=DIM)
        self.query_one("#mirror", Static).update(t)

    def msg(self, text, color=DIM):
        self.query_one("#msg", Static).update(Text(text, style=color))

    def set(self, body):
        r = api("/control", body)
        if "error" in r:
            self.msg(r["error"], RED)
        else:
            self.msg("ok")
            self.refresh_data()

    # ------------------------------------------------------------- actions
    def current(self):
        item = self.query_one("#menu", ListView).highlighted_child
        return item.key if item else None

    def action_change(self, d):
        k, c = self.current(), self.ctl
        if not c or self.query_one("#input").display:
            return
        if k == "page":
            opts = list(c["pages"]) + [None]
            i = opts.index(c["page"]) if c["page"] in opts else len(opts) - 1
            self.set({"page": opts[(i + d) % len(opts)]})
        elif k == "cycle":
            cur = c["cycle"]
            nxt = [x for x in CYCLES if x > cur] if d > 0 else [x for x in CYCLES if x < cur][::-1]
            if nxt:
                self.set({"cycle": nxt[0]})
        elif k == "brightness":
            cur = c["brightness"]
            nxt = [p for p in PRESETS if p > cur] if d > 0 else [p for p in PRESETS if p < cur][::-1]
            if nxt:
                self.set({"brightness": nxt[0]})
        elif k and k.startswith("pg:"):
            t = k[3:]
            self.set({"noauto" if c["pages"][t]["auto"] else "auto": t})

    def action_fine(self, d):
        """+/- on the focused row: fine step for numbers, otherwise same as left/right."""
        if not self.ctl or self.query_one("#input").display:
            return
        k = self.current()
        if k == "brightness":
            self.set({"brightness": max(1, min(100, self.ctl["brightness"] + d))})
        elif k == "cycle":
            self.set({"cycle": max(1, int(self.ctl["cycle"]) + d)})
        else:
            self.action_change(d)

    def on_list_view_selected(self, ev):
        k, c = ev.item.key, self.ctl
        if not c:
            return
        if k == "power":
            self.set({"power": "off" if c["power"] == "on" else "on"})
        elif k == "page":
            self.set({"page": None} if c["page"] else {"page": self.status.get("page")})
        elif k == "brightness":
            inp = self.query_one("#input", Input)
            inp.display = True
            inp.value = str(c["brightness"])
            inp.focus()
        elif k.startswith("pg:"):
            t = k[3:]
            self.set({"disable" if c["pages"][t]["enabled"] else "enable": t})

    def on_input_submitted(self, ev):
        try:
            self.set({"brightness": int(ev.value)})
        except ValueError:
            self.msg("brightness must be a number 1-100", RED)
        self.action_cancel()

    def action_cancel(self):
        inp = self.query_one("#input", Input)
        if inp.display:
            inp.display = False
            self.query_one("#menu").focus()


def main():
    ScreenCtl().run()


if __name__ == "__main__":
    main()
