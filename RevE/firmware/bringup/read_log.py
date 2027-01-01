"""
Turns the logs of the bench tests into graphs. Runs on the PC, with nothing but Python itself:

    python read_log.py long_1.csv                 one log, or several: python read_log.py *.csv

First copy the logs from the board to the PC (Thonny: View > Files, right-click the file, Download).
It prints a short table and writes one web page next to the log, for example long_1.html, and opens it.
"""
import csv
import glob
import html
import math
import os
import sys
import webbrowser

W, H = 900, 190


def number(s):
    try:
        return float(s)
    except ValueError:
        return None


def nice(v):
    return "" if v is None else "%.0f" % v if abs(v) >= 1000 else "%.4g" % v


def ticks(lo, hi, n=5):
    rough = (hi - lo) / n
    p = 10 ** math.floor(math.log10(rough))
    step = next(k * p for k in (1, 2, 5, 10) if k * p >= rough * .999)
    first = math.ceil(lo / step - 1e-9)
    return [k * step for k in range(first, first + 2 * n) if k * step <= hi + 1e-9]


def graph(name, t, mean, low, high, unit):
    ok = [(a, m, l, h) for a, m, l, h in zip(t, mean, low, high) if m is not None]
    if not ok:
        return "<h3>%s</h3><p>no readings</p>" % html.escape(name)
    lo, hi = min(q[2] for q in ok), max(q[3] for q in ok)
    pad = (hi - lo) * .08 or max(abs(hi) * .01, .5)
    lo, hi, a, z = lo - pad, hi + pad, t[0], t[-1] if t[-1] > t[0] else t[0] + 1
    x, y = lambda v: 62 + (W - 72) * (v - a) / (z - a), lambda v: 8 + (H - 38) * (hi - v) / (hi - lo)
    if len(ok) > 1800:                          # more points than the picture has pixels: keep the highest and lowest of each stretch
        k = len(ok) // 900 + 1
        ok = [(g[0][0], g[len(g) // 2][1], min(q[2] for q in g), max(q[3] for q in g)) for g in (ok[i:i + k] for i in range(0, len(ok), k))]
    s = "".join('<path class="g" d="M62 %.1fH%d"/><text x="56" y="%.1f" text-anchor="end">%s</text>' % (y(v), W - 10, y(v) + 4, nice(v)) for v in ticks(lo, hi))
    s += "".join('<path class="g" d="M%.1f 8V%d"/><text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x(v), H - 30, x(v), H - 14, nice(v)) for v in ticks(a, z, 8))
    band = " ".join("%.1f,%.1f" % (x(q[0]), y(q[3])) for q in ok) + " " + " ".join("%.1f,%.1f" % (x(q[0]), y(q[2])) for q in reversed(ok))
    s += '<polygon points="%s"/><polyline points="%s"/>' % (band, " ".join("%.1f,%.1f" % (x(q[0]), y(q[1])) for q in ok))
    return '<h3>%s</h3><svg viewBox="0 0 %d %d">%s<text x="%d" y="%d" text-anchor="end">%s</text></svg>' % (html.escape(name), W, H, s, W - 10, H - 1, unit)


def read(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        rows = [r for r in csv.reader(f) if r]
    if not rows:
        return print(path, "is empty")
    head = rows[0]
    if head[0] not in ("s", "us") or "direction" in head:           # a list, not a curve
        print("\n" + path)
        for r in rows:
            print("   " + "  ".join(r))
        return None
    good = [r for r in rows[1:] if len(r) == len(head) and number(r[0]) is not None]
    fast, unit = head[0] == "us", "minutes"
    t = [number(r[0]) / (1e6 if fast else 60) for r in good]
    if fast:
        unit = "seconds"
    elif t and t[-1] > 180:
        t, unit = [v / 60 for v in t], "hours"
    print("\n%s: %d lines, %s %s%s" % (path, len(good), nice(t[-1]) if t else 0, unit, ", %d damaged lines left out" % (len(rows) - 1 - len(good)) if len(rows) - 1 > len(good) else ""))
    print("   %-14s %10s %10s %10s %10s %9s" % ("", "first", "last", "lowest", "highest", "missing"))
    body = ""
    for name in head[1:]:
        if name == "note" or name.endswith(("_min", "_max", "_missing")):
            continue
        col = lambda n: [number(r[head.index(n)]) for r in good] if n in head else None
        mean = col(name)
        low, high, missing = col(name + "_min") or mean, col(name + "_max") or mean, sum(v or 0 for v in col(name + "_missing") or [0])
        have = [v for v in mean if v is not None]
        if have:
            print("   %-14s %10s %10s %10s %10s %9d" % (name, nice(have[0]), nice(have[-1]), nice(min(v for v in low if v is not None)), nice(max(v for v in high if v is not None)), missing))
        else:
            print("   %-14s no readings at all" % name)
        body += graph(name + (" (%d readings missing)" % missing if missing else ""), t, mean, low, high, unit)
    page = os.path.splitext(path)[0] + ".html"
    with open(page, "w", encoding="utf-8") as f:
        f.write('<!DOCTYPE html><meta charset="utf-8"><title>%s</title><style>body{font:16px/1.5 Barlow,Bahnschrift,Arial,sans-serif;max-width:940px;margin:24px auto;padding:0 16px;color:#16181b}h1{font-size:28px}h3{margin:22px 0 4px}'
                'svg{width:100%%}.g{stroke:#f2cdb0;fill:none}text{font-size:13px;fill:#54585e}polyline{fill:none;stroke:#16181b;stroke-width:1.6}polygon{fill:#1b4fc4;opacity:.22}</style><h1>%s</h1>'
                "<p>%s</p>%s" % (html.escape(os.path.basename(path)), html.escape(os.path.basename(path)),
                                 "Every reading." if fast else "Black is the average of each line. The blue band goes from the lowest to the highest reading in it.", body))
    print("   graphs:", page)
    return page


if __name__ == "__main__":
    files = [f for a in sys.argv[1:] if a != "--quiet" for f in sorted(glob.glob(a))]
    if not files:
        sys.exit(__doc__ if len(sys.argv) < 2 else "no such file: " + " ".join(sys.argv[1:]))
    pages = [p for p in map(read, files) if p]
    if pages and "--quiet" not in sys.argv:
        webbrowser.open("file:///" + os.path.abspath(pages[0]).replace("\\", "/"))
