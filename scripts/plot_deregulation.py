#!/usr/bin/env python3
"""Plot how fuel prices move apart after a deregulation, as a static SVG.

Reads the daily prices in ``history/daily/`` and draws, for regular petrol and
diesel, the median price of every larger retailer at stations off motorways,
the median at motorway stations for comparison, and the share of stations that
charge the most common price. While prices are regulated nearly all stations
share one price, so the lines lie on top of each other; afterwards they split.

  plot_deregulation.py                      history/deregulation.svg (16 December 2026)
  plot_deregulation.py --lang sl            history/deregulation-sl.svg, the same in Slovenian
  plot_deregulation.py --event 2020-10-01 --to 2020-11-16 --out test.svg
                                            the same chart for an earlier event

Only the Python standard library is used. The output depends on the data alone
(no creation time), so an unchanged history gives an unchanged file.
"""

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from xml.sax.saxutils import escape

from build_history import HISTORY, local_date

EVENT = date(2026, 12, 16)  # first day without regulated prices
WINDOW = timedelta(days=28)  # shown before the event, and at least this much after it

FUELS = ["95", "dizel"]
# Last regulated prices, set on 2026-12-15. The first scrape of that day came after the 03:00
# cutoff of the daily table, so they show up there on the 16th, the day of the event. Only a
# retailer that raised its prices again before 03:00 on the 16th (Shell) shows its own price then.
LAST_REGULATED = {"95": 1.523, "dizel": 1.669}

# The source has placeholders such as 0.001 and typos such as 1020.000.
MIN_PRICE, MAX_PRICE = 0.5, 3.5

# Motorway stations are not marked in the source, but their prices give them away: from April 2026
# only they were free to exceed the regulated price. A station counts as one if it was more than
# MOTORWAY_MARKUP above the most common price on more than half of the days in this period.
MOTORWAY_FROM, MOTORWAY_TO = date(2026, 4, 1), date(2026, 12, 14)
MOTORWAY_MARKUP = 0.03

MIN_STATIONS = 20  # retailers with fewer stations off motorways get no line of their own
# franchise pk -> (label, colour). A retailer keeps its colour in every chart.
RETAILERS = {
    "1": ("Petrol", "#257de0"),
    "2": ("MOL & INA", "#f47230"),
    "5": ("Shell", "#00b894"),
    "4": ("MOL Slovenija", "#6a4ce2"),
    "3": ("M-Energija", "#f2a600"),
}

SURFACE, INK, MUTED, GRID = "#ffffff", "#191919", "#666666", "#e4e4e4"
WIDTH = 960
LEFT, RIGHT = 60, 172  # margins; the right one holds the labels at the line ends
PRICE_HEIGHT, SHARE_HEIGHT = 310, 56
LABEL_STEP = 15  # vertical distance between labels at the line ends


class English:
    out = HISTORY / "deregulation.svg"
    fuels = {"95": "Unleaded 95", "dizel": "Diesel"}  # not "petrol": that is also a retailer
    title = "Fuel prices by retailer before and after {}"
    subtitle = (
        "Daily median price in EUR per litre at stations off motorways. Shaded band: 10th to 90th percentile."
        " Data until {}."
    )
    motorway_legend = "Motorway stations, all retailers"
    motorway = "Motorways"
    all_retailers = "All {} retailers"
    event = "{}: prices deregulated"
    regulated_note = "The step on this day is the last regulated price, set on 15 Dec."
    exception_note = "Exception: {}, already at its own new price."
    share = "Share of stations off motorways that charge the most common price"
    source = "Source: goriva.si, history/daily in github.com/stefanb/goriva-data"

    @staticmethod
    def date(day):
        return f"{day.day} {day:%b}"

    @staticmethod
    def long_date(day):
        return f"{day.day} {day:%B %Y}"

    @staticmethod
    def number(value, decimals):
        return f"{value:.{decimals}f}"

    @staticmethod
    def percent(share):
        return f"{share:.0%}"


class Slovenian:
    out = HISTORY / "deregulation-sl.svg"
    fuels = {"95": "Bencin 95", "dizel": "Dizel"}
    title = "Cene goriv po trgovcih ob deregulaciji {}"
    subtitle = (
        "Dnevna mediana cen v evrih na liter na postajah zunaj avtocest. Osenčeni pas: od 10. do 90. percentila."
        " Podatki do {}."
    )
    motorway_legend = "Avtocestne postaje, vsi trgovci"
    motorway = "Avtoceste"
    all_retailers = "Vsi trgovci ({})"
    event = "{}: sprostitev cen"
    regulated_note = "Sprememba na ta dan je zadnja regulirana cena s 15. dec."
    exception_note = "Izjema: {} (že nova cena)."
    share = "Delež postaj zunaj avtocest z najpogostejšo ceno"
    source = "Vir: goriva.si, history/daily v github.com/stefanb/goriva-data"
    months = [
        "januarja", "februarja", "marca", "aprila", "maja", "junija",
        "julija", "avgusta", "septembra", "oktobra", "novembra", "decembra",
    ]

    @classmethod
    def date(cls, day):
        month = cls.months[day.month - 1]
        return f"{day.day}. " + ("maj" if day.month == 5 else f"{month[:3]}.")

    @classmethod
    def long_date(cls, day):
        return f"{day.day}. {cls.months[day.month - 1]} {day.year}"

    @staticmethod
    def number(value, decimals):
        return f"{value:.{decimals}f}".replace(".", ",")

    @staticmethod
    def percent(share):
        return f"{100 * share:.0f}\u00a0%"


LANGUAGES = {"en": English, "sl": Slovenian}


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        yield from csv.DictReader(f)


def days(first, last):
    while first <= last:
        yield first
        first += timedelta(days=1)


def percentile(ordered, share):
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def most_common(prices):
    return Counter(prices).most_common(1)[0]


class Data:
    """Daily prices of both fuels, filled forward, with the retailer of every station."""

    def __init__(self):
        self.through = date.fromisoformat(json.loads((HISTORY / "state.json").read_text())["daily_through"])
        self.gone = {
            row["pk"]: local_date(row["last_seen"])
            for row in read_csv(HISTORY / "stations.csv")
            if row["last_seen"]
        }
        self.franchises = defaultdict(list)
        for row in read_csv(HISTORY / "station_franchise.csv"):
            self.franchises[row["station_pk"]].append((local_date(row["ts"]), row["franchise_pk"]))
        self.names = {row["pk"]: row["name"] for row in read_csv(HISTORY / "franchises.csv")}

        self.events = {fuel: defaultdict(list) for fuel in FUELS}
        for path in sorted((HISTORY / "daily").glob("*.csv")):
            for row in read_csv(path):
                if row["fuel"] in self.events:
                    self.events[row["fuel"]][row["date"]].append((row["station_pk"], row["price"]))
        self.first = date.fromisoformat(min(min(events) for events in self.events.values()))

    def prices(self, fuel, first, last):
        """Yield (day, {station_pk: price}) for every day from ``first`` to ``last``."""
        current = {}
        for day in days(self.first, min(last, self.through)):
            for station, price in self.events[fuel].get(day.isoformat(), ()):
                if price and MIN_PRICE < float(price) < MAX_PRICE:
                    current[station] = float(price)
                else:
                    current.pop(station, None)
            if day >= first:
                yield day, {s: p for s, p in current.items() if day <= self.gone.get(s, day)}

    def motorway_stations(self, fuel):
        above, seen = Counter(), Counter()
        for _, prices in self.prices(fuel, MOTORWAY_FROM, MOTORWAY_TO):
            limit = most_common(prices.values())[0] + MOTORWAY_MARKUP
            seen.update(prices.keys())
            above.update(s for s, p in prices.items() if p > limit)
        return {s for s in seen if above[s] > seen[s] / 2}

    def retailer(self, station, day):
        current = None
        for since, franchise in self.franchises[station]:
            if since <= day:
                current = franchise
        return current


def summarise(data, fuel, first, last):
    """Return ({retailer: {day: (p10, median, p90, stations)}}, {day: median}, {day: (share, price)})."""
    motorway = data.motorway_stations(fuel)
    retailers, on_motorway, common = defaultdict(dict), {}, {}
    for day, prices in data.prices(fuel, first, last):
        groups = defaultdict(list)
        for station, price in prices.items():
            groups["motorway" if station in motorway else data.retailer(station, day)].append(price)
        free = groups.pop("motorway", [])
        if free:
            on_motorway[day] = median(free)
        for retailer, values in groups.items():
            values.sort()
            retailers[retailer][day] = (percentile(values, 0.1), median(values), percentile(values, 0.9), len(values))
        everyone = [price for values in groups.values() for price in values]
        price, stations = most_common(everyone)
        common[day] = (stations / len(everyone), price)
    large = {r: v for r, v in retailers.items() if max(row[3] for row in v.values()) >= MIN_STATIONS}
    order = sorted(large, key=lambda r: -max(row[3] for row in large[r].values()))
    return {r: large[r] for r in order}, on_motorway, common


def style(data, retailer):
    return RETAILERS.get(retailer) or (data.names.get(retailer, f"franchise {retailer}"), "#008a17")


def print_table(data, fuel, retailers, motorway, common):
    print(",".join(["date", "fuel", *(style(data, r)[0] for r in retailers), "motorway", "most common", "share"]))
    for day, (share, price) in common.items():
        medians = [f"{v[day][1]:.3f}" if day in v else "" for v in retailers.values()]
        free = f"{motorway[day]:.3f}" if day in motorway else ""
        print(",".join([day.isoformat(), fuel, *medians, free, f"{price:.3f}", f"{100 * share:.1f}%"]))


class Canvas:
    def __init__(self, first, last, lang):
        self.parts = []
        self.lang = lang
        self.first, self.span = first, (last - first).days

    def x(self, day):
        return LEFT + (WIDTH - LEFT - RIGHT) * (day - self.first).days / self.span

    def add(self, markup):
        self.parts.append(markup)

    def text(self, x, y, text, size=12, fill=MUTED, anchor="start", weight=400):
        self.add(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}"'
            f' font-weight="{weight}">{escape(text)}</text>'
        )

    def line(self, x1, y1, x2, y2, stroke=GRID, width=1.0, extra=""):
        self.add(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}"'
            f' stroke-width="{width}"{extra}/>'
        )

    def steps(self, values, y):
        """Path data of a step line: the price of a day holds until the next day."""
        path, previous, last = [], None, None
        for day, value in values.items():
            if previous is None or day - last > timedelta(days=1):
                path.append(f"M{self.x(day):.1f} {y(value):.1f}")
            elif value != previous:
                path.append(f"H{self.x(day):.1f}V{y(value):.1f}")
            previous, last = value, day
            if day + timedelta(days=1) not in values:
                path.append(f"H{self.x(day + timedelta(days=1)):.1f}")
        return "".join(path)


def label_positions(wanted, top, bottom):
    """Spread label positions so that they stay LABEL_STEP apart, in the same order."""
    order = sorted(range(len(wanted)), key=lambda i: wanted[i])
    placed = []
    for i in order:
        placed.append(max(wanted[i], placed[-1] + LABEL_STEP if placed else top))
    shift = sum(p - wanted[i] for p, i in zip(placed, order)) / len(placed)
    shift = min(max(shift, placed[-1] - bottom), placed[0] - top)
    result = [0.0] * len(wanted)
    for p, i in zip(placed, order):
        result[i] = p - shift
    return result


def draw_dates(canvas, y, first, last):
    """Label Tuesdays, the day of the regulated price changes, or months on a long axis."""
    long = (last - first).days > 120
    for day in days(first, last):
        if day.day == 1 if long else day.weekday() == 1:
            canvas.line(canvas.x(day), y, canvas.x(day), y + 4, stroke=MUTED)
            canvas.text(canvas.x(day), y + 17, canvas.lang.date(day), size=11, anchor="middle")


def event_notes(data, lang, fuel, retailers, common, event):
    """Explain the step on the day of EVENT, when the last regulated price reaches the daily table."""
    regulated = LAST_REGULATED[fuel]
    if event != EVENT or event not in common or common[event][1] != regulated:
        return []
    notes = [lang.regulated_note]
    ahead = [style(data, r)[0] for r, rows in retailers.items() if event in rows and rows[event][1] != regulated]
    if ahead:
        notes.append(lang.exception_note.format(", ".join(ahead)))
    return notes


def draw_prices(canvas, data, top, retailers, motorway, event, notes):
    values = [v for rows in retailers.values() for row in rows.values() for v in row[:3]] + list(motorway.values())
    low, high = min(values), max(values)
    if low == high:  # a short period with a single price everywhere
        low, high = low - 0.01, high + 0.01
    step = next(s for s in (0.01, 0.02, 0.05, 0.1, 0.2, 0.5) if (high - low) / s <= 7)
    bottom, headroom = top + PRICE_HEIGHT, 24 + 14 * len(notes)  # headroom holds the label of the event

    def y(value):
        return bottom - 10 - (PRICE_HEIGHT - headroom - 10) * (value - low) / (high - low)

    for i in range(math.ceil(low / step - 1e-6), math.floor(high / step + 1e-6) + 1):
        canvas.line(LEFT, y(i * step), WIDTH - RIGHT, y(i * step))
        canvas.text(LEFT - 8, y(i * step) + 4, canvas.lang.number(i * step, 2), size=11, anchor="end")

    canvas.line(canvas.x(event), top, canvas.x(event), bottom, stroke=INK)
    canvas.text(canvas.x(event) + 6, top + 11, canvas.lang.event.format(canvas.lang.date(event)), fill=INK, weight=600)
    for i, note in enumerate(notes):
        canvas.text(canvas.x(event) + 6, top + 25 + 14 * i, note, size=11)

    canvas.add(
        f'<path d="{canvas.steps(motorway, y)}" fill="none" stroke="{MUTED}" stroke-width="1.5" stroke-dasharray="6 4"/>'
    )
    for retailer, rows in retailers.items():
        if any(row[0] != row[2] for row in rows.values()):
            band = "".join(
                f"M{canvas.x(day):.1f} {y(p90):.1f}H{canvas.x(day + timedelta(days=1)):.1f}V{y(p10):.1f}H{canvas.x(day):.1f}Z"
                for day, (p10, _, p90, _) in rows.items()
                if p10 != p90
            )
            canvas.add(f'<path d="{band}" fill="{style(data, retailer)[1]}" fill-opacity="0.12"/>')
    # Widest line first: where retailers charge the same, every line stays visible.
    for i, (retailer, rows) in enumerate(retailers.items()):
        medians = {day: row[1] for day, row in rows.items()}
        canvas.add(
            f'<path d="{canvas.steps(medians, y)}" fill="none" stroke="{style(data, retailer)[1]}"'
            f' stroke-width="{line_width(i)}" stroke-linejoin="round"/>'
        )

    ends = [(style(data, r)[0], style(data, r)[1], max(rows), rows[max(rows)][1]) for r, rows in retailers.items()]
    if len(ends) > 1 and len({(day, value) for _, _, day, value in ends}) == 1:
        ends = [(canvas.lang.all_retailers.format(len(ends)), INK, *ends[0][2:])]
    if motorway:
        ends.append((canvas.lang.motorway, MUTED, max(motorway), motorway[max(motorway)]))
    for (name, colour, day, value), label_y in zip(
        ends, label_positions([y(value) for *_, value in ends], top + headroom + 12, bottom - 4)
    ):
        x = canvas.x(day + timedelta(days=1))
        canvas.add(
            f'<path d="M{x + 2:.1f} {y(value):.1f}L{x + 14:.1f} {label_y:.1f}" fill="none" stroke="{colour}"/>'
        )
        canvas.text(x + 18, label_y + 4, f"{name} {canvas.lang.number(value, 3)}", fill=INK)


def line_width(index):
    return max(1.75, 4.75 - index)


def draw_share(canvas, top, common, event):
    bottom = top + SHARE_HEIGHT

    def y(share):
        return bottom - SHARE_HEIGHT * share

    for share in (0, 0.5, 1):
        canvas.line(LEFT, y(share), WIDTH - RIGHT, y(share))
        canvas.text(LEFT - 8, y(share) + 4, canvas.lang.percent(share), size=11, anchor="end")
    canvas.line(canvas.x(event), top, canvas.x(event), bottom, stroke=INK)
    shares = {day: share for day, (share, _) in common.items()}
    canvas.add(f'<path d="{canvas.steps(shares, y)}" fill="none" stroke="{INK}" stroke-width="2"/>')
    last = max(shares)
    canvas.text(canvas.x(last + timedelta(days=1)) + 6, y(shares[last]) + 4, canvas.lang.percent(shares[last]), fill=INK)


def draw(data, lang, summaries, event, first, last, through):
    canvas = Canvas(first, last, lang)
    title = lang.title.format(lang.long_date(event))
    canvas.text(LEFT, 32, title, size=19, fill=INK, weight=600)
    canvas.text(LEFT, 53, lang.subtitle.format(f"{lang.date(through)} {through.year}"))

    shown = {}
    for retailers, _, _ in summaries.values():
        for i, retailer in enumerate(retailers):
            shown.setdefault(retailer, line_width(i))
    x = LEFT
    for retailer, width in shown.items():
        name, colour = style(data, retailer)
        canvas.line(x, 76, x + 22, 76, stroke=colour, width=width)
        canvas.text(x + 28, 80, name, fill=INK)
        x += 28 + 7 * len(name) + 22
    canvas.line(x, 76, x + 22, 76, stroke=MUTED, width=1.5, extra=' stroke-dasharray="6 4"')
    canvas.text(x + 28, 80, lang.motorway_legend, fill=INK)

    y = 118
    for fuel in FUELS:
        retailers, motorway, common = summaries[fuel]
        canvas.text(LEFT, y, lang.fuels[fuel], size=15, fill=INK, weight=600)
        notes = event_notes(data, lang, fuel, retailers, common, event)
        draw_prices(canvas, data, y + 10, retailers, motorway, event, notes)
        y += 10 + PRICE_HEIGHT + 24
        canvas.text(LEFT, y, lang.share)
        draw_share(canvas, y + 12, common, event)
        y += 12 + SHARE_HEIGHT
        draw_dates(canvas, y, first, last)
        y += 52
    canvas.text(LEFT, y - 8, lang.source, size=11)

    height = y + 6
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}"'
        ' role="img" aria-labelledby="title" font-family="system-ui, -apple-system, \'Segoe UI\', Helvetica, Arial, sans-serif">',
        f'<title id="title">{escape(title)}</title>',
        # A halo keeps labels readable where they cross a line.
        f"<style>text{{paint-order:stroke;stroke:{SURFACE};stroke-width:3px;stroke-linejoin:round}}</style>",
        f'<rect width="{WIDTH}" height="{height}" fill="{SURFACE}"/>',
        *canvas.parts,
        "</svg>",
        "",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--event", type=date.fromisoformat, default=EVENT, help="first day without regulated prices")
    parser.add_argument("--from", dest="first", type=date.fromisoformat, help="first day shown")
    parser.add_argument("--to", dest="last", type=date.fromisoformat, help="last day shown")
    parser.add_argument("--lang", choices=LANGUAGES, default="en", help="language of the chart")
    parser.add_argument("--out", type=Path, help="SVG file to write")
    parser.add_argument("--table", action="store_true", help="also print the plotted values as CSV")
    args = parser.parse_args()

    lang = LANGUAGES[args.lang]
    out = args.out or lang.out
    data = Data()
    first = args.first or args.event - WINDOW
    if first < data.first:
        first = min(data.first, args.event) - timedelta(days=1)
    last = args.last or max(data.through, args.event + WINDOW)
    if not first <= args.event <= last or first > data.through or last < data.first:
        parser.error("the event must lie in the period shown, and the period must contain data")

    summaries = {fuel: summarise(data, fuel, first, last) for fuel in FUELS}
    if args.table:
        for fuel, summary in summaries.items():
            print_table(data, fuel, *summary)
    # One more day, because the price of the last day holds until the next.
    svg = draw(data, lang, summaries, args.event, first, last + timedelta(days=1), min(last, data.through))
    out.write_text(svg, encoding="utf-8")
    print(f"{out}: {len(svg) / 1024:.0f} KiB", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
