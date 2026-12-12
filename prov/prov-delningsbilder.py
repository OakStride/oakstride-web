"""Delningsbilder mot filer: varje og:image och twitter:image ska peka pa en fil som finns.

Lucka som stod oppen till 2026-12-12 (tystnadsgranskarens notering vid web#52):
CI kontrollerade inte att bilden i og:image fanns. En artikel vars delningsbild
glomts att committa - eller fatt fel filnamn - ser hel ut pa sajten. Felet syns
forst nar nagon delar lanken pa LinkedIn och forhandsvisningen saknar bild, och
inget i var egen kedja larmar om det.

Regler, for varje *.html i reporoten:
  1. Varje <meta property="og:image"> och <meta name="twitter:image"> ska ha ett
     content som ar en absolut https-URL pa oakstride.se.
  2. Sokvagen efter domanen ska vara en fil som finns i repot (GitHub Pages
     serverar repot som det ar, sa fil i repo = URL som svarar).
  3. Ett tomt content, eller en URL pa en annan doman, ar ett fel - inte en
     sida att hoppa over.
  4. Noll kontrollerade referenser ar ett fel, inte ett gront pass.

Sjalvtestet kors forst, varje gang: det bygger trasiga exempel i en tmp-katalog och
kraver att varje felkod faktiskt fangas. Faller sjalvtestet faller hela kontrollen.

Kors fran reporoten: python3 prov/prov-delningsbilder.py
"""
import glob
import os
import re
import sys
import tempfile
from urllib.parse import unquote, urlparse

DOMAN = "oakstride.se"
META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
NYCKEL = re.compile(r'(?:property|name)\s*=\s*"(og:image|twitter:image)"', re.IGNORECASE)
INNEHALL = re.compile(r'content\s*=\s*"([^"]*)"', re.IGNORECASE)


def granska(rot):
    """Returnerar (antal_referenser, lista med (fil, felkod, detalj))."""
    # abspath: med rot="." blev normpath-jamforelsen nedan falsk for VARJE fil
    # (forsta korningen 2026-12-12 gav 32 av 32 fel). Sjalvtestet kor darfor
    # ocksa med en relativ rot.
    rot = os.path.abspath(rot)
    fel = []
    n = 0
    for sokvag in sorted(glob.glob(os.path.join(rot, "*.html"))):
        fil = os.path.basename(sokvag)
        with open(sokvag, encoding="utf-8") as f:
            text = f.read()
        for tagg in META.findall(text):
            m = NYCKEL.search(tagg)
            if not m:
                continue
            n += 1
            namn = m.group(1).lower()
            c = INNEHALL.search(tagg)
            url = c.group(1).strip() if c else ""
            if not url:
                fel.append((fil, "tom", f"{namn} saknar content"))
                continue
            u = urlparse(url)
            if u.scheme != "https" or u.netloc != DOMAN:
                fel.append((fil, "fel-doman", f"{namn} = {url} (ska vara https://{DOMAN}/...)"))
                continue
            rel = unquote(u.path).lstrip("/")
            mal = os.path.normpath(os.path.join(rot, rel))
            if not rel or not mal.startswith(os.path.normpath(rot) + os.sep) or not os.path.isfile(mal):
                fel.append((fil, "saknas", f"{namn} = {url} - filen {rel or '(tom sokvag)'} finns inte i repot"))
    return n, fel


def sjalvtest():
    fall = {
        "saknas": '<meta property="og:image" content="https://oakstride.se/images/finns-inte.png">',
        "fel-doman": '<meta name="twitter:image" content="https://example.com/images/a.png">',
        "tom": '<meta property="og:image" content="">',
    }
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "images"))
        open(os.path.join(tmp, "images", "a.png"), "wb").close()
        with open(os.path.join(tmp, "ok.html"), "w", encoding="utf-8") as f:
            f.write('<meta property="og:image" content="https://oakstride.se/images/a.png">\n'
                    '<meta name="twitter:image" content="https://oakstride.se/images/a.png">\n')
        n, fel = granska(tmp)
        if n != 2 or fel:
            return [f"sjalvtest: giltig sida gav n={n}, fel={fel}"]
        forra = os.getcwd()
        try:
            os.chdir(tmp)
            n, fel = granska(".")
        finally:
            os.chdir(forra)
        if n != 2 or fel:
            return [f"sjalvtest: giltig sida med relativ rot gav n={n}, fel={fel}"]
        problem = []
        for kod, rad in fall.items():
            with open(os.path.join(tmp, f"trasig-{kod}.html"), "w", encoding="utf-8") as f:
                f.write(rad + "\n")
            _, fel = granska(tmp)
            if not any(k == kod and fil == f"trasig-{kod}.html" for fil, k, _ in fel):
                problem.append(f"sjalvtest: felkoden {kod} fangades inte")
            os.remove(os.path.join(tmp, f"trasig-{kod}.html"))
        with tempfile.TemporaryDirectory() as tom:
            n, _ = granska(tom)
            if n != 0:
                problem.append("sjalvtest: tom katalog gav referenser")
    return problem


def main():
    problem = sjalvtest()
    if problem:
        for p in problem:
            print(f"::error::{p}")
        return 1
    print("sjalvtest ok (saknas, fel-doman, tom fangas)")

    n, fel = granska(".")
    for fil, kod, detalj in fel:
        print(f"::error file={fil}::{kod}: {detalj}")
    if n == 0:
        print("::error::Inga og:image/twitter:image hittades - kontrollen provade ingenting.")
        return 1
    print(f"kontrollerade {n} delningsbilder, {len(fel)} fel")
    return 1 if fel else 0


if __name__ == "__main__":
    sys.exit(main())
