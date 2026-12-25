"""Delningsbilder mot filer: varje sida ska ha og:image och twitter:image, och de ska
peka pa en riktig bildfil i repot.

Lucka som stod oppen till 2026-12-12 (tystnadsgranskarens notering vid web#52):
CI kontrollerade inte att bilden i og:image fanns. En artikel vars delningsbild
glomts att committa - eller fatt fel filnamn - ser hel ut pa sajten. Felet syns
forst nar nagon delar lanken pa LinkedIn och forhandsvisningen saknar bild, och
inget i var egen kedja larmar om det.

Avgransning: bara *.html i REPOROTEN - samma mangd som ovriga prov. Exempelsajterna
under examples/ ar portfoljvisningar, inte OakStrides egna sidor, och har inga
delningstaggar.

Regler, for varje *.html i reporoten:
  1. Sidan ska ha EXAKT en og:image och EXAKT en twitter:image, utom sidorna i
     UNDANTAG nedan (med skal). En sida som saknar taggen helt ar samma fel som en
     tagg som pekar fel - forhandsvisningen blir tom i bada fallen.
  2. content ska vara en absolut https-URL pa oakstride.se.
  3. Sokvagen ska vara en fil i repot (GitHub Pages serverar repot som det ar),
     och filen ska vara en riktig bild: inte tom, och PNG-, JPEG- eller WebP-signatur.
  4. Tomt content, en URL pa annan doman eller ett omatt attribut (enkla
     citattecken, inga citattecken) ar fel, inte en tagg att hoppa over.
  5. Noll kontrollerade referenser ar ett fel, inte ett gront pass.

Kanda granser (inte kontrollerade): og:image:url, og:image:secure_url,
twitter:image:src och itemprop="image" - ingen sida anvander dem 2026-12-12.
Skiftlage: CI kor pa Linux och skiljer pa A.png/a.png; lokalt pa Windows gor det inte.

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
TAGGAR = ("og:image", "twitter:image")
# Sidor som medvetet saknar delningstaggar. Skalet star utskrivet sa att nasta
# person kan ifragasatta just det - en tyst undantagen sida ar ingen kontroll.
UNDANTAG = {
    "integritet.html": "integritetspolicy - har inga og-taggar alls och delas inte",
    "privacy.html": "privacy policy - har inga og-taggar alls och delas inte",
}
META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
# ["']? : enkla citattecken och citatlosa attribut ska RAKNAS, inte hoppas over
# (granskningsfynd web#54: property='og:image' gav n=0 och ett falskt gront pass).
# (?<![\w-]) : data-property= och data-name= ar INTE delningstaggar och ska
# inte raknas (uppfoljning web#54: de gav en falsk traff).
NYCKEL = re.compile(r"""(?<![\w-])(?:property|name)\s*=\s*["']?(og:image|twitter:image)(?=["'\s>/])""", re.IGNORECASE)
INNEHALL = re.compile(r"""content\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))""", re.IGNORECASE)
SIGNATURER = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def ar_bild(sokvag):
    with open(sokvag, "rb") as f:
        huvud = f.read(12)
    if huvud.startswith(SIGNATURER):
        return True
    return huvud[:4] == b"RIFF" and huvud[8:12] == b"WEBP"


def granska(rot, undantag=None):
    """Returnerar (antal_referenser, lista med (fil, felkod, detalj))."""
    # abspath: med rot="." blev jamforelsen nedan falsk for VARJE fil
    # (forsta korningen 2026-12-12 gav 32 av 32 fel). Sjalvtestet kor darfor
    # ocksa med en relativ rot.
    undantag = UNDANTAG if undantag is None else undantag
    rot = os.path.abspath(rot)
    fel = []
    # Ett undantag for en sida som inte langre finns ar en dod rad - larma, sa
    # att listan inte vaxer med undantag som ingen kan ifragasatta.
    # Jamfor mot de sidor som faktiskt skannas (samma glob som nedan), inte mot
    # disken: "sub/x.html" eller "Privacy.html" pa Windows finns pa disk men kan
    # aldrig matcha en skannad sida (granskningsfynd web#55).
    sidor = {os.path.basename(p) for p in glob.glob(os.path.join(rot, "*.html"))}
    for fil in sorted(undantag):
        if fil not in sidor:
            fel.append((fil, "undantag-sida-saknas", "sidan star i UNDANTAG men finns inte i repot - stryk den ur listan"))
    n = 0
    for sokvag in sorted(glob.glob(os.path.join(rot, "*.html"))):
        fil = os.path.basename(sokvag)
        with open(sokvag, encoding="utf-8") as f:
            text = f.read()
        antal = {t: 0 for t in TAGGAR}
        for tagg in META.findall(text):
            m = NYCKEL.search(tagg)
            if not m:
                continue
            n += 1
            namn = m.group(1).lower()
            antal[namn] += 1
            c = INNEHALL.search(tagg)
            url = next((g for g in c.groups() if g is not None), "").strip() if c else ""
            if not url:
                fel.append((fil, "tom", f"{namn} saknar content"))
                continue
            u = urlparse(url)
            if u.scheme != "https" or u.netloc != DOMAN:
                fel.append((fil, "fel-doman", f"{namn} = {url} (ska vara https://{DOMAN}/...)"))
                continue
            rel = unquote(u.path).lstrip("/")
            mal = os.path.normpath(os.path.join(rot, rel))
            if not rel or not mal.startswith(rot + os.sep) or not os.path.isfile(mal):
                fel.append((fil, "saknas", f"{namn} = {url} - filen {rel or '(tom sokvag)'} finns inte i repot"))
            elif os.path.getsize(mal) == 0 or not ar_bild(mal):
                fel.append((fil, "ingen-bild", f"{namn} = {url} - filen {rel} ar tom eller inte PNG/JPEG/WebP"))
        if fil in undantag:
            if any(antal.values()):
                fel.append((fil, "undantag-inaktuellt", f"sidan star i UNDANTAG men har delningstaggar - stryk den ur listan"))
            continue
        for t in TAGGAR:
            if antal[t] != 1:
                fel.append((fil, "antal", f"{antal[t]} st {t} - ska vara exakt 1"))
    return n, fel


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8
OK_TAGGAR = ('<meta property="og:image" content="https://oakstride.se/images/a.png">\n'
             '<meta name="twitter:image" content="https://oakstride.se/images/a.png">\n')
TW = '<meta name="twitter:image" content="https://oakstride.se/images/a.png">\n'


def sjalvtest():
    fall = {
        "saknas": '<meta property="og:image" content="https://oakstride.se/images/finns-inte.png">\n' + TW,
        "fel-doman": '<meta property="og:image" content="https://example.com/images/a.png">\n' + TW,
        "tom": '<meta property="og:image" content="">\n' + TW,
        "ingen-bild": '<meta property="og:image" content="https://oakstride.se/images/tom.png">\n' + TW,
        "antal": TW,  # og:image saknas helt
    }
    # Enkla citattecken ska RAKNAS och provas - har med fel fil, sa att ett
    # overhoppat tagg syns som uteblivet "saknas".
    fall_enkla = "<meta property='og:image' content='https://oakstride.se/images/finns-inte.png'>\n" + TW
    problem = []
    with tempfile.TemporaryDirectory() as tmp:
        os.makedirs(os.path.join(tmp, "images"))
        with open(os.path.join(tmp, "images", "a.png"), "wb") as f:
            f.write(PNG)
        open(os.path.join(tmp, "images", "tom.png"), "wb").close()
        with open(os.path.join(tmp, "ok.html"), "w", encoding="utf-8") as f:
            f.write(OK_TAGGAR)
        n, fel = granska(tmp, {})
        if n != 2 or fel:
            return [f"sjalvtest: giltig sida gav n={n}, fel={fel}"]
        forra = os.getcwd()
        try:
            os.chdir(tmp)
            n, fel = granska(".", {})
        finally:
            os.chdir(forra)
        if n != 2 or fel:
            return [f"sjalvtest: giltig sida med relativ rot gav n={n}, fel={fel}"]
        for kod, rad in list(fall.items()) + [("saknas", fall_enkla)]:
            namn = f"trasig-{kod}.html"
            with open(os.path.join(tmp, namn), "w", encoding="utf-8") as f:
                f.write(rad)
            _, fel = granska(tmp, {})
            if not any(k == kod and fil == namn for fil, k, _ in fel):
                problem.append(f"sjalvtest: felkoden {kod} fangades inte ({rad.splitlines()[0]})")
            os.remove(os.path.join(tmp, namn))
        # Ett undantag som inte langre stammer ska larma, inte tyst ligga kvar.
        with open(os.path.join(tmp, "privacy.html"), "w", encoding="utf-8") as f:
            f.write(OK_TAGGAR)
        _, fel = granska(tmp, UNDANTAG)
        if not any(k == "undantag-inaktuellt" for _, k, _ in fel):
            problem.append("sjalvtest: inaktuellt undantag fangades inte")
        # integritet.html finns inte i tmp - undantaget for den ska larma.
        if not any(k == "undantag-sida-saknas" and fil == "integritet.html" for fil, k, _ in fel):
            problem.append("sjalvtest: undantag for raderad sida fangades inte")
        if any(k == "undantag-sida-saknas" and fil == "privacy.html" for fil, k, _ in fel):
            problem.append("sjalvtest: undantag for befintlig sida larmade felaktigt")
        os.remove(os.path.join(tmp, "privacy.html"))
        os.makedirs(os.path.join(tmp, "sub"))
        with open(os.path.join(tmp, "sub", "x.html"), "w", encoding="utf-8") as f:
            f.write(OK_TAGGAR)
        _, fel = granska(tmp, {"sub/x.html": "prov"})
        if not any(k == "undantag-sida-saknas" and fil == "sub/x.html" for fil, k, _ in fel):
            problem.append("sjalvtest: undantag for sida utanfor skanningen fangades inte")
        # data-property/data-name ar inte delningstaggar - ska inte raknas.
        with open(os.path.join(tmp, "data-attr.html"), "w", encoding="utf-8") as f:
            f.write(OK_TAGGAR + '<meta data-property="og:image" content="https://example.com/x.png">\n'
                    '<meta data-name="twitter:image" content="">\n'
                    '<meta data-x="1" property="og:image" content="https://oakstride.se/images/a.png">\n')
        n, fel = granska(tmp, {})
        # 5 = 4 riktiga + 1 riktig tagg efter ett data-attribut (ska raknas -> antal-fel 2 st og:image).
        dfel = [(k, d) for fil, k, d in fel if fil == "data-attr.html"]
        if n != 5 or dfel != [("antal", "2 st og:image - ska vara exakt 1")]:
            problem.append(f"sjalvtest: data-attribut hanterades fel (n={n}, fel={dfel})")
        os.remove(os.path.join(tmp, "data-attr.html"))
    with tempfile.TemporaryDirectory() as tom:
        n, _ = granska(tom, {})
        if n != 0:
            problem.append("sjalvtest: tom katalog gav referenser")
    return problem


def main():
    problem = sjalvtest()
    if problem:
        for p in problem:
            print(f"::error::{p}")
        return 1
    print("sjalvtest ok (saknas, fel-doman, tom, ingen-bild, antal, enkla citat, undantag, raderad sida, data-attribut)")

    n, fel = granska(".")
    for fil, kod, detalj in fel:
        print(f"::error file={fil}::{kod}: {detalj}")
    if n == 0:
        print("::error::Inga og:image/twitter:image hittades - kontrollen provade ingenting.")
        return 1
    for fil, skal in UNDANTAG.items():
        print(f"undantagen: {fil} ({skal})")
    print(f"kontrollerade {n} delningsbilder, {len(fel)} fel")
    return 1 if fel else 0


if __name__ == "__main__":
    sys.exit(main())
