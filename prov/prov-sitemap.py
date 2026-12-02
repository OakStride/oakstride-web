"""Sitemap mot filer: varje <loc> ska ha en fil, och varje indexerbar sida en <loc>.

Lucka som stod oppen till 2026-12-02: CI kontrollerade bara att sitemap.xml var
valformad XML. En sida som lades till utan sitemap-rad, eller en rad som pekade pa
en borttagen sida (insikts-sidorna togs bort 29/10 och kom tillbaka 1/12), syntes
inte forran Search Console klagade - om nagon tittade dar.

Regler:
  1. Varje <loc> ska peka pa en fil i reporoten (/ -> index.html, /x -> x.html).
  2. Varje *.html i reporoten ska ha en <loc> - UTOM sidor med noindex, som med
     flit ska hallas utanfor (tom hylla exponeras inte).
  3. En sida med noindex far INTE sta i sitemap - det ar att be Google indexera
     en sida som sager at Google att lata bli.
  4. Inga dubbletter.

Kors fran reporoten: python3 prov/prov-sitemap.py
"""
import glob
import os
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

BAS = "https://oakstride.se"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def fil_for(loc):
    if not loc.startswith(BAS + "/"):
        return None
    vag = loc[len(BAS) + 1:]
    if vag == "":
        return "index.html"
    if "/" in vag or vag.endswith(".html"):
        return None  # sajten anvander platta URL:er utan .html
    return vag + ".html"


class _Robots(HTMLParser):
    """Hittar noindex i <meta name="robots|googlebot" content="...">.

    En parser i stallet for regex (granskningsfynd web#46): regexen kravde att
    name stod fore content, och sag en tagg inuti en HTML-kommentar som giltig.
    """

    def __init__(self):
        super().__init__()
        self.noindex = False

    def handle_starttag(self, tag, attrs):
        if tag != "meta":
            return
        a = {k.lower(): (v or "") for k, v in attrs}
        if a.get("name", "").lower() in ("robots", "googlebot") and "noindex" in a.get("content", "").lower():
            self.noindex = True


def noindex_i(text):
    p = _Robots()
    p.feed(text)
    p.close()
    return p.noindex


def har_noindex(fil):
    with open(fil, encoding="utf-8") as f:
        return noindex_i(f.read())


# Sjalvtest: repot har i dag ingen noindex-sida, sa regel 2 och 3 provas annars
# aldrig skarpt. Ett fel har faller hela kontrollen.
SJALVTEST = [
    ('<meta name="robots" content="noindex">', True),
    ('<meta content="noindex, follow" name="robots">', True),
    ('<META NAME="Robots" CONTENT="NOINDEX">', True),
    ('<meta name="googlebot" content="noindex">', True),
    ('<!-- <meta name="robots" content="noindex"> -->', False),
    ('<meta name="robots" content="index, follow">', False),
    ('<meta name="description" content="noindex">', False),
]


def main():
    fel = []
    for text, vantat in SJALVTEST:
        if noindex_i(text) != vantat:
            fel.append(f"sjalvtest: {text!r} gav {not vantat}, vantat {vantat}.")
    locs = [e.text.strip() for e in ET.parse("sitemap.xml").getroot().findall("s:url/s:loc", NS)]
    if not locs:
        fel.append("sitemap.xml innehaller inga <loc> - kontrollen provade ingenting.")

    sedda = set()
    i_sitemap = set()
    for loc in locs:
        if loc in sedda:
            fel.append(f"{loc} star dubbelt i sitemap.xml.")
        sedda.add(loc)
        fil = fil_for(loc)
        if fil is None:
            fel.append(f"{loc} foljer inte URL-monstret ({BAS}/ eller {BAS}/<namn>).")
        elif not os.path.isfile(fil):
            fel.append(f"{loc} pekar pa {fil}, som inte finns.")
        else:
            i_sitemap.add(fil)

    sidor = sorted(glob.glob("*.html"))
    for fil in sidor:
        noindex = har_noindex(fil)
        if noindex and fil in i_sitemap:
            fel.append(f"{fil} har noindex men star i sitemap.xml.")
        elif not noindex and fil not in i_sitemap:
            fel.append(f"{fil} saknas i sitemap.xml (och har ingen noindex).")
        else:
            print(f"ok  {fil}" + ("  (noindex, utanfor sitemap)" if noindex else ""))

    print(f"kontrollerade {len(locs)} <loc> mot {len(sidor)} sidor")
    for f in fel:
        print(f"::error file=sitemap.xml::{f}")
    return 1 if fel else 0


if __name__ == "__main__":
    sys.exit(main())
