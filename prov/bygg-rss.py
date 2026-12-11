"""Bygger RSS 2.0-flodena for artikelytan: insikter.xml (SV) och insights.xml (EN).

Bestallning: Consulting (Konrad) 2026-12-07, Fredriks beslut "4 bada" - LinkedIn-flodets
steg 6 laser feeden och har listningssidan som reserv.

KALLAN ar listningssidan, inte en egen lista. Ordning och datum tas ur
<h3><a href="/..."> och <time datetime> pa insikter.html / insights.html; titel och
beskrivning ur artikelns egen <meta property="og:title"> och <meta name="description">.
Ingen andra lista att halla i synk - en artikel som syns pa listningssidan kommer med
i feeden, och en artikel som tas bort dar forsvinner ur feeden.

Utdata ar deterministisk (ingen lastBuildDate, fast klockslag i pubDate) sa att CI kan
bygga om i minnet och jamfora byte for byte med filen pa disk.

  python3 prov/bygg-rss.py            skriv om bada feedfilerna
  python3 prov/bygg-rss.py --kontroll fall om filerna pa disk inte ar aktuella (CI)

Kors fran reporoten.
"""
import email.utils
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from xml.sax.saxutils import escape

BAS = "https://oakstride.se"

FLODEN = [
    {
        "lista": "insikter.html",
        "fil": "insikter.xml",
        "titel": "OakStride · Insikter",
        "lank": BAS + "/insikter",
        "beskrivning": "Korta texter om AI, agenter och IT-styrning för ledningsgrupper.",
        "sprak": "sv-SE",
    },
    {
        "lista": "insights.html",
        "fil": "insights.xml",
        "titel": "OakStride · Insights",
        "lank": BAS + "/insights",
        "beskrivning": "Short pieces on AI, agents and IT governance for leadership teams.",
        "sprak": "en",
    },
]


class _Lista(HTMLParser):
    """Plockar (href, datum) per artikelkort: <h3><a href> foljt av <time datetime>."""

    def __init__(self):
        super().__init__()
        self.i_h3 = False
        self.kort = []  # [href, datum|None]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h3":
            self.i_h3 = True
        elif tag == "a" and self.i_h3 and a.get("href", "").startswith("/"):
            self.kort.append([a["href"], None])
        elif tag == "time" and self.kort and self.kort[-1][1] is None:
            self.kort[-1][1] = a.get("datetime")

    def handle_endtag(self, tag):
        if tag == "h3":
            self.i_h3 = False


class _Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = dict(attrs)
        nyckel = a.get("property") or a.get("name")
        if nyckel and "content" in a and nyckel not in self.meta:
            self.meta[nyckel] = a["content"]


def _las(fil):
    with open(fil, encoding="utf-8") as f:
        return f.read()


def poster(flode):
    p = _Lista()
    p.feed(_las(flode["lista"]))
    if not p.kort:
        raise SystemExit(f"{flode['lista']}: inga artikelkort hittades - feeden vore tom.")
    ut = []
    for href, datum in p.kort:
        fil = href.lstrip("/") + ".html"
        if not os.path.isfile(fil):
            raise SystemExit(f"{flode['lista']}: kortet pekar pa {href} men {fil} finns inte.")
        if not datum:
            raise SystemExit(f"{flode['lista']}: kortet {href} saknar <time datetime>.")
        m = _Meta()
        m.feed(_las(fil))
        titel = m.meta.get("og:title")
        beskr = m.meta.get("description")
        if not titel or not beskr:
            raise SystemExit(f"{fil}: saknar og:title eller meta description.")
        # Klockan 12:00 UTC: samma kalenderdag i alla tidszoner fran -11 till +11.
        dt = datetime.strptime(datum, "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
        ut.append({"titel": titel, "lank": BAS + href, "datum": email.utils.format_datetime(dt),
                   "beskrivning": beskr})
    return ut


def bygg(flode):
    rader = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "<channel>",
        f"  <title>{escape(flode['titel'])}</title>",
        f"  <link>{flode['lank']}</link>",
        f"  <description>{escape(flode['beskrivning'])}</description>",
        f"  <language>{flode['sprak']}</language>",
        f'  <atom:link href="{BAS}/{flode["fil"]}" rel="self" type="application/rss+xml"/>',
    ]
    for p in poster(flode):
        rader += [
            "  <item>",
            f"    <title>{escape(p['titel'])}</title>",
            f"    <link>{p['lank']}</link>",
            f'    <guid isPermaLink="true">{p["lank"]}</guid>',
            f"    <pubDate>{p['datum']}</pubDate>",
            f"    <description>{escape(p['beskrivning'])}</description>",
            "  </item>",
        ]
    rader += ["</channel>", "</rss>", ""]
    return "\n".join(rader)


def main():
    kontroll = "--kontroll" in sys.argv
    fel = 0
    for flode in FLODEN:
        ny = bygg(flode)
        n = ny.count("<item>")
        if kontroll:
            if not os.path.isfile(flode["fil"]):
                print(f"::error file={flode['fil']}::{flode['fil']} saknas. Kor: python3 prov/bygg-rss.py")
                fel = 1
            elif _las(flode["fil"]) != ny:
                print(f"::error file={flode['fil']}::{flode['fil']} ar inte i fas med {flode['lista']}. "
                      "Kor: python3 prov/bygg-rss.py och committa resultatet.")
                fel = 1
            else:
                ET.fromstring(ny.encode("utf-8"))  # valformad XML, annars kraschar steget
                print(f"ok  {flode['fil']} ({n} artiklar) = {flode['lista']}")
            lista = _las(flode["lista"])
            if f'href="/{flode["fil"]}"' not in lista or "application/rss+xml" not in lista:
                print(f"::error file={flode['lista']}::{flode['lista']} saknar <link rel=\"alternate\" "
                      f"type=\"application/rss+xml\" href=\"/{flode['fil']}\"> - feeden gar inte att upptacka.")
                fel = 1
        else:
            # Skriv till .tmp och byt sist: en krasch mitt i lamnar originalet orort.
            fd, tmp = tempfile.mkstemp(dir=".", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(ny)
            os.replace(tmp, flode["fil"])
            print(f"skrev {flode['fil']} ({n} artiklar)")
    sys.exit(fel)


if __name__ == "__main__":
    main()
