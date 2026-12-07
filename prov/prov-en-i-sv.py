"""Engelsk text i svenska filer: spegelbilden av "Svensk text i engelska filer".

Lucka som stod oppen till 2026-12-07: CI fangade en svensk mening som glomts kvar
i en engelsk fil (svenska tecken ar en stark signal), men inte det omvanda - en
engelsk mening som kopierats in i en svensk sida och aldrig oversatts. Engelska
har inga egna tecken, sa signalen far i stallet vara SMAORDEN: en textbit som
innehaller minst tva engelska funktionsord och fler engelska an svenska ar
nastan aldrig svensk prosa.

Vad som kontrolleras, i varje *.html i reporoten med <html lang="sv..."> (HARLEDD
ur lang, inte uppraknad - en ny svensk sida tacks automatiskt):
  - synlig text, uppdelad per blockelement (p, li, h1-h6, a, button, td ...),
  - attributen alt, title, aria-label och placeholder,
  - <meta> description, og:* och twitter:*.
Text i <script>, <style> och HTML-kommentarer kontrolleras inte.

Undantaget ar HTML-standardens eget: ett element med lang="en" (eller annat
icke-svenskt sprak) ar engelska MED FLIT, och allt inuti det hoppas over. Det ar
ratt satt att mata ut en engelsk kalltitel ocksa for skarmlasare, som annars
laser den med svensk uttalsmodell. Inget ord- eller radundantag finns - samma
beslut som i den svenska kontrollen 2026-12-02: ett undantag som slapper igenom
en hel rad doljer verkliga traffar.

Vad kontrollen INTE ser (det ar en heuristik, ingen oversattningsgranskning):
  - en engelsk textbit med farre an tva funktionsord ("Book a call", "Read more"),
  - engelska som blandats in i en i ovrigt svensk mening,
  - text som satts med JavaScript.
Den ersatter alltsa ingen granskning - den fangar det vanligaste felet: ett helt
stycke som kopierats fran den engelska sidan och glomts.

Sjalvtestet kors forst, varje gang: det bygger trasiga exempel i en tmp-katalog
och kraver att varje felkod fangas, och att exemplen som ska godtas godtas.
Faller sjalvtestet faller hela kontrollen.

Kors fran reporoten: python3 prov/prov-en-i-sv.py
"""
import glob
import os
import re
import sys
import tempfile
from html.parser import HTMLParser

sys.dont_write_bytecode = True

# Funktionsord som inte ocksa ar vanliga svenska ord eller forkortningar.
# Medvetet UTELAMNADE: "it" (IT-chef), "in" (kliv in), "be" (be om), "for" (= normaliserat "för"), "a" (enstaka
# bokstav i listor), "i" (svenska), "man" (svenska).
EN = frozenset("""the and of to with your our is are we you that this on will
what how who not an from by they their have has or at as does can""".split())
SV = frozenset("""och att det for som med ar vi du pa en ett av till har kan inte
den de om sa vad hur vem eller men ni er var vara din sig ska nar""".split())
# SV star utan aao for att jamforas efter normalisering (se ord()).

BLOCK = frozenset("""p li h1 h2 h3 h4 h5 h6 td th dt dd title button a label
summary blockquote figcaption div section article header footer nav main aside
span option legend caption""".split())
VOID = frozenset("""area base br col embed hr img input link meta source track
wbr""".split())
ATTR = ("alt", "title", "aria-label", "placeholder")

KODER = {
    "en-text": "synlig text ser engelsk ut",
    "en-attr": "ett attribut (alt/title/aria-label/placeholder) ser engelskt ut",
    "en-meta": "en meta-beskrivning ser engelsk ut",
    "inga-sidor": "inga svenska filer hittades - kontrollen provade ingenting",
}

_NORM = str.maketrans("åäöÅÄÖé", "aaoAAOe")


def ord_i(text):
    return re.findall(r"[a-z']+", text.translate(_NORM).lower())


def ser_engelsk_ut(text):
    w = ord_i(text)
    e = sum(x in EN for x in w)
    s = sum(x in SV for x in w)
    return e >= 2 and e > s, e, s


def _svensk(lang):
    return (lang or "").lower().split("-")[0] == "sv"


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []          # [(tag, ar_svensk)]
        self.skip = 0            # inne i script/style
        self.buf, self.rad = [], None
        self.bitar = []          # [(kod, rad, text)]

    def _svenskt_har(self):
        for _, sv in reversed(self.stack):
            if sv is not None:
                return sv
        return True

    def _flush(self):
        t = " ".join(" ".join(self.buf).split())
        if t:
            self.bitar.append(("en-text", self.rad, t))
        self.buf, self.rad = [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in BLOCK or tag == "br":
            self._flush()
        egen = None
        if "lang" in a:
            egen = _svensk(a["lang"])
        if tag not in VOID:
            self.stack.append((tag, egen))
        if tag in ("script", "style"):
            self.skip += 1
        sv = egen if egen is not None else self._svenskt_har()
        if not sv:
            return
        rad = self.getpos()[0]
        for k in ATTR:
            if a.get(k):
                self.bitar.append(("en-attr", rad, f'{k}="{a[k]}"'))
        if tag == "meta" and a.get("content"):
            namn = (a.get("name") or "").lower()
            prop = (a.get("property") or "").lower()
            if namn in ("description",) or namn.startswith("twitter:") or prop.startswith("og:"):
                self.bitar.append(("en-meta", rad, a["content"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self._flush()
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        # Pop till matchande tagg; en stangtagg utan oppning ignoreras.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.skip or not self._svenskt_har():
            # Text i ett engelskt element bryter en svensk bit i tva delar,
            # sa att svensk text fore och efter inte klistras ihop.
            if not self.skip:
                self._flush()
            return
        if data.strip():
            if self.rad is None:
                self.rad = self.getpos()[0]
            self.buf.append(data)


def svenska_filer(katalog):
    ut = []
    for f in sorted(glob.glob(os.path.join(katalog, "*.html"))):
        with open(f, encoding="utf-8") as h:
            text = h.read()
        m = re.search(r'<html[^>]*\slang="([^"]*)"', text)
        if m and _svensk(m.group(1)):
            ut.append((f, text))
    return ut


def kontrollera(katalog):
    """Returnerar (fel, antal kontrollerade filer). fel = [(kod, fil, rad, text)]."""
    fel = []
    filer = svenska_filer(katalog)
    if not filer:
        return [("inga-sidor", katalog, 0, KODER["inga-sidor"])], 0
    for f, text in filer:
        p = _Text()
        p.feed(text)
        p.close()
        p._flush()
        for kod, rad, bit in p.bitar:
            eng, e, s = ser_engelsk_ut(bit)
            if eng:
                fel.append((kod, os.path.basename(f), rad, f"{KODER[kod]} (en={e}, sv={s}): {bit[:140]}"))
    return fel, len(filer)


# ---------------------------------------------------------------- sjalvtest

def _sida(body, head=""):
    return ('<!DOCTYPE html>\n<html lang="sv">\n<head>\n<meta charset="utf-8">\n'
            '<title>Vi hjälper er med IT-ledning</title>\n'
            '<meta name="description" content="OakStride hjälper företag att styra sin IT och sina AI-agenter.">\n'
            f'{head}</head>\n<body>\n{body}\n</body>\n</html>\n')


GRUND_BODY = ('<h1>Bygg en AI-agent först</h1>\n'
              '<p>Det är svårt att veta vem som äger besluten när en agent tar över ett arbetsmoment.</p>\n'
              '<img src="x.jpg" alt="En robot som sorterar post">\n'
              '<p>Vi använder Microsoft Copilot Studio och Power Automate.</p>\n')


def _exempel():
    return [
        ("engelskt stycke", {"sv.html": _sida(GRUND_BODY + "<p>The best way for you and your team to start.</p>")}, "en-text"),
        ("engelska med inbaddade taggar", {"sv.html": _sida(GRUND_BODY + "<p>The <b>best</b> way to <a href='#'>do it</a> for your team.</p>")}, "en-text"),
        ("engelsk alt", {"sv.html": _sida(GRUND_BODY + '<img src="y.jpg" alt="A robot sorting the mail for you">')}, "en-attr"),
        ("engelsk aria-label", {"sv.html": _sida(GRUND_BODY + '<button aria-label="Open the menu for your account">x</button>')}, "en-attr"),
        ("engelsk meta description", {"sv.html": _sida(GRUND_BODY, '<meta property="og:description" content="We help you run your IT and your agents.">\n')}, "en-meta"),
        ("engelska efter ett stangt lang=en", {"sv.html": _sida(GRUND_BODY + '<p><span lang="en">Quote</span> The best way for you and your team.</p>')}, "en-text"),
        ("engelsk title", {"sv.html": _sida(GRUND_BODY).replace("Vi hjälper er med IT-ledning", "We help you with the IT")}, "en-text"),
        ("inga svenska filer", "TOM", "inga-sidor"),
    ]


def _godtas():
    return [
        ("kalltitel med lang=en", _sida(GRUND_BODY + '<p>Källa: <a lang="en" href="#">What CIOs use to build an agentic enterprise</a>, CIO.com.</p>')),
        ("engelska i script/style/kommentar", _sida(GRUND_BODY + '<script>// the best way to do it for you\nvar x = "and the";</script>'
                                                    '<style>/* the header for the page and the menu */</style><!-- this is for the team and you -->')),
        ("engelskt block med lang=en", _sida(GRUND_BODY + '<blockquote lang="en"><p>We are the team that you can trust with your IT.</p></blockquote>')),
        ("svensk text inne i lang=en igen", _sida(GRUND_BODY + '<div lang="en"><p lang="sv">Vi hjälper dig att komma igång.</p></div>')),
        ("engelsk fil hoppas over", '<!DOCTYPE html><html lang="en"><body><p>The best way for you and your team.</p></body></html>'),
    ]


def _kor_i(filer):
    with tempfile.TemporaryDirectory() as d:
        for namn, text in filer.items():
            with open(os.path.join(d, namn), "w", encoding="utf-8") as f:
                f.write(text)
        return kontrollera(d)


def sjalvtest():
    fel = []
    g, n = _kor_i({"sv.html": _sida(GRUND_BODY)})
    if g or n != 1:
        fel.append(f"grunden ska ge 0 fel och 1 fil - gav {[k for k, *_ in g]}, {n} filer.")
    fangade = set()
    exempel = _exempel()
    for namn, filer, kod in exempel:
        koder = {k for k, *_ in _kor_i({} if filer == "TOM" else filer)[0]}
        if kod in koder:
            fangade.add(kod)
        else:
            fel.append(f"exempel '{namn}' skulle ge {kod}, gav {sorted(koder) or 'inga fel'}.")
    godtas = _godtas()
    for namn, text in godtas:
        # Den engelska filen ensam ger inga-sidor; lagg grunden bredvid.
        koder = sorted({k for k, *_ in _kor_i({"sv.html": _sida(GRUND_BODY), "x.html": text})[0]})
        if koder:
            fel.append(f"exempel '{namn}' skulle ge inga fel, gav {koder}.")
    for k in sorted(set(KODER) - {k for _, _, k in exempel}):
        fel.append(f"felkoden {k} saknar exempel - den ar inte bevisad.")
    print(f"sjalvtest: {len(fangade)}/{len(KODER)} feltyper fangade, {len(exempel)} trasiga exempel, "
          f"{len(godtas)} som ska godtas, grunden ren: {'ja' if not g else 'NEJ'}")
    return fel


def main():
    fel_sjalv = sjalvtest()
    for f in fel_sjalv:
        print(f"::error file=prov/prov-en-i-sv.py::sjalvtest: {f}")
    fel, n = kontrollera(".")
    print(f"kontrollerade {n} svenska filer")
    for kod, fil, rad, text in fel:
        print(f"::error file={fil},line={rad}::[{kod}] {text}")
    return 1 if (fel or fel_sjalv) else 0


if __name__ == "__main__":
    sys.exit(main())
