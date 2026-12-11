"""Bygger RSS 2.0-flodena for artikelytan: insikter.xml (SV) och insights.xml (EN).

Bestallning: Consulting (Konrad) 2026-12-07, Fredriks beslut "4 bada" - LinkedIn-flodets
steg 6 laser feeden och har listningssidan som reserv.

KALLAN ar listningssidan, inte en egen lista. Ordning och datum tas ur
<h3><a href="/..."> och <time datetime> pa insikter.html / insights.html; titel och
beskrivning ur artikelns egen <meta property="og:title"> och ingressen <p class="lead">
(meta description om ingress saknas).
Ingen andra lista att halla i synk - en artikel som syns pa listningssidan kommer med
i feeden, och en artikel som tas bort dar forsvinner ur feeden.

Utdata ar deterministisk (ingen lastBuildDate, fast klockslag i pubDate) sa att CI kan
bygga om i minnet och jamfora byte for byte med filen pa disk.

  python3 prov/bygg-rss.py            skriv om bada feedfilerna
  python3 prov/bygg-rss.py --kontroll fall om filerna pa disk inte ar aktuella (CI)

Kors fran reporoten.
"""
import email.utils
import glob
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
        "prefix": "insikter-",
        "fil": "insikter.xml",
        "titel": "OakStride · Insikter",
        "lank": BAS + "/insikter",
        "beskrivning": "Korta texter om AI, agenter och IT-styrning för ledningsgrupper.",
        "sprak": "sv-SE",
    },
    {
        "lista": "insights.html",
        "prefix": "insights-",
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


class Fel(Exception):
    """Ett fel i ett flode. Fangas per flode i main() sa att ovriga floden anda provas."""


class _Upptack(HTMLParser):
    """Hittar <link rel="alternate" type="application/rss+xml" href> i <head> - inte i
    kommentarer eller brodtext (granskningsfynd 5: tva losa delstrangar racker inte)."""

    def __init__(self):
        super().__init__()
        self.i_head = False
        self.hrefs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "head":
            self.i_head = True
        elif tag == "link" and self.i_head and "alternate" in (a.get("rel") or "").split() \
                and a.get("type") == "application/rss+xml":
            self.hrefs.append(a.get("href"))

    def handle_endtag(self, tag):
        if tag == "head":
            self.i_head = False


class _Meta(HTMLParser):
    """meta-taggar + texten i forsta <p class="lead"> (ingressen, inre taggar strippade)."""

    def __init__(self):
        super().__init__()
        self.meta = {}
        self.lead = None
        self._i_lead = False
        self._lead = []

    def handle_endtag(self, tag):
        if tag == "p" and self._i_lead:
            self._i_lead = False
            self.lead = " ".join("".join(self._lead).split())

    def handle_data(self, data):
        if self._i_lead:
            self._lead.append(data)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "p" and self.lead is None and "lead" in (a.get("class") or "").split():
            self._i_lead = True
            return
        if tag != "meta":
            return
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
        raise Fel(f"{flode['lista']}: inga artikelkort hittades - feeden vore tom.")
    # Tystnadsgranskningens fynd 1+2: ett kort som parsern hoppar over (avvikande markup)
    # eller en artikelfil som aldrig fatt ett kort skulle annars ge en kortare feed och
    # gront CI. Korten maste tacka EXAKT de artikelfiler som finns pa disk.
    filer = sorted(glob.glob(flode["prefix"] + "*.html"))
    kortfiler = [h.lstrip("/") + ".html" for h, _ in p.kort]
    if len(set(kortfiler)) != len(kortfiler):
        raise Fel(f"{flode['lista']}: samma artikel har flera kort.")
    if sorted(kortfiler) != filer:
        saknas = sorted(set(filer) - set(kortfiler))
        okanda = sorted(set(kortfiler) - set(filer))
        raise Fel(f"{flode['lista']}: korten matchar inte artikelfilerna. "
                  f"Artikelfil utan last kort: {saknas or '-'}. Kort utan artikelfil: {okanda or '-'}.")
    ut = []
    for href, datum in p.kort:
        fil = href.lstrip("/") + ".html"
        if not os.path.isfile(fil):
            raise Fel(f"{flode['lista']}: kortet pekar pa {href} men {fil} finns inte.")
        if not datum:
            raise Fel(f"{flode['lista']}: kortet {href} saknar <time datetime>.")
        m = _Meta()
        m.feed(_las(fil))
        titel = m.meta.get("og:title")
        # Bestallningen: description = INGRESSEN. Granskningsfynd PR #53: meta description
        # ar en annan text (och bar ibland en byline). Ingressen anvands nar artikeln har
        # en <p class="lead">; annars meta description, som ar artikelns egen sammanfattning.
        beskr = m.lead or m.meta.get("description")
        if not titel or not beskr:
            raise Fel(f"{fil}: saknar og:title eller meta description.")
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
    antal = {}
    for flode in FLODEN:
        try:
            ny = bygg(flode)
        except Fel as e:
            print(f"::error file={flode['lista']}::{e}")
            fel = 1
            continue
        n = ny.count("<item>")
        antal[flode["fil"]] = n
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
            u = _Upptack()
            u.feed(_las(flode["lista"]))
            if u.hrefs != ["/" + flode["fil"]]:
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
    # Paritet SV/EN (regel 2): en artikel som bara lagts in pa ena spraket.
    if len(antal) == len(FLODEN) and len(set(antal.values())) != 1:
        print(f"::error::Floden har olika antal artiklar: {antal} - SV/EN-speglingen har glidit isar.")
        fel = 1
    sys.exit(fel)


if __name__ == "__main__":
    main()
