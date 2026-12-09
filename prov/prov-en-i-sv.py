"""Engelsk text i svenska filer: spegelbilden av "Svensk text i engelska filer".

Lucka som stod oppen till 2026-12-07: CI fangade en svensk mening som glomts kvar
i en engelsk fil (svenska tecken ar en stark signal), men inte det omvanda - en
engelsk mening som kopierats in i en svensk sida och aldrig oversatts. Engelska
har inga egna tecken, sa signalen far i stallet vara SMAORDEN: en textbit som
innehaller minst tva engelska funktionsord och fler engelska an svenska ar
nastan aldrig svensk prosa.

Ordet jamfors som det star, MED a/a/o. "an", "at" och "on" ar engelska; "än",
"åt" och "ön" ar svenska och raknas inte som engelska (granskningsfynd web#48:
en tidigare version normaliserade bort prickarna och fallde "Mer an halften gick
at till drift").

Vilka filer: varje *.html i reporoten OCH i undermappar (examples/ ar
exempelsajter som visas for prospekt). Spraket HARLEDS ur <html lang>, sa en ny
sida tacks automatiskt. lang lases med en HTML-parser ur den forsta verkliga
<html>-taggen (inte ur en kommentar eller ett script), skiftlagesokansligt och
med eller utan citattecken. En fil vars <html lang> varken ar sv eller en ar ett FEL
(lang-saknas) - annars hade den tyst hoppats over.

Vad som kontrolleras i en svensk fil:
  - synlig text, uppdelad per blockelement (p, li, h1-h6, a, button, td ...),
  - attributen alt, title, aria-label och placeholder,
  - <meta> description, og:* och twitter:*.
Text i <script>, <style> och HTML-kommentarer kontrolleras inte.

Undantaget ar HTML-standardens eget: ett element med lang="en" (eller annat
icke-svenskt sprak) ar engelska MED FLIT, och allt inuti det hoppas over - utom
det som i sin tur markerats lang="sv". Det ar ratt satt att mata ut en engelsk
kalltitel ocksa for skarmlasare. Inget ord- eller radundantag finns - samma
beslut som i den svenska kontrollen 2026-12-02.

Ett lang-element som aldrig stangs skulle tysta resten av sidan. Darfor:
<p> och <li> stangs implicit som i HTML, och ett icke-svenskt element som
fortfarande ar oppet vid filslut ar ett FEL (lang-oavslutat). lang="" ar ett
FEL (lang-tom): det betyder "okant sprak" och skulle annars tysta innehallet.

Vad kontrollen INTE ser (det ar en heuristik, ingen oversattningsgranskning):
  - en engelsk textbit med farre an tva funktionsord ("Book a call",
    "I built an AI agent"),
  - engelska som blandats in i en i ovrigt svensk mening,
  - text som satts med JavaScript.
Matt 2026-12-07: de atta engelska sidorna korda som om de vore svenska ger 82 %
(248 av 303) fallda av textbitarna med minst sex ord; resten ar mest korta rubriker.

Sjalvtestet kors forst, varje gang: trasiga exempel ska ge sin felkod, och
exempel som ska godtas ska godtas - bada slagen ar valda sa att de faller om
en bestamd del av koden tas bort (mutationerna fran granskningen av web#48).

Kors fran reporoten: python3 prov/prov-en-i-sv.py
"""
import glob
import os
import re
import sys
import tempfile
from html.parser import HTMLParser

sys.dont_write_bytecode = True

# Engelska funktionsord som inte ocksa ar svenska ord. Medvetet UTELAMNADE:
# "it" (IT-chef), "in" (kliv in), "be" (be om), "a" (bokstav i listor),
# "i" och "man" (svenska), "by" och "is" (by, is - svenska substantiv).
EN = frozenset("""the and of to with your our are we you for that this on will
what how who not an from they their have has or at as does can""".split())
SV = frozenset("""och att det för som med är vi du på en ett av till har kan inte
den de om så vad hur vem eller men ni er vår våra din sig ska när än åt""".split())

BLOCK = frozenset("""p li h1 h2 h3 h4 h5 h6 td th dt dd title button a label
summary blockquote figcaption div section article header footer nav main aside
span option legend caption""".split())
VOID = frozenset("""area base br col embed hr img input link meta source track
wbr""".split())
# Taggar som stanger ett oppet <p> implicit (HTML-standarden, forkortad).
STANGER_P = frozenset("""address article aside blockquote details div dl fieldset
figcaption figure footer form h1 h2 h3 h4 h5 h6 header hr main menu nav ol p pre
section table ul dialog search hgroup center listing xmp""".split())
# Ovriga implicita stangningar: tagg -> (vad den stanger, granser den inte gar forbi).
IMPLICIT = {
    "li": ({"li"}, {"ul", "ol", "menu"}),
    "dt": ({"dt", "dd"}, {"dl"}),
    "dd": ({"dt", "dd"}, {"dl"}),
    "td": ({"td", "th"}, {"tr", "table"}),
    "th": ({"td", "th"}, {"tr", "table"}),
    "tr": ({"tr", "td", "th"}, {"table", "tbody", "thead", "tfoot"}),
    "tbody": ({"tbody", "thead", "tfoot", "tr", "td", "th"}, {"table"}),
    "thead": ({"tbody", "thead", "tfoot", "tr", "td", "th"}, {"table"}),
    "tfoot": ({"tbody", "thead", "tfoot", "tr", "td", "th"}, {"table"}),
    "option": ({"option"}, {"select", "datalist", "optgroup"}),
    "optgroup": ({"option", "optgroup"}, {"select"}),
    "rt": ({"rt", "rp"}, {"ruby"}),
    "rp": ({"rt", "rp"}, {"ruby"}),
}
VALFRITT_SLUT = frozenset("""p li dt dd option optgroup td th tr tbody thead tfoot
colgroup rt rp""".split())
ATTR = ("alt", "title", "aria-label", "placeholder")

KODER = {
    "en-text": "synlig text ser engelsk ut",
    "en-attr": "ett attribut (alt/title/aria-label/placeholder) ser engelskt ut",
    "en-meta": "en meta-beskrivning ser engelsk ut",
    "lang-saknas": "<html lang> ar varken sv eller en - filen kontrolleras inte",
    "lang-oavslutat": "ett element med icke-svenskt lang stangs aldrig - resten av sidan kontrolleras inte",
    "lang-tom": 'lang="" (okant sprak) tystar kontrollen for elementets innehall',
    "inga-sidor": "inga svenska filer hittades - kontrollen provade ingenting",
}



def ord_i(text):
    return re.findall(r"[a-zåäöé']+", text.lower())


def ser_engelsk_ut(text):
    w = ord_i(text)
    e = sum(x in EN for x in w)
    s = sum(x in SV for x in w)
    return e >= 2 and e > s, e, s


def _bas(lang):
    return (lang or "").strip().lower().split("-")[0]


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []          # [(tag, ar_svensk eller None, rad)]
        self.skip = 0            # inne i script/style
        self.buf, self.rad = [], None
        self.bitar = []          # [(kod, rad, text)]
        self.fel = []            # [(kod, rad, text)] - strukturfel

    def _svenskt_har(self):
        for _, sv, _ in reversed(self.stack):
            if sv is not None:
                return sv
        return True

    def _flush(self):
        t = " ".join(" ".join(self.buf).split())
        if t:
            self.bitar.append(("en-text", self.rad, t))
        self.buf, self.rad = [], None

    def _stang_till(self, i, implicit=()):
        # Element som stangs av nagot annat an sin egen sluttagg: tillatet bara
        # for taggar med valfri sluttagg. Ett <div lang="en"> som stangs av
        # </body> har tystat allt dit - det ar felet lang-oavslutat.
        for tag, sv, rad in self.stack[i:]:
            if (tag, sv, rad) in implicit:
                continue
            if sv is False and tag not in VALFRITT_SLUT:
                self.fel.append(("lang-oavslutat", rad, f"<{tag}> med icke-svenskt lang stangs aldrig med </{tag}>"))
        del self.stack[i:]

    def _implicit(self, tag):
        if tag in STANGER_P:
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == "p":
                    del self.stack[i:]
                    break
                if self.stack[i][0] in ("div", "section", "article", "main", "body", "td", "li", "blockquote"):
                    break
        if tag in IMPLICIT:
            stanger, grans = IMPLICIT[tag]
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] in grans:
                    break
                if self.stack[i][0] in stanger:
                    # Ytterst forst: <tr> stanger en oppen <td> och dess <tr>.
                    j = i
                    for k in range(i - 1, -1, -1):
                        if self.stack[k][0] in grans:
                            break
                        if self.stack[k][0] in stanger:
                            j = k
                    del self.stack[j:]
                    break

    def handle_starttag(self, tag, attrs, sjalvstangd=False):
        a = dict(attrs)
        if tag in BLOCK or tag == "br":
            self._flush()
        self._implicit(tag)
        rad = self.getpos()[0]
        egen = None
        # Sidans sprak avgors av _HtmlLang (forsta <html>). En webblasare later
        # en senare <html lang> bli utan verkan, sa den far inte oppna ett scope.
        if "lang" in a and tag != "html":
            if not (a["lang"] or "").strip():
                self.fel.append(("lang-tom", rad, f"<{tag} lang=\"\">"))
            else:
                egen = _bas(a["lang"]) == "sv"
        if tag not in VOID and not sjalvstangd:
            self.stack.append((tag, egen, rad))
        if tag in ("script", "style") and not sjalvstangd:
            self.skip += 1
        sv = egen if egen is not None else self._svenskt_har()
        if not sv:
            return
        for k in ATTR:
            if a.get(k):
                self.bitar.append(("en-attr", rad, f'{k}="{a[k]}"'))
        if tag == "meta" and a.get("content"):
            namn = (a.get("name") or "").lower()
            prop = (a.get("property") or "").lower()
            if namn == "description" or namn.startswith("twitter:") or prop.startswith("og:"):
                self.bitar.append(("en-meta", rad, a["content"]))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, sjalvstangd=True)

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self._flush()
        if tag in ("script", "style") and self.skip:
            self.skip -= 1
        # Pop till matchande tagg; en stangtagg utan oppning ignoreras.
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                self._stang_till(i, implicit=(self.stack[i],))
                break

    def handle_data(self, data):
        if self.skip:
            return
        if not self._svenskt_har():
            # Text i ett engelskt element bryter en svensk bit i tva delar,
            # sa att svensk text fore och efter inte klistras ihop.
            self._flush()
            return
        if data.strip():
            if self.rad is None:
                self.rad = self.getpos()[0]
            self.buf.append(data)

    def avsluta(self):
        self.close()
        self._flush()
        self._stang_till(0)


class _HtmlLang(HTMLParser):
    """Laser lang fran den forsta VERKLIGA <html>-taggen - en <html lang> i en
    kommentar eller ett script ar inte sidans sprak (granskningsfynd web#48)."""
    def __init__(self):
        super().__init__()
        self.lang = self.funnen = None

    def handle_starttag(self, tag, attrs):
        if tag == "html" and not self.funnen:
            self.funnen = True
            self.lang = dict(attrs).get("lang")


def html_lang(text):
    p = _HtmlLang()
    p.feed(text)
    p.close()
    return _bas(p.lang) if p.lang else None


def filer_i(katalog):
    return sorted(glob.glob(os.path.join(katalog, "**", "*.html"), recursive=True))


def kontrollera(katalog):
    """Returnerar (fel, antal svenska filer, antal engelska filer). fel = [(kod, fil, rad, text)]."""
    fel, nsv, nen = [], 0, 0
    for f in filer_i(katalog):
        namn = os.path.relpath(f, katalog).replace(os.sep, "/")
        with open(f, encoding="utf-8-sig") as h:
            text = h.read()
        lang = html_lang(text)
        if lang == "en":
            nen += 1
            continue
        if lang != "sv":
            fel.append(("lang-saknas", namn, 1, f"{KODER['lang-saknas']} (last: {lang!r})"))
            continue
        nsv += 1
        p = _Text()
        p.feed(text)
        p.avsluta()
        for kod, rad, bit in p.fel:
            fel.append((kod, namn, rad, f"{KODER[kod]}: {bit}"))
        for kod, rad, bit in p.bitar:
            eng, e, s = ser_engelsk_ut(bit)
            if eng:
                fel.append((kod, namn, rad, f"{KODER[kod]} (en={e}, sv={s}): {bit[:140]}"))
    if nsv == 0:
        fel.append(("inga-sidor", katalog, 0, KODER["inga-sidor"]))
    return fel, nsv, nen


# ---------------------------------------------------------------- sjalvtest

def _sida(body, head="", html='<html lang="sv">'):
    return (f'<!DOCTYPE html>\n{html}\n<head>\n<meta charset="utf-8">\n'
            '<title>Vi hjälper er med IT-ledning</title>\n'
            '<meta name="description" content="OakStride hjälper företag att styra sin IT och sina AI-agenter.">\n'
            f'{head}</head>\n<body>\n{body}\n</body>\n</html>\n')


GRUND_BODY = ('<h1>Bygg en AI-agent först</h1>\n'
              '<p>Det är svårt att veta vem som äger besluten när en agent tar över ett arbetsmoment.</p>\n'
              '<img src="x.jpg" alt="En robot som sorterar post">\n'
              '<p>Vi använder Microsoft Copilot Studio och Power Automate.</p>\n')
ENG = "The best way for you and your team to start."


def _exempel():
    # Varje exempel ar valt sa att det faller om en bestamd del av koden tas bort;
    # delen star inom hakparentes.
    s = lambda body, head="", html='<html lang="sv">': {"sv.html": _sida(GRUND_BODY + body, head, html)}
    return [
        ("engelskt stycke", s(f"<p>{ENG}</p>"), "en-text"),
        ("engelska med inbaddade taggar", s("<p>The <b>best</b> way to <i>do it</i> for your team.</p>"), "en-text"),
        ("engelsk title", {"sv.html": _sida(GRUND_BODY).replace("Vi hjälper er med IT-ledning", "We help you with the IT")}, "en-text"),
        ("engelska med 'for' [for i EN, ingen normalisering]", s("<p>Made for teams who care for details.</p>"), "en-text"),
        ("svensk text fore lang=en klistras inte ihop med engelska efter [flush i handle_data]",
         s(f'<p>Vi och du och det är <q lang="en">Q</q> {ENG}</p>'), "en-text"),
        ("lang=sv inuti lang=en kontrolleras [_svenskt_har tar narmaste lang]",
         s(f'<div lang="en"><p lang="sv">{ENG}</p></div>'), "en-text"),
        ("engelska efter ett stangt lang=en [pop i handle_endtag]",
         s(f'<p><span lang="en">Quote</span> {ENG}</p>'), "en-text"),
        ("sjalvstangt lang=en tystar inte [handle_startendtag]",
         s(f'<p><span lang="en"/> {ENG}</p>'), "en-text"),
        ("lanktext ar en egen bit [a i BLOCK]",
         s('<p>Vi och du och det är som vi och <a href="#">the best way to do it with your team</a></p>'), "en-text"),
        ("implicit stangt p med lang=en [_implicit]",
         s(f'<main><p lang="en">Quote<p>{ENG}</p></main>'), "en-text"),
        ("implicit stangt li med lang=en [_implicit]",
         s(f'<ul><li lang="en">Quote<li>{ENG}</li></ul>'), "en-text"),
        ("implicit stangd td med lang=en [IMPLICIT]",
         s(f'<table><tr><td lang="en">Quote<td>{ENG}</table>'), "en-text"),
        ("implicit stangd tr med lang=en [IMPLICIT]",
         s(f'<table><tr lang="en"><td>Quote<tr><td>{ENG}</table>'), "en-text"),
        ("implicit stangd dt med lang=en [IMPLICIT]",
         s(f'<dl><dt lang="en">Q<dd>{ENG}</dl>'), "en-text"),
        ("implicit stangd option med lang=en [IMPLICIT]",
         s(f'<select><option lang="en">Q<option>{ENG}</select>'), "en-text"),
        ("p stangs av dialog [STANGER_P]",
         s(f'<p lang="en">Q<dialog>{ENG}</dialog>'), "en-text"),
        ("html lang i kommentar fore den riktiga [_HtmlLang]",
         {"sv.html": '<!-- <html lang="en"> -->' + _sida(GRUND_BODY + f"<p>{ENG}</p>")}, "en-text"),
        ("en andra <html lang=en> andrar inte sidans sprak [_HtmlLang forsta]",
         s(f'<html lang="en"><p>{ENG}</p>'), "en-text"),
        ("engelsk alt", s('<img src="y.jpg" alt="A robot sorting the mail for you">'), "en-attr"),
        ("engelsk aria-label", s('<button aria-label="Open the menu for your account">x</button>'), "en-attr"),
        ("engelsk placeholder", s('<input placeholder="Write your name and the company you work for">'), "en-attr"),
        ("engelsk og:description", s("", '<meta property="og:description" content="We help you run your IT and your agents.">\n'), "en-meta"),
        ("engelsk twitter:title", s("", '<meta name="twitter:title" content="What we do for you and your team">\n'), "en-meta"),
        ("html utan lang", s("", "", "<html>"), "lang-saknas"),
        ("html med annat sprak", s("", "", '<html lang="de">'), "lang-saknas"),
        ("lang=en som aldrig stangs", s(f'<div lang="en"><p>{ENG}</p>'), "lang-oavslutat"),
        ("lang=en oppen vid filslut [avsluta]",
         {"sv.html": '<!DOCTYPE html><html lang="sv"><body><p>Vi är här.</p><div lang="en">Q'}, "lang-oavslutat"),
        ("lang tomt", s(f'<div lang="">{ENG}</div>'), "lang-tom"),
        ("inga svenska filer", {"en.html": _sida(f"<p>{ENG}</p>", html='<html lang="en">')}, "inga-sidor"),
    ]


def _godtas():
    s = lambda body, html='<html lang="sv">': _sida(GRUND_BODY + body, html=html)
    return [
        ("svenska med än och åt [prickarna jamfors]", s("<h3>Mer än hälften gick åt till drift</h3>")),
        ("svenska med ön, by och is", s("<h3>Is på sjön och by vid ån</h3>")),
        ("blandat med fler svenska ord [e > s]", s("<p>Vi kör Teams and the cloud, och det är vi som äger det.</p>")),
        ("kalltitel med lang=en", s('<p>Källa: <a lang="en" href="#">What CIOs use to build an agentic enterprise</a>, CIO.com.</p>')),
        ("engelska i script/style/kommentar", s('<script>// the best way to do it for you\nvar x = "and the";</script>'
                                               '<style>/* the header for the page and the menu */</style><!-- this is for the team and you -->')),
        ("engelskt block med lang=en", s('<blockquote lang="en"><p>We are the team that you can trust with your IT.</p></blockquote>')),
        ("attribut i lang=en-element [if not sv: return]", s('<img lang="en" src="z.jpg" alt="A robot sorting the mail for you">')),
        ("p med lang=en stangs av foralderns sluttagg [VALFRITT_SLUT]", s('<div><p lang="en">Quote</div>')),
        ("li med lang=en stangs av listans sluttagg [VALFRITT_SLUT]", s('<ul><li lang="en">Q</ul>')),
        ("td med lang=en stangs av tabellens sluttagg [VALFRITT_SLUT]", s('<table><tr><td lang="en">Quote</table>')),
        ("inre li stanger inte yttre li med lang=en [IMPLICIT-grans]",
         s(f'<ul><li lang="en">Q<ul><li>{ENG}</ul></ul>')),
        ("inre td stanger inte yttre td med lang=en [IMPLICIT-grans]",
         s(f'<table><tr><td lang="en">Q<table><tr><td>{ENG}</table></table>')),
        ("<html lang=en> i ett script ar inte sidans sprak [_HtmlLang]",
         s('<script>var t = "<html lang=en>";</script>')),
        ("lang-varianter: enkla citat", s("", "<html lang='sv'>")),
        ("lang-varianter: versaler och utan citat", s("", "<HTML LANG=sv-SE>")),
    ]


def _kor_i(filer):
    with tempfile.TemporaryDirectory() as d:
        for namn, text in filer.items():
            p = os.path.join(d, namn)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
        return kontrollera(d)


def sjalvtest():
    fel = []
    g, n, _ = _kor_i({"sv.html": _sida(GRUND_BODY)})
    if g or n != 1:
        fel.append(f"grunden ska ge 0 fel och 1 fil - gav {[k for k, *_ in g]}, {n} filer.")
    # Undermappar raknas: en fil i examples/x/ ska kontrolleras.
    u, un, _ = _kor_i({"sv.html": _sida(GRUND_BODY), "examples/x/index.html": _sida(f"<p>{ENG}</p>")})
    if un != 2 or not any(f == "examples/x/index.html" for _, f, _, _ in u):
        fel.append(f"undermapp: examples/x/index.html ska kontrolleras och fallas - gav {un} filer, {[(k, f) for k, f, *_ in u]}.")
    fangade = set()
    exempel = _exempel()
    for namn, filer, kod in exempel:
        koder = {k for k, *_ in _kor_i(filer)[0]}
        if kod in koder:
            fangade.add(kod)
        else:
            fel.append(f"exempel '{namn}' skulle ge {kod}, gav {sorted(koder) or 'inga fel'}.")
    godtas = _godtas()
    for namn, text in godtas:
        koder = sorted({k for k, *_ in _kor_i({"sv.html": text})[0]})
        if koder:
            fel.append(f"exempel '{namn}' skulle ge inga fel, gav {koder}.")
    for k in sorted(set(KODER) - {k for _, _, k in exempel}):
        fel.append(f"felkoden {k} saknar exempel - den ar inte bevisad.")
    print(f"sjalvtest: {len(fangade)}/{len(KODER)} feltyper fangade, {len(exempel)} trasiga exempel, "
          f"{len(godtas)} som ska godtas, undermapp {'ok' if un == 2 else 'FEL'}, grunden ren: {'ja' if not g else 'NEJ'}")
    return fel


def main():
    fel_sjalv = sjalvtest()
    for f in fel_sjalv:
        print(f"::error file=prov/prov-en-i-sv.py::sjalvtest: {f}")
    fel, nsv, nen = kontrollera(".")
    print(f"kontrollerade {nsv} svenska filer, hoppade over {nen} engelska (alla *.html, aven undermappar)")
    for kod, fil, rad, text in fel:
        print(f"::error file={fil},line={rad}::[{kod}] {text}")
    return 1 if (fel or fel_sjalv) else 0


if __name__ == "__main__":
    sys.exit(main())
