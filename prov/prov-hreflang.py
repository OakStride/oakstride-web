"""hreflang mot filer: varje svensk/engelsk sida ska ha ett korrekt, omsesidigt par.

Lucka som stod oppen till 2026-12-03: CI kontrollerade att sidorna fanns i
sitemap.xml, men inte att sprakparen pekade pa varandra. En ny sida som kopierats
fran en annan och fatt kvar den gamla sidans hreflang - eller en engelsk sida som
glomde peka tillbaka pa den svenska - syns inte for en besokare, bara for Google,
som da tyst ignorerar hela paret.

Paren HARLEDS ur filernas egna <link rel="alternate" hreflang>, de raknas inte upp
har. Regler, for varje indexerbar *.html i reporoten:
  1. <html lang> ska vara sv eller en. BESLUT 2026-12-03: en regionkod i
     <html lang> godtas - "sv-SE" raknas som sv, "en-GB" som en (det ar samma
     sprak, och Google laser inte <html lang> for hreflang). I hreflang-attributet
     underkanns daremot regionkoder (regel 3): sajten riktar sig inte per land.
  2. canonical och hreflang raknas bara i <head>. En sadan tagg efter <body> -
     eller efter ett element som stanger head implicit - ar ett fel
     (utanfor-head); Google laser dem inte dar.
     Exakt en <link rel="canonical">, och den ska vara sidans egen URL
     (index.html -> https://oakstride.se/, x.html -> https://oakstride.se/x).
  3. Exakt en hreflang vardera for sv, en och x-default - inga andra varden, inga
     dubbletter.
  4. Varje hreflang-URL ar absolut, https, samma doman som canonical, foljer
     sajtens URL-monster och pekar pa en fil som finns och inte har noindex.
  5. Sidan pekar pa sig sjalv med SITT sprak (<html lang>), och inte med det andra.
  6. Partnern (hreflang for det andra spraket) har ratt <html lang> och pekar
     tillbaka pa sidan.
  7. x-default finns och ar samma i bada sidorna i paret, och ar en av parets URL:er.
  8. Noll sidor eller noll par ar ett fel, inte ett gront pass.

Sidor med noindex hoppas over (som i prov-sitemap.py) - men en indexerbar sida far
inte peka pa en noindex-sida.

Sjalvtestet kors forst, varje gang: det bygger trasiga exempel i en tmp-katalog och
kraver att varje felkod faktiskt fangas. Faller sjalvtestet faller hela kontrollen.

Kors fran reporoten: python3 prov/prov-hreflang.py
"""
import glob
import importlib.util
import os
import sys
import tempfile
from html.parser import HTMLParser
from urllib.parse import urlsplit

sys.dont_write_bytecode = True  # ingen prov/__pycache__ fran importen nedan

# EN kalla for URL-monstret och noindex-tolkningen: prov-sitemap.py. Tva kopior
# av samma regel glider isar.
_spec = importlib.util.spec_from_file_location(
    "prov_sitemap", os.path.join(os.path.dirname(os.path.abspath(__file__)), "prov-sitemap.py"))
_sitemap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sitemap)
BAS = _sitemap.BAS
fil_for = _sitemap.fil_for
noindex_i = _sitemap.noindex_i

SPRAK = ("sv", "en")
HREFLANG_TILLATNA = ("sv", "en", "x-default")

# Varje felkod kontrollen kan ge. Sjalvtestet kraver ett exempel per kod.
KODER = {
    "inga-sidor": "inga *.html hittades",
    "inga-par": "inga sprakpar hittades",
    "lang-fel": "<html lang> saknas eller ar inte sv/en",
    "utanfor-head": "canonical/hreflang star utanfor <head> och raknas inte",
    "canonical-fel": "canonical saknas, ar dubbel eller ar inte sidans egen URL",
    "hreflang-saknas": "hreflang for sv eller en saknas",
    "hreflang-okand": "hreflang med annat varde an sv/en/x-default",
    "hreflang-dubbel": "samma hreflang star mer an en gang",
    "url-fel": "hreflang-URL ar inte absolut pa samma doman, eller foljer inte URL-monstret",
    "fil-saknas": "hreflang pekar pa en fil som inte finns",
    "pekar-pa-noindex": "hreflang pekar pa en sida med noindex",
    "sjalv-saknas": "sidan pekar inte pa sig sjalv med sitt eget sprak",
    "sjalv-fel-sprak": "sidan pekar pa sig sjalv med fel sprak",
    "partner-sprak": "partnerns <html lang> stammer inte med hreflang",
    "ej-omsesidig": "partnern pekar inte tillbaka",
    "xdefault-saknas": "x-default saknas",
    "xdefault-inkonsekvent": "x-default skiljer sig inom paret eller pekar utanfor paret",
}


def egen_url(fil):
    namn = os.path.basename(fil)
    return BAS + "/" if namn == "index.html" else BAS + "/" + namn[:-len(".html")]


# Element som far sta i <head>. Allt annat (och <body>, </head> eller text som
# inte bara ar blanksteg) stanger head - i stort som webblasarens parser gor, sa
# en <link> efter det hamnar i body och raknas inte av Google.
# Provet ar MEDVETET STRANGARE an Chrome i tre fall, dar Chrome behaller eller
# flyttar tillbaka taggen till head men provet underkanner:
#   - <noscript> i head som innehaller t.ex. <img> (provet stanger head vid <img>),
#   - <template> i head (provet raknar en <link> i template som om den stod i
#     head, men en <div> dar stanger head - Chrome later innehallet vara inert),
#   - <link> mellan </head> och <body> (Chrome flyttar in den i head igen;
#     provet raknar den som utanfor head).
# Kant falskt larm, lamnat med flit: en BOM forst i filen. Filerna lases som
# utf-8, inte utf-8-sig, sa BOM:en blir text fore <html> och stanger head.
# Hellre ett falskt larm pa en ovanlig konstruktion an ett tyst pass.
HEAD_ELEMENT = {"html", "head", "title", "base", "link", "meta", "style", "script", "noscript", "template"}
# Element vars textinnehall ar legitimt i head och inte ska stanga den.
TEXT_I_HEAD = {"title", "style", "script", "noscript", "template"}


class _Head(HTMLParser):
    """Samlar <html lang>, och canonical/hreflang som star i <head>.

    Taggar i kommentarer syns inte. canonical/hreflang utanfor <head> samlas i
    self.utanfor och blir fel (utanfor-head) - de raknas aldrig som giltiga.
    """

    def __init__(self):
        super().__init__()
        self.lang = None
        self.i_head = True  # head ar implicit oppen tills den stangs
        self.canonical = []
        self.alt = []  # lista, inte dict - annars skrivs dubbletter tyst over
        self.utanfor = []
        self.textdjup = 0  # inne i title/style/script/... dar text ar tillaten

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "").strip() for k, v in attrs}
        if tag == "html" and self.lang is None:
            self.lang = a.get("lang", "")
        if tag not in HEAD_ELEMENT:
            self.i_head = False
        if tag in TEXT_I_HEAD:
            self.textdjup += 1
        if tag != "link":
            return
        rel = a.get("rel", "").lower().split()
        traff = []
        if "canonical" in rel:
            traff.append(("canonical", a.get("href", "")))
        if "alternate" in rel and "hreflang" in a:  # alternate utan hreflang = t.ex. RSS
            traff.append((a["hreflang"].lower(), a.get("href", "")))
        for typ, href in traff:
            if not self.i_head:
                self.utanfor.append((typ, href))
            elif typ == "canonical":
                self.canonical.append(href)
            else:
                self.alt.append((typ, href))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in TEXT_I_HEAD:
            self.textdjup -= 1  # <x/> oppnar inget

    def handle_endtag(self, tag):
        if tag == "head":
            self.i_head = False
        if tag in TEXT_I_HEAD and self.textdjup > 0:
            self.textdjup -= 1

    def handle_data(self, data):
        # En vilsen ">" efter <meta charset="utf-8">> ar text, och text i head
        # stanger head i Chrome (matt med --dump-dom: lankarna hamnar i body).
        # Bara HTML:s egna blanksteg raknas som blanksteg - &nbsp;, U+00A0 och
        # U+3000 ar text och stanger head i Chrome (matt), sa inte str.strip().
        if self.textdjup == 0 and data.strip(" \t\n\f\r"):
            self.i_head = False


def las(fil):
    with open(fil, encoding="utf-8") as f:
        text = f.read()
    p = _Head()
    p.feed(text)
    p.close()
    lang = (p.lang or "").lower().split("-")[0]
    return {"lang": lang, "canonical": p.canonical, "alt": p.alt, "utanfor": p.utanfor,
            "noindex": noindex_i(text)}


def kontrollera(katalog):
    """Returnerar (fel, rader, antal kontrollerade sidor, par, antal noindex). fel = [(kod, fil, text)]."""
    fel, rader = [], []
    bas = urlsplit(BAS)
    filer = sorted(os.path.basename(f) for f in glob.glob(os.path.join(katalog, "*.html")))
    if not filer:
        fel.append(("inga-sidor", ".", f"inga *.html i {katalog} - kontrollen provade ingenting."))
        return fel, rader, 0, set(), 0

    info = {f: las(os.path.join(katalog, f)) for f in filer}
    sidor = [f for f in filer if not info[f]["noindex"]]
    for f in filer:
        if info[f]["noindex"]:
            rader.append(f"hoppar over {f}  (noindex)")

    alts = {}  # fil -> {hreflang: url} for sidor dar varje hreflang star exakt en gang
    for f in sidor:
        i = info[f]
        egen = egen_url(f)
        for typ, href in i["utanfor"]:
            fel.append(("utanfor-head", f, f"{'canonical' if typ == 'canonical' else 'hreflang=' + chr(34) + typ + chr(34)} {href} star utanfor <head> och raknas inte."))
        if i["lang"] not in SPRAK:
            fel.append(("lang-fel", f, f"<html lang=\"{i['lang']}\"> - ska vara sv eller en."))
        if len(i["canonical"]) != 1:
            fel.append(("canonical-fel", f, f"{len(i['canonical'])} canonical-taggar, ska vara exakt en."))
        elif i["canonical"][0] != egen:
            fel.append(("canonical-fel", f, f"canonical {i['canonical'][0]} ar inte sidans egen URL {egen}."))

        per = {}
        for hl, href in i["alt"]:
            per.setdefault(hl, []).append(href)
        a = {}
        for hl, hrefs in per.items():
            if hl not in HREFLANG_TILLATNA:
                fel.append(("hreflang-okand", f, f"hreflang=\"{hl}\" - bara sv, en och x-default ar tillatna."))
                continue
            if len(hrefs) > 1:
                fel.append(("hreflang-dubbel", f, f"hreflang=\"{hl}\" star {len(hrefs)} ganger."))
                continue
            href = hrefs[0]
            u = urlsplit(href)
            if u.scheme != bas.scheme or u.netloc != bas.netloc:
                fel.append(("url-fel", f, f"hreflang=\"{hl}\" {href!r} ar inte absolut pa {bas.scheme}://{bas.netloc} (canonical-domanen)."))
                continue
            mal = fil_for(href)
            if mal is None:
                fel.append(("url-fel", f, f"hreflang=\"{hl}\" {href} foljer inte URL-monstret ({BAS}/ eller {BAS}/<namn>)."))
                continue
            if mal not in info:
                fel.append(("fil-saknas", f, f"hreflang=\"{hl}\" {href} pekar pa {mal}, som inte finns."))
                continue
            if info[mal]["noindex"]:
                fel.append(("pekar-pa-noindex", f, f"hreflang=\"{hl}\" {href} pekar pa {mal}, som har noindex."))
                continue
            a[hl] = href
        for s in SPRAK:
            if s not in per:
                fel.append(("hreflang-saknas", f, f"hreflang=\"{s}\" saknas."))
        if "x-default" not in per:
            fel.append(("xdefault-saknas", f, "hreflang=\"x-default\" saknas."))

        if i["lang"] in SPRAK:
            ann = "en" if i["lang"] == "sv" else "sv"
            if a.get(ann) == egen:
                fel.append(("sjalv-fel-sprak", f, f"pekar pa sig sjalv som hreflang=\"{ann}\", men <html lang=\"{i['lang']}\">."))
            if i["lang"] in a and a[i["lang"]] != egen:
                fel.append(("sjalv-saknas", f, f"hreflang=\"{i['lang']}\" pekar pa {a[i['lang']]}, inte pa sidan sjalv ({egen})."))
        alts[f] = a

    par = set()
    for f in sidor:
        i, a = info[f], alts[f]
        if i["lang"] not in SPRAK:
            continue
        ann = "en" if i["lang"] == "sv" else "sv"
        if ann not in a or a[ann] == egen_url(f):
            continue  # redan rapporterat ovan
        partner = fil_for(a[ann])
        if info[partner]["lang"] != ann:
            fel.append(("partner-sprak", f, f"hreflang=\"{ann}\" pekar pa {partner}, som har <html lang=\"{info[partner]['lang']}\">."))
            continue
        tillbaka = alts[partner].get(i["lang"])
        if tillbaka != egen_url(f):
            fel.append(("ej-omsesidig", f, f"pekar pa {partner} som hreflang=\"{ann}\", men {partner} pekar inte tillbaka "
                                           f"(dess hreflang=\"{i['lang']}\" ar {tillbaka})."))
            continue
        if f > partner:
            continue  # paret ses fran bada hall - kontrollera x-default en gang
        xa, xb = a.get("x-default"), alts[partner].get("x-default")
        paret = (egen_url(f), egen_url(partner))
        if xa is not None and xb is not None and (xa != xb or xa not in paret):
            fel.append(("xdefault-inkonsekvent", f, f"x-default ar {xa} i {f} men {xb} i {partner} - ska vara lika och en av {paret[0]}, {paret[1]}."))
            continue
        if xa is None or xb is None:
            continue  # xdefault-saknas redan rapporterat
        par.add((f, partner))
        rader.append(f"ok  {f} ({i['lang']}) <-> {partner} ({ann})  x-default {xa}")

    if not par:
        fel.append(("inga-par", ".", f"inga godkanda sprakpar bland {len(sidor)} indexerbara sidor - kontrollen provade ingenting."))
    return fel, rader, len(sidor), par, len(filer) - len(sidor)


# ---------------------------------------------------------------- sjalvtest

def _sida(lang, namn, alt, canonical=None, extra=""):
    url = egen_url(namn)
    canon = f'<link rel="canonical" href="{canonical if canonical is not None else url}">\n' if canonical != "" else ""
    links = "".join(f'<link rel="alternate" hreflang="{hl}" href="{h}">\n' for hl, h in alt)
    return f'<!DOCTYPE html>\n<html lang="{lang}">\n<head>\n{canon}{links}{extra}</head>\n<body></body>\n</html>\n'


NI_TAGG = '<meta name="robots" content="noindex">\n'


def _grund():
    """Tva korrekta par, varav ett med roten (index.html <-> /)."""
    r, sv, st, wb = BAS + "/", BAS + "/sv", BAS + "/studio", BAS + "/webbstudio"
    return {
        "index.html": _sida("en", "index.html", [("en", r), ("sv", sv), ("x-default", r)]),
        "sv.html": _sida("sv", "sv.html", [("en", r), ("sv", sv), ("x-default", r)]),
        "studio.html": _sida("en", "studio.html", [("en", st), ("sv", wb), ("x-default", st)]),
        "webbstudio.html": _sida("sv", "webbstudio.html", [("en", st), ("sv", wb), ("x-default", st)]),
    }


def _exempel():
    st, wb = BAS + "/studio", BAS + "/webbstudio"
    NI = NI_TAGG

    def wb_med(alt, **kw):
        return {"webbstudio.html": _sida("sv", "webbstudio.html", alt, **kw)}

    return [
        # (namn, andringar mot grunden - None tar bort filen, forvantad kod)
        ("tom katalog", "TOM", "inga-sidor"),
        ("alla sidor noindex", {k: v.replace("</head>", NI + "</head>") for k, v in _grund().items()}, "inga-par"),
        ("html lang saknas", {"webbstudio.html": _grund()["webbstudio.html"].replace(' lang="sv"', "")}, "lang-fel"),
        ("hreflang i body", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            f'<link rel="alternate" hreflang="en" href="{st}">\n', "").replace(
            "<body>", f'<body>\n<link rel="alternate" hreflang="en" href="{st}">\n')}, "utanfor-head"),
        ("hreflang efter element som stanger head", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            "<head>\n", "<head>\n<div></div>\n")}, "utanfor-head"),
        ("text i head stanger head", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            "<head>\n", '<head>\n<meta charset="utf-8">>\n')}, "utanfor-head"),
        ("&nbsp; i head stanger head", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            "<head>\n", "<head>\n&nbsp;\n")}, "utanfor-head"),
        ("text efter </title> stanger head", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            "<head>\n", "<head>\n<title>T</title>>\n")}, "utanfor-head"),
        ("hreflang efter </head> fore <body>", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            f'<link rel="alternate" hreflang="en" href="{st}">\n', "").replace(
            "</head>\n", f'</head>\n<link rel="alternate" hreflang="en" href="{st}">\n')}, "utanfor-head"),
        ("canonical saknas", wb_med([("en", st), ("sv", wb), ("x-default", st)], canonical=""), "canonical-fel"),
        ("canonical pa www", wb_med([("en", st), ("sv", wb), ("x-default", st)],
                                    canonical="https://www.oakstride.se/webbstudio"), "canonical-fel"),
        ("sv saknas", wb_med([("en", st), ("x-default", st)]), "hreflang-saknas"),
        ("en saknas", wb_med([("sv", wb), ("x-default", st)]), "hreflang-saknas"),
        ("hreflang i kommentar raknas inte", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            f'<link rel="alternate" hreflang="en" href="{st}">',
            f'<!-- <link rel="alternate" hreflang="en" href="{st}"> -->')}, "hreflang-saknas"),
        ("hreflang sv-SE", wb_med([("en", st), ("sv", wb), ("sv-se", wb), ("x-default", st)]), "hreflang-okand"),
        ("dubbel en", wb_med([("en", st), ("en", BAS + "/"), ("sv", wb), ("x-default", st)]), "hreflang-dubbel"),
        ("relativ URL", wb_med([("en", "/studio"), ("sv", wb), ("x-default", st)]), "url-fel"),
        ("annan doman", wb_med([("en", "https://example.com/studio"), ("sv", wb), ("x-default", st)]), "url-fel"),
        ("http i stallet for https", wb_med([("en", "http://oakstride.se/studio"), ("sv", wb), ("x-default", st)]), "url-fel"),
        (".html i URL", wb_med([("en", BAS + "/studio.html"), ("sv", wb), ("x-default", st)]), "url-fel"),
        ("fil saknas", wb_med([("en", BAS + "/finns-inte"), ("sv", wb), ("x-default", st)]), "fil-saknas"),
        ("partner har noindex", {"studio.html": _grund()["studio.html"].replace("</head>", NI + "</head>")}, "pekar-pa-noindex"),
        ("sv-sida pekar pa sig sjalv som en", wb_med([("en", wb), ("sv", wb), ("x-default", st)]), "sjalv-fel-sprak"),
        ("fel html lang", {"webbstudio.html": _grund()["webbstudio.html"].replace(' lang="sv"', ' lang="en"')}, "sjalv-fel-sprak"),
        ("sv pekar pa annan sida", wb_med([("en", st), ("sv", BAS + "/sv"), ("x-default", st)]), "sjalv-saknas"),
        ("partner har fel sprak", wb_med([("en", BAS + "/sv"), ("sv", wb), ("x-default", st)]), "partner-sprak"),
        ("partner pekar inte tillbaka", {
            "studio.html": _sida("en", "studio.html", [("en", st), ("sv", BAS + "/sv"), ("x-default", st)])}, "ej-omsesidig"),
        ("x-default saknas", wb_med([("en", st), ("sv", wb)]), "xdefault-saknas"),
        ("x-default olika i paret", wb_med([("en", st), ("sv", wb), ("x-default", wb)]), "xdefault-inkonsekvent"),
        ("x-default utanfor paret", {
            "webbstudio.html": _sida("sv", "webbstudio.html", [("en", st), ("sv", wb), ("x-default", BAS + "/")]),
            "studio.html": _sida("en", "studio.html", [("en", st), ("sv", wb), ("x-default", BAS + "/")])},
         "xdefault-inkonsekvent"),
    ]


def _kor_i(filer):
    with tempfile.TemporaryDirectory() as d:
        for namn, text in filer.items():
            with open(os.path.join(d, namn), "w", encoding="utf-8") as f:
                f.write(text)
        return kontrollera(d)


def sjalvtest():
    fel = []
    g, _, n, par, _ = _kor_i(_grund())
    if g or n != 4 or len(par) != 2:
        fel.append(f"grunden ska ge 0 fel, 4 sidor, 2 par - gav {len(g)} fel {[k for k, _, _ in g]}, {n} sidor, {len(par)} par.")
    fangade = set()
    exempel = _exempel()
    for namn, andr, kod in exempel:
        if andr == "TOM":
            filer = {}
        else:
            filer = _grund()
            for k, v in andr.items():
                if v is None:
                    filer.pop(k, None)
                else:
                    filer[k] = v
        koder = {k for k, _, _ in _kor_i(filer)[0]}
        if kod in koder:
            fangade.add(kod)
        else:
            fel.append(f"exempel '{namn}' skulle ge {kod}, gav {sorted(koder) or 'inga fel'}.")
    # Exempel som SKA godtas - ett beslut ar inte bevisat forran det ar provat.
    # noindex-rakningen i summeringen: grunden plus en noindex-sida ska ge 1.
    extra = _grund()
    extra["utkast.html"] = _sida("sv", "utkast.html", [], extra=NI_TAGG)
    ef, _, en, epar, ek = _kor_i(extra)
    if ef or en != 4 or len(epar) != 2 or ek != 1:
        fel.append(f"noindex-rakning: grund + 1 noindex-sida ska ge 0 fel, 4 sidor, 2 par, 1 overhoppad - "
                   f"gav {[k for k, _, _ in ef]}, {en} sidor, {len(epar)} par, {ek} overhoppade.")
    # Exempel som ska godtas. Text i title/style/script ska INTE stanga head.
    godtas = [
        ("text i title/style/script godtas", {"webbstudio.html": _grund()["webbstudio.html"].replace(
            "<head>\n", "<head>\n<title>T</title><style>a{}</style><script>var x=1;</script>\n")}),
        ("html lang sv-SE godtas", {"webbstudio.html": _grund()["webbstudio.html"].replace(' lang="sv"', ' lang="sv-SE"')}),
        ("html lang en-GB godtas", {"studio.html": _grund()["studio.html"].replace(' lang="en"', ' lang="en-GB"')}),
    ]
    for namn, andr in godtas:
        filer = _grund()
        filer.update(andr)
        koder = sorted({k for k, _, _ in _kor_i(filer)[0]})
        if koder:
            fel.append(f"exempel '{namn}' skulle ge inga fel, gav {koder}.")
    otestade = set(KODER) - {k for _, _, k in exempel}
    for k in sorted(otestade):
        fel.append(f"felkoden {k} saknar exempel - den ar inte bevisad.")
    print(f"sjalvtest: {len(fangade)}/{len(KODER)} feltyper fangade, {len(exempel)} trasiga exempel, {len(godtas)} som ska godtas, noindex-rakning {'ok' if ek == 1 else 'FEL'}, grunden ren: {'ja' if not g else 'NEJ'}")
    return fel


def main():
    fel_sjalv = sjalvtest()
    for f in fel_sjalv:
        print(f"::error file=prov/prov-hreflang.py::sjalvtest: {f}")

    fel, rader, n, par, k = kontrollera(".")
    for r in rader:
        print(r)
    print(f"kontrollerade {n} indexerbara sidor, {len(par)} sprakpar, hoppade over {k} noindex-sidor")
    for kod, fil, text in fel:
        print(f"::error file={fil}::[{kod}] {text}")
    return 1 if (fel or fel_sjalv) else 0


if __name__ == "__main__":
    sys.exit(main())
