#!/usr/bin/env python3
"""BSC-Kit · satz.py

Hilfsbibliothek des Kits: Markup und Typografie (md, typo, Hochzahlen, Silbentrennung), KaTeX, Palette und Farben,
Grafiken (Kurve, Organigramm, T-Konto, Zeitleiste, freies SVG, Rasterbild mit Nachweis), Tabellen, Zitierformen und
Quellenverzeichnis, Kontaktabzug, PDF-Prüfungen. Genutzt von skript.py (Tabula und Atlas im Buchsatz), glossar.py,
grossband.py und anki.py. BSC-Kit: ohne Wissenslandkarte und Exam; die Seitenmontage des Prüfungsbogens ist entfallen.
"""
import datetime as dt
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
from validate import ABBILDUNG, baum_struktur, bild_bytes  # noqa: E402
import rechenprobe  # noqa: E402

VERSION = (Path(__file__).resolve().parent / "VERSION").read_text(encoding="utf-8").strip()

# BSC-Kit: Werke sind anonyme Gruppenwerke. Kein Name, kein Urhebervermerk, kein Autor in den Metadaten, in keiner Ausgabe
# (Lernskript, Großband, Glossarium, Karte, Exam, Anki, Grafiken). URHEBER_MUSTER erkennt einen Vermerk der Form „(c) Vorname
# Nachname“ oder „© …“; die Prüfungen der Renderer melden ihn als Fehler.
URHEBER_NAME = ""
URHEBER_VERMERK = ""
_OHNE_URHEBER = True
URHEBER_MUSTER = re.compile(r"(?:©|\(c\))\s*[A-ZÄÖÜ][a-zäöüß]+\s+[A-ZÄÖÜ][a-zäöüß]+")


def anonym_verletzt(text):
    """Wahr, wenn ein Text einen Urhebervermerk mit Namen trägt."""
    return bool(URHEBER_MUSTER.search(text or ""))


# ── Großband (4.0.1) ──────────────────────────────────────────────────────
# Ein Großband vereinigt mehrere Terrae als Bände. Kapitel- und Abschnittscodes tragen die Bandziffer voran (3B, 3B2); angezeigt
# wird im eigenen Band der Code wie in der Einzelterra (B2), außerhalb mit römischer Bandziffer (III B2).
CODE = r"[1-9]?[A-GL][1-9][0-9]?"
ROEM = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX"]
BAND = None  # Band, dessen Inhalt gerade gesetzt wird (skript.dokument); None: Titelei, Repetitorium des Großbands, Anhang
BAENDE = {}  # Bandcode → Eintrag aus meta.baende (grossband_setzen)


def grossband_setzen(werk):
    global BAENDE, BAND
    BAENDE = {b["code"]: b for b in (((werk or {}).get("meta") or {}).get("baende") or [])}
    BAND = None


def band_von(code):
    """Bandziffer eines Codes im Großband (3B2 → 3), sonst None."""
    return code[0] if code[:1].isdigit() else None


def anzeige(code, voll=False):
    """Anzeigeform eines Kapitel- oder Abschnittscodes: im eigenen Band ohne Bandziffer, sonst mit römischer (III B2)."""
    b = band_von(code)
    if not b:
        return code
    if b == BAND and not voll:
        return code[1:]
    return f"{ROEM[int(b)]}{NBSP}{code[1:]}"


_PAL_GRUND = None


def palette_setzen(werk):
    """4.0.1: meta.palette ergänzt oder ersetzt Farben der Provinzpalette für dieses Werk ({Name: {dunkel, hell}}), etwa
    eigene Bandfarben eines Großbands oder gedämpfte Rollenfarben. Jedes Werk beginnt wieder bei der Palette des Kits."""
    import diagramm
    global _PAL_GRUND
    if _PAL_GRUND is None:
        _PAL_GRUND = (dict(PALETTE), dict(diagramm.FARBEN))
    PALETTE.clear()
    PALETTE.update(_PAL_GRUND[0])
    diagramm.FARBEN.clear()
    diagramm.FARBEN.update(_PAL_GRUND[1])
    kap = [k["code"] for k in (werk or {}).get("kapitel", []) if k["code"] != "L"]
    KFARBE.clear()
    KFARBE.update({c: provinzfarbe(i, len(kap)) for i, c in enumerate(kap)})
    for n, f in ((((werk or {}).get("meta") or {}).get("palette")) or {}).items():
        PALETTE[n] = (f["dunkel"], f["hell"])
        diagramm.FARBEN[n] = (f["dunkel"], diagramm._mische(f["dunkel"], f["hell"], 0.62), f["hell"])


KFARBE = {}  # BSC-Kit: Kapitel → Verlaufsfarbe nach Position (palette_setzen)


def kontrast_weiss(farbe):
    """Kontrastverhältnis einer Hexfarbe zu weißer Schrift (WCAG)."""
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = [lin(int(farbe[i:i + 2], 16)) for i in (1, 3, 5)]
    return 1.05 / (0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05)


# BSC-Kit: Gattungsname der Einzelwerke (im Terra-Kit „Terra“); Großband heißt Atlas, das Glossar Glossarium
GATTUNG, GATTUNG_PL = "Tabula", "Tabulae"


def urheber_setzen(werk):
    """BSC-Kit: immer anonym; meta.urheber und meta.ohne_urheber bleiben ohne Wirkung (validate.py meldet urheber als Fehler)."""
    global _OHNE_URHEBER
    _OHNE_URHEBER = True


def vermerk():
    return "" if _OHNE_URHEBER else URHEBER_VERMERK


def autor():
    return "" if _OHNE_URHEBER else URHEBER_NAME
NM = KIT / "node_modules"
MONATE = ["Jänner", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
          "September", "Oktober", "November", "Dezember"]
# BSC-Kit: Farbwelt des Atlas Transcripti. Provinzen und Bände laufen als Verlauf von RAL 6009 Tannengrün (dunkel) zu
# RAL 6001 Smaragdgrün (hell), gleichmäßig im OKLCH-Raum; Repetitorium (tinte) und Umschlag in RAL 6005 Moosgrün.
# Rollen der Diagramme gedämpft und ohne Braun. Hex-Werte sind Bildschirmnäherungen der RAL-Töne.
PALETTE = {
    "verlauf1": ("#213529", "#E4F3E9"),  # RAL 6009 Tannengrün
    "verlauf2": ("#223D2C", "#E4F3E9"),
    "verlauf3": ("#23452F", "#E5F3E9"),
    "verlauf4": ("#234D32", "#E5F3E8"),
    "verlauf5": ("#245535", "#E5F3E8"),
    "verlauf6": ("#255D37", "#E5F3E8"),
    "verlauf7": ("#266539", "#E5F3E8"),
    "verlauf8": ("#266D3B", "#E6F3E8"),  # RAL 6001 Smaragdgrün
    "indigo": ("#405D7B", "#E6F0FA"),
    "petrol": ("#2C6565", "#E1F3F2"),
    "bronze": ("#866F2C", "#F3EEE1"),
    "terrakotta": ("#944B42", "#FAEAE8"),
    "wein": ("#724751", "#FAEAED"),
    "pflaume": ("#5C5270", "#F0ECF9"),
    "jade": ("#3D7055", "#E5F2EA"),
    "moos": ("#0E4438", "#E2EEE9"),  # RAL 6005 Moosgrün
    "tinte": ("#0E4438", "#E2EEE9"),  # RAL 6005 Moosgrün
    "grau": ("#6E7873", "#EEF1EF"),
}
FOLGE = [f"verlauf{i}" for i in range(1, 9)]


def provinzfarbe(i, n):
    """Farbe der i-ten von n Provinzen (oder Bänden): gleichmäßig über den Verlauf verteilt, die erste am dunkelsten."""
    return f"verlauf{1 + round(i * 7 / max(n - 1, 1))}"


ALT = {"blau": "indigo", "gruen": "moos", "ocker": "bronze", "rot": "wein", "violett": "pflaume", "braun": "terrakotta", "grau": "tinte"}


def farben_zuweisen(werk):
    """Provinzfarbe nach Position als Grünverlauf (BSC-Kit), L = tinte; explizite Angabe gewinnt, alte Namen werden übersetzt."""
    i = 0
    n = sum(1 for p in werk["provinzen"] if p["code"] != "L")
    for p in werk["provinzen"]:
        f = p.get("farbe")
        if f:
            p["farbe"] = ALT.get(f, f)
        elif p["code"] == "L":
            p["farbe"] = "tinte"
        else:
            p["farbe"] = provinzfarbe(i, n)
        if p["code"] != "L":
            i += 1
    return werk


def palette_css():
    return "\n".join(f".farbe-{n} {{ --p: {a}; --p-hell: {b}; }}" for n, (a, b) in PALETTE.items())


RELEVANZ = {"kern": ("★", "Kernstoff"), "vertiefung": ("◆", "Vertiefung"), "auslassbar": ("○", "auslassbar")}
LABEL = {"merke": "Merke", "feinheit": "Feinheit", "klausurfalle": "Cave: Klausurfalle",
         "austriacum": "Austriacum", "aktualisierung": "Aktualisierung", "luecke": "Lücke"}

try:
    import pyphen
    _HYPH = pyphen.Pyphen(lang="de_AT")
except Exception:  # Silbentrennung ist Komfort, kein Muss
    _HYPH = None


# ── Text: Typografie, Trennung, Auszeichnung ──────────────────────────────
NBSP, SCHMAL = "\u00a0", "\u202f"
SEITENVERWEIS = False  # wird nur beim Setzen des Buchs eingeschaltet (Anki bleibt ohne Seitenzahl)
SEITEN = {}  # 4.0.1: Anker → Seite aus dem vorigen Satzlauf; Verweise tragen die Seitenzahl dann als Text (vw_attr)


def vw_attr(ziel_id):
    """4.0.1: data-s mit der Seite des Ziels, sobald ein voriger Lauf sie kennt. Paged.js setzt target-counter erst nach dem
    Umbruch der Seite ein; im Großband („→ VIII B6, S 293“) verbreitert das die Verweisspalte, die Zeilen werden höher und die
    letzte Tabellenzeile einer Seite fiel aus dem Satzspiegel. Mit der Seitenzahl als Text steht die Breite schon beim Umbruch fest."""
    n = SEITEN.get(ziel_id)
    return f' data-s="{n}"' if n else ""
ATMEN = False  # 3.6: nur im Lernskript; Kurven tragen Fassungen mit geringerer Plothöhe für den Umbruch
KURVEN_STUFEN = (1.0, 0.9, 0.8)  # Anteil der Grafikhöhe; die Schrift bleibt unverändert
KURVEN_GROSS = (1.15,)  # 3.7: größere Fassung, nur wenn auf der Seite Platz bleibt (Abbildungen atmen nach oben)
GERUEST = {"Einordnung", "Motivation", "Ziel", "Ziele", "Zweck", "Merkmal", "Merkmale", "Beispiel", "Beispiele", "Folge", "Folgen",
           "Inhalt", "Kritik", "Vorteil", "Vorteile", "Nachteil", "Nachteile", "Grundsatz", "Ausnahme", "Abgrenzung", "Voraussetzung",
           "Voraussetzungen", "Rechtsfolge", "Bedeutung", "Hintergrund", "Ursache", "Wirkung", "Ergebnis", "Idee", "Problem", "Lösung",
           "Ablauf", "Aufbau", "Funktion", "Aufgabe", "Anwendung", "Umsetzung", "Methode", "Ansatz", "Kern", "Fazit"}
# 3.7: Gerüstwörter am Stichpunktanfang („**Ziel:**“) tragen keine Fachbedeutung; sie werden leise gesetzt,
# damit Fett allein den Fachbegriffen bleibt.
UMBRUCH = "global"  # 3.6: global (Standard) oder gierig (Verfahren bis 3.5, zur Fehlersuche)
ABB_NR = {}  # id(Baustein) → (Abbildungsnummer, Baustein); füllt abbildungen(), liest schema_html()
ABB_ART = {"kurve": "Diagramm", "fluss": "Ablaufschema", "svg": "Grafik", "baum": "Organigramm", "bild": "Bild"}


def typo(s):
    s = re.sub(r"(§§?) (?=\d)", lambda m: m.group(1) + NBSP, s)
    s = re.sub(r"\b(Art|Abs|Z|Nr|lit|Rz|S|Gl\.) (?=[\d(])", lambda m: m.group(1) + NBSP, s)
    s = re.sub(r"\blit (?=[a-z]\b)", "lit" + NBSP, s)
    for a, b in (("z. B.", "z.\u202fB."), ("d. h.", "d.\u202fh."), ("u. a.", "u.\u202fa."), ("p. a.", "p.\u202fa."), ("o. Ä.", "o.\u202fÄ.")):
        s = s.replace(a, b)
    s = re.sub(r"(\d) (%|€|Prozentpunkte|Jahre|Jahren|mm|pt)\b", lambda m: m.group(1) + NBSP + m.group(2), s)
    s = re.sub(r"(\d) (%|€)", lambda m: m.group(1) + NBSP + m.group(2), s)
    s = re.sub(r"(\d[a-z]?) (?=[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]*-?[A-ZÄÖÜ])", lambda m: m.group(1) + NBSP, s)
    s = s.replace("...", "…")
    return s


def trenne(s):
    if not _HYPH:
        return s
    return re.sub(r"(?<![&#\w])([A-Za-zÄÖÜäöüß]{9,})", lambda m: _HYPH.inserted(m.group(1), hyphen="\u00ad"), s)


HOCH = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
RE_HOCH = re.compile("[⁰¹²³⁴⁵⁶⁷⁸⁹]+")


def hochzahlen(h):
    """Hochgestellte Unicode-Ziffern (etwa Auflagen „ABGB⁴“) als echte Hochstellung: einheitliche Größe, in jeder Schrift vorhanden."""
    return RE_HOCH.sub(lambda m: f'<sup class="hz">{m.group(0).translate(HOCH)}</sup>', h)


def md(text, latein=False, ziele=None):
    """Inline-Auszeichnung → HTML, mit echter Hochstellung von Hochzahlen."""
    return hochzahlen(_md(text, latein=latein, ziele=ziele))


def _md(text, latein=False, ziele=None):
    """Inline-Auszeichnung → HTML. ziele: Menge gültiger Kachelcodes für Links."""
    s = html.escape(text, quote=False)
    s = typo(s)
    if not latein:
        s = trenne(s)

    def verweis(m):
        fremd, ziel = m.group(1), m.group(2)
        if fremd:
            return f'<span class="vw-ext">{fremd}{NBSP}{ziel}</span>'
        if SEITENVERWEIS:  # nur im Lernskript: Seitenzahl wird nach der Montage eingesetzt (Platzhalter hält die Breite)
            return (f'<a class="vw" href="#k-{ziel}">{anzeige(ziel)}</a><span class="vs">,{NBSP}S{NBSP}'
                    f'<a href="#k-{ziel}" data-ziel="k-{ziel}">00</a></span>')
        return f'<a class="vw" href="#k-{ziel}"{vw_attr("k-" + ziel)}>{anzeige(ziel)}</a>'
    s = re.sub(r"\[\[(?:([A-Z]{2,5}):)?(" + CODE + r")\]\]", verweis, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"==(.+?)==", r"\1", s)  # Textmarker entfällt (Entscheidung Oktober 2026)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    return s


def esc(s):
    return html.escape(s, quote=True)


def zahl(x, nachkomma=2):
    t = f"{x:,.{nachkomma}f}"
    return t.replace(",", "§").replace(".", ",").replace("§", ".")


# ── Formeln (KaTeX, serverseitig) ─────────────────────────────────────────
def katex_alle(werk, output="html"):
    """Alle Formeln eines Werks (beliebige Gliederung: Kacheln 3.x oder Abschnitte 4.0) vorab mit KaTeX setzen."""
    liste = []

    def gang(o):
        if isinstance(o, dict):
            if o.get("typ") == "formel" and o.get("tex"):
                liste.append([o["tex"], True])
                for v in o.get("variablen", []):
                    liste.append([v["symbol"], False])
            if o.get("typ") == "rechenweg":
                for st in o.get("schritte", []):
                    if st.get("tex"):
                        liste.append(["\\displaystyle " + st["tex"], False])
            for v in o.values():
                gang(v)
        elif isinstance(o, list):
            for v in o:
                gang(v)
    gang(werk)
    if not liste:
        return {}
    js = r"""
const k = require(process.argv[1]); const fs = require('fs');
const l = JSON.parse(fs.readFileSync(0, 'utf8')); const aus = {};
for (const [t, d] of l) aus[(d ? 'D:' : 'I:') + t] = k.renderToString(t, {displayMode: d, throwOnError: true, output: process.argv[2]});
console.log(JSON.stringify(aus));"""
    r = subprocess.run(["node", "-e", js, str(NM / "katex"), output], input=json.dumps(liste),
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        sys.exit("KaTeX-Fehler: " + r.stderr[:400])
    return json.loads(r.stdout)


# ── Diagramme ─────────────────────────────────────────────────────────────
def svg_wz(W, H):
    """Wasserzeichen in jeder vom Kit erzeugten Grafik, unten rechts, dezent (bleibt auch beim Kopieren der Grafik erhalten)."""
    if _OHNE_URHEBER:
        return ""
    return f'<text class="t-wz" x="{W - 3}" y="{H - 3}" text-anchor="end">{URHEBER_VERMERK}</text>'


def schoene_schritte(lo, hi, n=5):
    span = (hi - lo) or 1
    roh = span / n
    p = 10 ** math.floor(math.log10(roh))
    for f in (1, 2, 2.5, 5, 10):
        if roh <= f * p:
            return f * p
    return 10 * p


def svg_kurve(b, hf=1.0):
    """hf (3.6): Anteil der Grafikhöhe. Die Breite und damit die Schriftgröße bleiben gleich; nur die
    Plotfläche wird niedriger. So kann der Umbruch eine Kurve verkleinern, ohne die Lesbarkeit zu mindern."""
    W, H, L, R, T, U = 600, round(300 * hf), 66, 18, 22, 46
    pw, ph = W - L - R, H - T - U
    xs = [pt[0] for r in b["reihen"] for pt in r["punkte"]]
    ys = [pt[1] for r in b["reihen"] for pt in r["punkte"]] + [mk["y"] for mk in b.get("markierungen", [])]
    x0, x1 = min(xs), max(xs)
    ymin, ymax = min(0, min(ys)), max(0, max(ys))
    sy = schoene_schritte(ymin, ymax)
    y0, y1 = math.floor(ymin / sy) * sy, math.ceil(ymax * 1.04 / sy) * sy
    sx = schoene_schritte(x0, x1, 10) if x1 - x0 > 12 else 1
    X = lambda v: L + (v - x0) / ((x1 - x0) or 1) * pw
    Y = lambda v: T + ph - (v - y0) / ((y1 - y0) or 1) * ph
    nk = 0 if sy >= 1 else 2
    o = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">']
    v = y0
    while v <= y1 + 1e-9:
        o.append(f'<line class="t-gitter" x1="{L}" x2="{L+pw}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/>')
        o.append(f'<text class="t-klein" x="{L-6}" y="{Y(v)+3.5:.1f}" text-anchor="end">{zahl(v, nk)}</text>')
        v += sy
    v = x0
    while v <= x1 + 1e-9:
        o.append(f'<line class="t-achse" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T+ph}" y2="{T+ph+4}"/>')
        o.append(f'<text class="t-klein" x="{X(v):.1f}" y="{T+ph+15}" text-anchor="middle">{zahl(v, 0)}</text>')
        v += sx
    o.append(f'<line class="t-achse" x1="{L}" x2="{L+pw}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>')
    o.append(f'<line class="t-achse" x1="{L}" x2="{L}" y1="{T}" y2="{T+ph}"/>')
    for i, r in enumerate(b["reihen"]):
        pts = " ".join(f"{X(a):.1f},{Y(c):.1f}" for a, c in r["punkte"])
        o.append(f'<polyline class="t-reihe{i%4}" points="{pts}"/>')
        for a, c in r["punkte"]:
            o.append(f'<circle class="t-punkt{i%4}" cx="{X(a):.1f}" cy="{Y(c):.1f}" r="2.1"/>')
    for mk in b.get("markierungen", []):  # 3.5: Gleichgewicht, Rechenbeispiel …
        mx, my = X(mk["x"]), Y(mk["y"])
        o.append(f'<path class="t-mark" d="M{L},{my:.1f} H{mx:.1f} V{T+ph}"/>')
        o.append(f'<circle class="t-markpunkt" cx="{mx:.1f}" cy="{my:.1f}" r="4.2"/>')
        rechts = mx < L + pw * 0.62
        o.append(f'<text class="t-marktext" x="{mx + (8 if rechts else -8):.1f}" y="{my - 7:.1f}" text-anchor="{"start" if rechts else "end"}">{esc(mk["text"])}</text>')
    lx, ly = L + pw - 150, T + 8
    o.append(f'<rect x="{lx-8}" y="{ly-10}" width="158" height="{14*len(b["reihen"])+8}" fill="var(--kachel)" stroke="var(--linie)" stroke-width="0.6"/>')
    for i, r in enumerate(b["reihen"]):
        yy = ly + 14 * i
        o.append(f'<line class="t-reihe{i%4}" x1="{lx}" x2="{lx+26}" y1="{yy}" y2="{yy}"/>')
        o.append(f'<text class="t-klein" x="{lx+32}" y="{yy+3.5}">{esc(r["name"])}</text>')
    ex = lambda a: esc(a["label"]) + (f' ({esc(a["einheit"])})' if a.get("einheit") else "")
    o.append(f'<text class="t-text" x="{L+pw/2:.0f}" y="{H-8}" text-anchor="middle">{ex(b["x"])}</text>')
    o.append(f'<text class="t-text" transform="translate(15 {T+ph/2:.0f}) rotate(-90)" text-anchor="middle">{ex(b["y"])}</text>')
    o.append(svg_wz(W, H))
    o.append("</svg>")
    return "".join(o).replace('fill="var(--kachel)" stroke="var(--linie)"', 'class="t-flaeche"')


def umbrechen(text, n=26):
    zeilen, z = [], ""
    for w in typo(text).split(" "):
        if z and len(z) + 1 + len(w) > n:
            zeilen.append(z)
            z = w
        else:
            z = (z + " " + w).strip()
    if z:
        zeilen.append(z)
    return zeilen


try:
    _SVG_HYPH = pyphen.Pyphen(lang="de_AT")  # eigene Instanz: die Karte schaltet _HYPH ab, Grafiken brauchen Trennung trotzdem
except Exception:
    _SVG_HYPH = None


def umbrechen_svg(text, n=26):
    """Zeilenumbruch für Kästen in Grafiken: an Leerzeichen, sonst am Bindestrich, sonst nach Silben
    (österreichisches Wörterbuch); kein Wort ragt aus dem Kasten. Eine Zeile hält höchstens n Zeichen."""
    stuecke = []  # (Text, Anschluss an das vorige Stück: " " Leerzeichen, "" Bindestrich, "~" eingefügter Trennstrich)
    for w in typo(text).split(" "):
        teile = w.split("-")
        for j, teil in enumerate(teile):
            s = teil + ("-" if j < len(teile) - 1 else "")
            anschluss = " " if j == 0 else ""
            if len(s) <= n or not _SVG_HYPH:
                stuecke.append((s, anschluss))
                continue
            rest, erst = s, True
            while len(rest) > n:
                stellen = [i for i in _SVG_HYPH.positions(rest) if i <= n - 1]
                gut = [i for i in stellen if sum(c.isalpha() for c in rest[i:]) >= 4]  # kein Rest wie „-en“
                i = max(gut or stellen) if stellen else n - 1
                stuecke.append((rest[:i] + "-", anschluss if erst else "~"))
                rest, erst = rest[i:], False
            stuecke.append((rest, anschluss if erst else "~"))
    zeilen, z = [], ""
    for s, anschluss in stuecke:
        if not z:
            z = s
            continue
        kand = z + " " + s if anschluss == " " else (z + s if anschluss == "" else z[:-1] + s)
        if len(kand) <= n:
            z = kand
        else:
            zeilen.append(z)
            z = s
    if z:
        zeilen.append(z)
    return zeilen


def svg_fluss(b):
    W, CW, BW = 600, 150, 136
    kn = {k["id"]: dict(k, zeilen=umbrechen(k["text"])) for k in b["knoten"]}
    zeilen_max = max(len(k["zeilen"]) for k in kn.values())
    bh = 14 * zeilen_max + 12
    RH = bh + 34
    rows = max(k["zeile"] for k in kn.values())
    H = rows * RH - 34 + 12 + 10  # 3.5: Zeile für das Wasserzeichen
    cx = lambda k: (k["spalte"] - 0.5) * CW
    top = lambda k: 6 + (k["zeile"] - 1) * RH
    o = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img">',
         '<defs><marker id="pf" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
         '<path class="pfeil" d="M0,0 L10,5 L0,10 z"/></marker></defs>']
    for e in b["kanten"]:
        a, z = kn[e["von"]], kn[e["nach"]]
        sx, sy, tx, ty = cx(a), top(a) + bh, cx(z), top(z)
        if abs(sx - tx) < 1:
            d = f"M{sx:.0f},{sy} V{ty-1}"
        else:
            my = sy + 16
            d = f"M{sx:.0f},{sy} V{my} H{tx:.0f} V{ty-1}"
        o.append(f'<path class="kante" d="{d}" marker-end="url(#pf)"/>')
        if e.get("label"):
            lx, ly = (sx + 5, sy + 12) if abs(sx - tx) < 1 else (tx + 5, ty - 6)
            o.append(f'<text class="t-label" x="{lx:.0f}" y="{ly:.0f}">{esc(e["label"])}</text>')
    for k in kn.values():
        x, y = cx(k) - BW / 2, top(k)
        o.append(f'<g class="n-{k["art"]}"><rect x="{x:.0f}" y="{y}" width="{BW}" height="{bh}" rx="{8 if k["art"]=="start" else 3}"/>')
        n = len(k["zeilen"])
        y0 = y + bh / 2 - (n - 1) * 7 + 4
        for i, z in enumerate(k["zeilen"]):
            o.append(f'<text class="t-text" x="{cx(k):.0f}" y="{y0+14*i:.1f}" text-anchor="middle">{esc(z).replace(NBSP, "&#160;")}</text>')
        o.append("</g>")
    o.append(svg_wz(W, H))
    o.append("</svg>")
    return "".join(o)


def svg_baum(b):
    """Organigramm (3.5): Layout vollständig berechnet. Blätter in Lesereihenfolge, Eltern mittig über
    bzw. vor ihren Kindern; rechtwinklige Verbinder ohne Pfeil. Richtung „unten“ (Wurzel oben) oder
    „rechts“ (Wurzel links, für breite Bäume)."""
    kinder, wurzeln, ebene, blaetter, richtung = baum_struktur(b)
    kn = {k["id"]: k for k in b["knoten"]}
    pos, reihe = {}, []

    def dfs(i):
        if not kinder[i]:
            pos[i] = len(reihe)
            reihe.append(i)
        else:
            for c in kinder[i]:
                dfs(c)
            pos[i] = (pos[kinder[i][0]] + pos[kinder[i][-1]]) / 2
    dfs(wurzeln[0])
    n, tiefe, W = len(reihe), max(ebene.values()), 600
    o = []
    if richtung == "unten":
        slot = W / n
        BW = min(156, slot - 14)
        zeilen = {i: umbrechen_svg(k["text"], max(9, int(BW / 6.3))) for i, k in kn.items()}
        BH = 14 * max(len(z) for z in zeilen.values()) + 12
        GAP = 44 if any(k.get("label") for k in kn.values()) else 32
        cx = lambda i: (pos[i] + 0.5) * slot
        top = lambda i: 6 + (ebene[i] - 1) * (BH + GAP)
        H = 6 + tiefe * BH + (tiefe - 1) * GAP + 6 + 10
        for i, k in kn.items():
            if k.get("eltern") in kn:
                e = k["eltern"]
                my = top(e) + BH + (GAP / 2 if GAP == 32 else 14)
                o.append(f'<path class="b-kante" d="M{cx(e):.1f},{top(e) + BH} V{my:.1f} H{cx(i):.1f} V{top(i)}"/>')
                if k.get("label"):
                    o.append(f'<text class="t-label b-label" x="{cx(i) + 4:.1f}" y="{top(i) - 6:.1f}">{esc(k["label"])}</text>')
        box = lambda i: (cx(i) - BW / 2, top(i), BW, BH)
    else:
        CW = W / tiefe
        GAPX = 30
        BW = CW - GAPX
        zeilen = {}
        for i, k in kn.items():
            z = umbrechen_svg(k["text"], max(9, int(BW / 6.3)))
            zeilen[i] = ([("label", k["label"])] if k.get("label") else []) + [("text", s) for s in z]
        BH = 14 * max(len(z) for z in zeilen.values()) + 10
        RH = BH + 10
        cy = lambda i: 6 + (pos[i] + 0.5) * RH
        left = lambda i: (ebene[i] - 1) * CW
        H = 6 + n * RH + 6 + 10
        for i, k in kn.items():
            if k.get("eltern") in kn:
                e = k["eltern"]
                mx = left(e) + BW + GAPX / 2
                o.append(f'<path class="b-kante" d="M{left(e) + BW:.1f},{cy(e):.1f} H{mx:.1f} V{cy(i):.1f} H{left(i):.1f}"/>')
        box = lambda i: (left(i), cy(i) - BH / 2, BW, BH)
    for i, k in kn.items():
        x, y, w, h = box(i)
        art = k.get("art", "normal")
        o.append(f'<g class="b-{art}"><rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3"/>')
        z = zeilen[i]
        z = z if richtung == "rechts" else [("text", s) for s in z]
        y0 = y + h / 2 - (len(z) - 1) * 7 + 4
        for j, (sorte, s) in enumerate(z):
            klasse = "t-label" if sorte == "label" else "t-text"
            o.append(f'<text class="{klasse}" x="{x + w / 2:.1f}" y="{y0 + 14 * j:.1f}" text-anchor="middle">{esc(s).replace(NBSP, "&#160;")}</text>')
        o.append("</g>")
    return (f'<svg viewBox="0 0 {W} {H:.0f}" xmlns="http://www.w3.org/2000/svg" role="img">' + "".join(o)
            + svg_wz(W, H) + "</svg>")


def baum_klartext(b):
    """Gliederung des Baums als verschachtelte Liste (Alternativtext, Anki-Rückseite)."""
    kinder, wurzeln, _, _, _ = baum_struktur(b)
    kn = {k["id"]: k for k in b["knoten"]}

    def li(i):
        k = kn[i]
        lbl = f'<small>{esc(k["label"])}:</small> ' if k.get("label") else ""
        sub = "<ul>" + "".join(li(c) for c in kinder[i]) + "</ul>" if kinder[i] else ""
        return f"<li>{lbl}{md(k['text'])}{sub}</li>"
    return "<ul>" + li(wurzeln[0]) + "</ul>"


def bild_masse(b):
    from PIL import Image
    import io
    roh, _, _ = bild_bytes(b)
    if roh is None:
        return None
    return Image.open(io.BytesIO(roh)).size


def bildnachweis(b):
    teile = ([f'Urheber: {md(b["urheber"])}'] if b.get("urheber") else []) + [f'Quelle: {md(b["quelle"])}', f'Lizenz: {md(b["lizenz"])}']
    return " · ".join(teile)


def bild_html(b):
    br = b.get("breite", 100)
    masse = bild_masse(b) if b.get("daten") else None
    wh = f' width="{masse[0]}" height="{masse[1]}"' if masse else ""
    src = b.get("daten") or b.get("datei", "")
    return (f'<div class="fig skalierbar bild" data-breite="{br}"><img src="{src}"{wh} alt="{esc(b["beschreibung"])}" '
            f'style="width:{br}%"></div><div class="bildnachweis">{bildnachweis(b)}</div>')


# ── Bausteine ─────────────────────────────────────────────────────────────
def ungetrennt(h):
    """3.7: Wörter mit Bindestrich in Begriffszellen zusammenhalten (keine Zeile endet mit „IT-“)."""
    teile = re.split(r"(<[^>]+>)", h)
    return "".join(t if t.startswith("<") else re.sub(r"([\w\u00ad]+(?:-[\w\u00ad]+)+)", r'<span class="nb">\1</span>', t) for t in teile)


def tabelle(kopf, zeilen, klasse="t", lat_spalten=(), teilbar=True, rollen=None, aussage=None, kopfrollen=None, zeilenrollen=None):
    """rollen (3.7): je Spalte begriff, text, stichworte, zahl oder dimension; setzt Klassen an th und td.
    kopfrollen: abweichende Rollen der Kopfzeile (gestürzter Vergleich: Begriffe stehen im Kopf)."""
    cls = f"{klasse}{' teilbar' if teilbar else ''}"
    def zelle(tag, i, c, kopfzeile=False, zeile=0):
        quelle = kopfrollen if (kopfzeile and kopfrollen) else rollen
        r = quelle[i] if quelle and i < len(quelle) else ""
        if zeilenrollen and not kopfzeile and i >= 1 and zeile < len(zeilenrollen):
            r = zeilenrollen[zeile]  # gestürzter Vergleich: die Rolle gehört zur Zeile (frühere Spalte)
        lat = i in lat_spalten
        kl = " ".join(x for x in (r, "lat" if lat else "") if x)
        attr = f' class="{kl}"' if kl else ""
        if not kopfzeile and rollen and r != "begriff" and i < len(kopf) and i >= 1:
            attr += f' data-label="{esc(_klartext(kopf[i]))}"'
        inhalt = md(c, latein=lat or kopfzeile)
        if r == "begriff":
            inhalt = ungetrennt(inhalt)
        return f"<{tag}{attr}>{inhalt}</{tag}>"
    o = [f'<table class="{cls}"><thead><tr>' + "".join(zelle("th", i, h, True) for i, h in enumerate(kopf)) + "</tr></thead><tbody>"]
    for j, z in enumerate(zeilen):
        o.append("<tr>" + "".join(zelle("td", i, c, zeile=j) for i, c in enumerate(z)) + "</tr>")
    o.append("</tbody></table>")
    if aussage:
        o.append(f'<p class="t-aussage nach-tabelle"><span class="lbl">Aussage</span>{md(aussage)}</p>')
    return "".join(o)


def schema_html(b):
    v = b["variante"]
    eintrag = ABB_NR.get(id(b))
    nr = eintrag[0] if eintrag and eintrag[1] is b else None  # Identität prüfen: id() allein kann wiederverwendet werden
    abb = f'<span class="abb" id="a-{nr}">Abb{NBSP}{nr}</span>' if nr else ""
    titel = f'<div class="schema-titel">{abb}{md(b["titel"], latein=True)}</div>'
    if v == "tabelle":
        lat = tuple(i for i, h in enumerate(b["kopf"]) if h.lower() in ("terminus", "latinum", "begriff"))
        art = b.get("art", "tabelle")
        rollen = list(b.get("spalten") or (["begriff"] + ["text"] * (len(b["kopf"]) - 1)))
        if art == "vergleich" and len(b["zeilen"]) <= 4:
            # 3.7: gestürzt; die Begriffe werden Spalten, die Vergleichsdimensionen Zeilen
            kopf = [b["kopf"][0]] + [z[0] for z in b["zeilen"]]
            zeilen = [[b["kopf"][j]] + [z[j] for z in b["zeilen"]] for j in range(1, len(b["kopf"]))]
            r_neu = ["dimension"] + ["text"] * len(b["zeilen"])
            zr = [r if r != "begriff" else "text" for r in rollen[1:]]
            return titel + tabelle(kopf, zeilen, klasse="t vergleich gestuerzt", rollen=r_neu, aussage=b.get("aussage"),
                                   kopfrollen=["ecke"] + ["begriff"] * len(b["zeilen"]), zeilenrollen=zr)
        klasse = "t uebersicht" if art == "uebersicht" else ("t vergleich" if art == "vergleich" else "t")
        return titel + tabelle(b["kopf"], b["zeilen"], klasse=klasse, lat_spalten=lat, rollen=rollen, aussage=b.get("aussage"))
    if v == "abgrenzung":
        zeilen = [[k["kriterium"], k["links"], k["rechts"]] for k in b["kriterien"]]
        return titel + tabelle(["Kriterium", b["links"], b["rechts"]], zeilen, klasse="t abgr")
    if v == "zeitleiste":
        o = ['<table class="t zeit teilbar"><thead style="display:none"><tr><th></th><th></th></tr></thead><tbody>']
        for e in b["ereignisse"]:
            o.append(f'<tr><td class="d">{esc(e["datum"])}</td><td class="e">{md(e["text"])}</td></tr>')
        return titel + "".join(o) + "</tbody></table>"
    if v == "tkonto":
        o = ['<div class="tkonten">']
        for k in b["konten"]:
            n = max(len(k["soll"]), len(k["haben"]), 1)
            zeilen = []
            for i in range(n):
                s = k["soll"][i] if i < len(k["soll"]) else None
                h = k["haben"][i] if i < len(k["haben"]) else None
                f = lambda e: (f'<td class="tx">{md(e["text"])}</td><td class="b">{zahl(e["betrag"])}</td>' if e
                               else '<td class="tx"></td><td class="b"></td>')
                zeilen.append(f"<tr>{f(s)}{f(h).replace('class=\"tx\"', 'class=\"tx h\"', 1)}</tr>")
            ss = sum(e["betrag"] for e in k["soll"]); sh = sum(e["betrag"] for e in k["haben"])
            sz = lambda v: f'<td class="b s">{zahl(v)}</td>' if v else '<td class="b"></td>'
            summe = f'<tr class="sum"><td class="tx"></td>{sz(ss)}<td class="tx h"></td>{sz(sh)}</tr>'
            o.append(f'<table class="tk"><caption>{md(k["name"], latein=True)}</caption><thead><tr><th colspan="2">Soll</th><th colspan="2" class="h">Haben</th></tr></thead><tbody>{"".join(zeilen)}{summe}</tbody></table>')
        o.append("</div>")
        if b.get("buchungssatz"):
            o.append(f'<div class="buchungssatz"><b>Buchungssatz</b>{md(b["buchungssatz"])}</div>')
        return titel + "".join(o)
    da = f' data-abb="{nr}"' if nr else ""
    if v == "kurve":
        alt = "; ".join(f'{r["name"]}: ' + ", ".join(f"{zahl(a, 0)} → {zahl(c)}" for a, c in r["punkte"]) for r in b["reihen"])
        if ATMEN:  # 3.6: alle Stufen mitliefern, die Montage wählt je Seite eine
            svgs = "".join(svg_kurve(b, hf).replace("<svg ", f'<svg data-hf="{hf}"' + (' class="var-aus"' if i else "") + " ", 1)
                           for i, hf in enumerate(KURVEN_STUFEN + KURVEN_GROSS))
            return titel + f'<div class="fig skalierbar atmend"{da}>{svgs}<span class="alt">{esc(alt)}</span></div>'
        return titel + f'<div class="fig skalierbar"{da}>{svg_kurve(b)}<span class="alt">{esc(alt)}</span></div>'
    if v == "fluss":
        return titel + f'<div class="fig skalierbar"{da}>{svg_fluss(b)}</div>'
    if v == "svg":
        stil = f' style="max-width:100%;height:{b["hoehe_mm"]}mm"' if b.get("hoehe_mm") else ""
        svg = b["svg"].replace("<svg", f'<svg{stil}', 1) if stil else b["svg"]
        return titel + f'<div class="fig skalierbar"{da}>{svg}<span class="alt">{esc(b["beschreibung"])}</span></div>'
    if v == "baum":
        alt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", baum_klartext(b))).strip()
        return titel + f'<div class="fig skalierbar"{da}>{svg_baum(b)}<span class="alt">{esc(alt)}</span></div>'
    if v == "bild":
        return titel + bild_html(b).replace('<div class="fig skalierbar bild"', f'<div class="fig skalierbar bild"{da}', 1)
    raise ValueError(v)


def baustein_html(b, kx):
    t = b["typ"]
    if t == "definition":
        z = ""
        if b.get("zitat"):
            z = f'<blockquote class="zitat"><span class="w">„{md(b["zitat"]["text"], latein=True)}“</span><span class="q">{md(b["zitat"]["quelle"])}</span></blockquote>'
        return f'<div class="label">Definition</div><p>{md(b["text"])}</p>{z}'
    if t == "kern":
        lbl = f'<div class="label">{md(b["titel"])}</div>' if b.get("titel") else ""
        return lbl + '<ul class="kern">' + "".join(f"<li>{stichpunkt(p)}</li>" for p in b["punkte"]) + "</ul>"
    if t == "formel":
        nr = f'<span class="nr">{esc(b["nummer"])}</span>' if b.get("nummer") else ""
        var = ""
        if b.get("variablen"):
            var = '<table class="var">' + "".join(
                f'<tr><td>{kx["I:" + v["symbol"]]}</td><td>{md(v["bedeutung"])}</td></tr>' for v in b["variablen"]) + "</table>"
        return f'<div class="label">Formel</div><div class="formel">{kx["D:" + b["tex"]]}{nr}</div>{var}'
    if t == "rechenweg":
        auf = f'<div class="aufgabe">{md(b["aufgabe"])}</div>' if b.get("aufgabe") else ""
        li = "".join(f'<li>{md(s["text"])}' + (f'<span class="tex">{kx["I:\\displaystyle " + s["tex"]]}</span>' if s.get("tex") else "") + "</li>"
                     for s in b["schritte"])
        probe = '<span class="probe" title="vom BSC-Kit dezimal nachgerechnet">✓ nachgerechnet</span>' if probe_bestanden(b) else ""
        return f'<div class="label">Rechenweg</div><div class="rechenweg">{auf}<ol>{li}</ol><div class="ergebnis">Ergebnis: {md(b["ergebnis"])}{probe}</div></div>'
    if t == "schema":
        return schema_html(b)
    if t == "beispiel":
        lo = f'<div class="fb-teil fb-lo"><div class="fb-lbl">Lösungsskizze</div>{md(b["loesung"])}</div>' if b.get("loesung") else ""
        return (f'<div class="fallbeispiel"><div class="fb-kopf">Fallbeispiel</div>'
                f'<div class="fb-teil"><div class="fb-lbl">Sachverhalt</div><div class="sv">{md(b["sachverhalt"])}</div></div>{lo}</div>')
    if t in ("merke", "feinheit", "klausurfalle"):
        return f'<div class="box {t}"><div class="lbl">{LABEL[t]}</div>{md(b["text"])}</div>'
    if t == "austriacum":
        return f'<div class="box austriacum"><div class="lbl">{LABEL[t]} <span class="norm">{md(b["norm"])}</span></div>{md(b["text"])}</div>'
    if t == "aktualisierung":
        d = dt.date.fromisoformat(b["datum"])
        return (f'<div class="box aktualisierung"><div class="lbl">{LABEL[t]} <span class="meta">seit {d.day}. {MONATE[d.month-1]} {d.year} · {md(b["quelle"])}</span></div>'
                f'{md(b["text"])}</div>')
    if t == "latinum":
        return (f'<div class="box latinum"><span class="lat">{md(b["lat"], latein=True)}</span>'
                f'<span class="de">{md(b["de"])}</span><span class="stelle">{md(b["stelle"], latein=True)}</span></div>')
    if t == "luecke":
        return f'<div class="box luecke"><div class="lbl">{LABEL[t]} <span class="grund">sinngemäß ergänzt · {md(b["grund"])}</span></div>{md(b["text"])}</div>'
    raise ValueError(t)


def probe_bestanden(b):
    """True, wenn der Rechenweg eine Probe trägt und jede Zeile stimmt (nur dann erscheint der Prüfvermerk)."""
    if not b.get("probe"):
        return False
    try:
        zeilen, _ = rechenprobe.pruefe(b["probe"])
    except rechenprobe.ProbeFehler:
        return False
    return all(z[4] for z in zeilen)


# ── Vorbereitung (3.5): Bilder laden, Quellenkritik der Rechenprobe, Abbildungsnummern ──
def bilder_laden(obj, ordner=None):
    """Ersetzt in einer Werk- oder Exam-Struktur jedes verknüpfte Bild (datei) durch die eingebetteten
    Daten (daten), nur im Speicher."""
    import base64
    if isinstance(obj, dict):
        if obj.get("variante") == "bild" and obj.get("datei") and ordner is not None:
            roh, mime, _ = bild_bytes(obj, ordner)
            if roh is not None:
                obj["daten"] = f"data:{mime};base64," + base64.b64encode(roh).decode("ascii")
                del obj["datei"]
        for v in obj.values():
            bilder_laden(v, ordner)
    elif isinstance(obj, list):
        for v in obj:
            bilder_laden(v, ordner)
    return obj


def vorbereiten(werk, ordner=None):
    """Nach der Validierung, vor dem Satz: Bilder einbetten, automatische Quellenkritik ergänzen
    (abweichende Quelle einer Rechenprobe), Abbildungen nummerieren. Mehrfacher Aufruf schadet nicht."""
    bilder_laden(werk, ordner)
    kritik = werk.setdefault("quellenkritik", [])
    for e in rechenprobe.kritik(werk):
        if e not in kritik:
            kritik.append(e)
    if not kritik:
        werk.pop("quellenkritik")
    abbildungen(werk)
    return werk


def abbildungen(werk):
    """[(Nr, Baustein, Kachelcode, Provinzfarbe)] aller Abbildungen in Werkreihenfolge; füllt ABB_NR."""
    liste = []
    for p in werk["provinzen"]:
        for k in p["kacheln"]:
            for b in k["bausteine"]:
                if b.get("typ") == "schema" and b.get("variante") in ABBILDUNG:
                    liste.append((len(liste) + 1, b, k["code"], p.get("farbe", "tinte")))
    ABB_NR.clear()
    ABB_NR.update({id(b): (n, b) for n, b, _, _ in liste})
    return liste


ABB_MIN_VERZEICHNIS = 3  # darunter kein eigenes Abbildungsverzeichnis


def abbildungsverzeichnis(werk):
    liste = abbildungen(werk)
    if len(liste) < ABB_MIN_VERZEICHNIS:
        return []
    zeilen = []
    for n, b, code, farbe in liste:
        nachweis = bildnachweis(b).replace(" · ", "<br>") if b["variante"] == "bild" else ("eigene Darstellung" if b["variante"] == "svg"
                                                                    else "eigene Darstellung, gesetzt vom BSC-Kit")
        zeilen.append(f'<tr><td class="nr"><a href="#a-{n}">Abb{NBSP}{n}</a></td>'
                      f'<td class="t">{md(b["titel"], latein=True)}<span class="art">{ABB_ART[b["variante"]]}</span></td>'
                      f'<td class="nw">{nachweis}</td><td class="wo"><a class="kc farbe-{farbe}" href="#k-{code}">{code}</a></td>'
                      f'<td class="n"><a href="#a-{n}"><span data-ziel="a-{n}"></span></a></td></tr>')
    return [einheit('<div class="titelzeile"><div class="tz-ober">Anhang</div><h1 class="teil" id="t-abbildungen">Abbildungsverzeichnis</h1>'
                    f'<div class="teil-unter">{len(liste)} Abbildungen; Nummer und Seitenzahl führen zur Abbildung, der Code zur Kachel.</div></div>'
                    '<table class="av teilbar"><thead><tr><th>Nr</th><th>Titel</th><th>Nachweis</th><th>Kachel</th><th>Seite</th></tr></thead>'
                    f'<tbody>{"".join(zeilen)}</tbody></table>', seite="titelei", neue_seite="1", name="Abbildungsverzeichnis")]


# ── Einheiten ─────────────────────────────────────────────────────────────
def stichpunkt(p):
    """3.7: „**Ziel:** …“ mit einem Gerüstwort wird leise gesetzt; Fett bleibt den Fachbegriffen."""
    m_ = re.match(r"^\*\*([A-ZÄÖÜ][a-zäöüß]+)(?::\*\*|\*\*:)\s*(.*)$", p, re.S)
    if m_ and m_.group(1) in GERUEST:
        return f'<span class="geruest">{esc(m_.group(1))}</span>{md(m_.group(2))}'
    return md(p)


def einheit(inhalt, **attr):
    spann = attr.pop("spann", None)
    a = " ".join(f'data-{k.replace("_", "-")}="{esc(str(v))}"' for k, v in attr.items() if v not in (None, False, ""))
    return f'<div class="unit{" spann" if spann else ""}" {a}>{inhalt}</div>'


def kachelkopf(k, code=None, titel=None, anker=None, rel=True):
    code = code or k["code"]
    sym, name = RELEVANZ.get(k.get("relevanz", ""), ("", ""))
    r = f'<span class="rel" title="{name}">{sym}</span>' if rel and sym else ""
    anker = anker if anker is not None else (esc(k["anker"]) + (f'<span class="seite">{esc(k["seite"])}</span>' if k.get("seite") else ""))
    return (f'<div class="kkopf" id="k-{code}"><span class="code">{esc(code)}</span>'
            f'<h2>{md(titel or k["titel"], latein=True)}</h2>{r}<span class="kanker">{typo(anker)}</span></div>')


def l_generiert(werk, teilbar=False):
    """Repetitorium: automatisch erzeugte Abschnitte (Codes L·F, L·Q, L·V, L·S, L·A).
    teilbar (3.6, Lernskript): Klausurfallen und Selbsttest als teilbare Tabellen, damit die Montage sie
    zeilenweise über Seiten verteilen kann (vorher eine unteilbare Einheit: Überlauf bei vielen Einträgen).
    Die Karte ruft ohne teilbar auf und behält die Listenform."""
    kacheln = [(k, p["code"]) for p in werk["provinzen"] for k in p["kacheln"]]
    teile = []
    fallen = [(k["code"], b["text"]) for k, _ in kacheln for b in k["bausteine"] if b["typ"] == "klausurfalle"]
    if fallen and teilbar:
        z = [[str(i), t, f"[[{c}]]"] for i, (c, t) in enumerate(fallen, 1)]
        teile.append(("LF", "Klausurfallen im Überblick", tabelle(["Nr", "Klausurfalle", "Kachel"], z, klasse="t gen")))
    elif fallen:
        li = "".join(f'<li>{md(t)} <a class="vw" href="#k-{c}">{c}</a></li>' for c, t in fallen)
        teile.append(("LF", "Klausurfallen im Überblick", f'<ol class="fallen">{li}</ol>'))
    if werk.get("quellenkritik"):
        z = [[q["quelle"], q["befund"], q["richtig"], f'[[{q["kachel"]}]]'] for q in werk["quellenkritik"]]
        teile.append(("LQ", "Quellenkritik", tabelle(["Quelle", "Befund", "Richtig ist", "Kachel"], z)))
    lex = {}
    for k, _ in kacheln:
        for b in k["bausteine"]:
            if b["typ"] == "latinum":
                lex[b["lat"]] = (b["de"], k["code"])
    for e in werk.get("lexicon", []):
        lex[e["begriff"]] = (e["bedeutung"], e["kachel"])
    if lex:
        z = [[b, d, f"[[{c}]]"] for b, (d, c) in sorted(lex.items(), key=lambda x: x[0].lower())]
        teile.append(("LV", "Lexicon", tabelle(["Begriff", "Bedeutung", "Kachel"], z, lat_spalten=(0,))))
    kf = [(k["code"], f) for p in werk["provinzen"] for k in p["kacheln"] for f in k.get("kernfakten", [])]
    if kf and teilbar:  # 3.7: alle Kernfakten im Überblick
        teile.append(("LK", "Kernfakten im Überblick", tabelle(["Nr", "Kernfakt", "Kachel"], [[str(i), f, f"[[{c}]]"] for i, (c, f) in enumerate(kf, 1)], klasse="t gen")))
    if werk.get("selbsttest") and teilbar:
        fr = [[str(i), s["frage"], f'[[{s["kachel"]}]]'] for i, s in enumerate(werk["selbsttest"], 1)]
        an = [[str(i), s["antwort"]] for i, s in enumerate(werk["selbsttest"], 1)]
        teile.append(("LS", "Selbsttest", [tabelle(["Nr", "Frage", "Kachel"], fr, klasse="t gen"),
                                           '<div class="schema-titel">Auflösung</div>' + tabelle(["Nr", "Antwort"], an, klasse="t gen loes-t")]))
    elif werk.get("selbsttest"):
        fr = "".join(f'<li>{md(s["frage"])} <a class="vw" href="#k-{s["kachel"]}">{s["kachel"]}</a></li>' for s in werk["selbsttest"])
        an = "".join(f'<li>{md(s["antwort"])}</li>' for s in werk["selbsttest"])
        teile.append(("LS", "Selbsttest", f'<div class="selbsttest"><ol>{fr}</ol><div class="loes"><div class="label">Auflösung</div><ol>{an}</ol></div></div>'))
    if werk.get("aenderungen"):
        z = [[a["version"], dt.date.fromisoformat(a["datum"]).strftime("%d.%m.%Y"), a["text"]] for a in werk["aenderungen"]]
        teile.append(("LA", "Änderungsprotokoll", tabelle(["Version", "Datum", "Änderung"], z)))
    out = []
    for code, titel, inhalt in teile:
        anzeige = "L·" + code[1]
        kopf = (f'<div class="kkopf" id="k-{code}"><span class="code">{anzeige}</span><h2>{titel}</h2>'
                f'<span class="kanker">generiert</span></div>')
        stuecke = inhalt if isinstance(inhalt, list) else [inhalt]  # 3.6: mehrere Einheiten je Abschnitt möglich
        html = "".join(einheit((kopf if i == 0 else "") + f'<div class="bs">{s}</div>', kachel=anzeige, prov="L", farbe="grau", titel=titel)
                       for i, s in enumerate(stuecke))
        out.append((code, titel, html))
    return out


def provinzkopf(p):
    kompakt = "".join(f"<li>{md(s)}</li>" for s in p["kompakt"])
    kach = p["kacheln"]
    half = math.ceil(len(kach) / 2)
    zeilen = []
    for i in range(half):
        zellen = []
        for k in (kach[i], kach[i + half] if i + half < len(kach) else None):
            zellen.append(f'<td><span class="c">{k["code"]}</span>{md(k["titel"], latein=True)}</td>' if k else "<td></td>")
        zeilen.append("<tr>" + "".join(zellen) + "</tr>")
    seiten = f' · {esc(p["seiten"])}' if p.get("seiten") else ""
    return (f'<div class="provkopf"><span class="pchip">Provinz {p["nr"]} ({p["code"]})</span>'
            f'<h1 class="ptitel" id="p-{p["code"]}">{md(p["name_lat"], latein=True)}</h1><div class="pde">{md(p["name_de"], latein=True)}</div>'
            f'<div class="leitfrage"><b>Leitfrage</b>{md(p["leitfrage"])}</div>'
            f'<div class="kompakt"><b>In 60 Sekunden</b><ol>{kompakt}</ol></div>'
            f'<div class="panker">{typo(" · ".join(esc(a) for a in p["anker"]))}{seiten}</div></div>'
            f'<table class="kindex">{"".join(zeilen)}</table>')


def stand_text(werk):
    j, m = map(int, werk["meta"]["stand"].split("-"))
    return f'{werk["modul"]["stand_art"]} {MONATE[m-1]} {j}'


def jahr(werk):
    return werk["meta"]["stand"][:4]


KURSNUMMER = re.compile(r"^\s*(?:(?:LV|LVA|Kurs|Nr\.?)\s*-?\s*)?\d{3,6}[a-z]?\b[\s,.:·]*", re.I)


def ohne_kursnummer(text):
    """„1393 Volkswirtschaftslehre …“ → „Volkswirtschaftslehre …“; Titelseite zeigt keine LV-Nummern."""
    return KURSNUMMER.sub("", text).strip()


HAFTUNG = {"recht": " und ersetzt keine Rechtsberatung", "gemischt": " und ersetzt keine Rechts-, Steuer- oder Finanzberatung",
           "wirtschaft": " und ersetzt keine Steuer- oder Finanzberatung"}
JURISTISCH = ("recht", "gemischt")


def impressum(werk):
    m, mo = werk["meta"], werk["modul"]
    motto = werk["motto"]
    erste = werk["provinzen"][0]["kacheln"][0]["code"]
    zeilen = [
        f'<b>{esc(m["titel"])}</b>. {md(m["untertitel"])}. Version {esc(m["version"])}, {stand_text(werk)}.',
        'Alle Angaben ohne Gewähr. Das Skript dient dem Studium' + HAFTUNG.get(mo["domaene"], "") + '.',
        f'<b>Zitiervorschlag:</b> {esc(m["titel"])} ({jahr(werk)}) Kachel {erste}.',
        'Quellen und Entstehung: siehe Quellenverzeichnis, Seite <span data-ziel="t-quellen"></span>.',
        f'Satz: BSC-Kit {VERSION}; Schriften Cormorant Garamond, Spectral und Alegreya Sans.',
        *([f'<b>© {autor()}, {esc(m.get("ort", "Wien"))} {jahr(werk)}.</b> Alle Rechte vorbehalten.'] if autor() else []),
    ]
    return einheit(
        f'<div class="epigraph"><div class="ep-lat">{md(motto["lat"], latein=True)}</div>'
        f'<div class="ep-de">{md(motto["de"])}</div><div class="ep-st">{md(motto["stelle"], latein=True)}</div></div>'
        f'<div class="impressum" id="t-impressum">' + "".join(f"<p>{z}</p>" for z in zeilen) + '</div>',
        seite="titelei", neue_seite="1", name="Impressum")


# ── Quellen: Zitierformen ──────────────────────────────────────────────────
ROEMISCH = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def zitierstil(werk):
    mo = werk["modul"]
    return mo.get("zitierstil") or ("AZR" if mo["domaene"] in ("recht", "gemischt") else "APA")


def _t(x):
    return typo(esc(x)) if x else ""


def _au(x):
    return f'<span class="au">{_t(x)}</span>'


def _datum(iso):
    j, m, t = iso.split("-")
    return f"{int(t)}.{int(m)}.{j}"


def _initialen(vornamen):
    teile = []
    for wort in vornamen.split():
        if wort.endswith("."):
            teile.append(wort)
        else:
            teile.append("-".join(x[0] + "." for x in wort.split("-") if x))
    return " ".join(teile)


def _apa_name(n, initialen_vorn=False):
    if "," not in n:
        return _au(n)  # Körperschaft
    nach, vor = [x.strip() for x in n.split(",", 1)]
    ini = _initialen(vor)
    return f"{ini} {_au(nach)}" if initialen_vorn else f"{_au(nach)}, {ini}"


def _apa_autoren(namen, initialen_vorn=False):
    n = [_apa_name(x, initialen_vorn) for x in namen]
    if len(n) > 20:
        n = n[:19] + ["…", n[-1]]
        return ", ".join(n)
    if len(n) == 1:
        return n[0]
    if initialen_vorn:
        return ", ".join(n[:-1]) + " &amp; " + n[-1] if len(n) > 2 else n[0] + " &amp; " + n[1]
    return ", ".join(n[:-1]) + ", &amp; " + n[-1]


def _azr_name(n):
    if "," not in n:
        return _au(n)
    nach, vor = [x.strip() for x in n.split(",", 1)]
    return _au(f"{vor} {nach}") if vor.endswith(".") and len(vor) <= 4 else _au(nach)


def _azr_autoren(namen):
    return "/".join(_azr_name(x) for x in namen)


def _sup(n):
    return f"<sup>{n}</sup>" if n else ""


def zitat_voll(q, stil):
    """Vollangabe einer Quelle als HTML nach AZR (österreichische Rechtssprache) oder APA 7 (Autor-Jahr)."""
    if q.get("voll"):
        return md(q["voll"], latein=True)
    g = q["gattung"]
    zus = f' {_t(q["zusatz"])}' if q.get("zusatz") else ""
    # Rechtsquellen, Materialien und Entscheidungen in beiden Stilen in der Form der Rechtssprache
    if g == "norm":
        return f'{_t(q["titel"])} {_t(q["fundstelle"])}{zus}'
    if g == "materialien":
        return f'{_t(q["titel"])}, {_t(q["fundstelle"])}{zus}'
    if g == "entscheidung":
        t = f'{_t(q["gericht"])} {_datum(q["datum"])}, {_t(q["gz"])}'
        if q.get("name"):
            t += f', <i>{_t(q["name"])}</i>'
        if q.get("slg"):
            t += f' = {_t(q["slg"])}'
        if q.get("ecli"):
            t += f', {_t(q["ecli"])}'
        return t + zus
    wer = q.get("autoren") or q.get("hrsg") or ([q["institution"]] if q.get("institution") else [])
    if stil == "AZR":
        a = _azr_autoren(wer)
        if g == "literatur":
            return f'{a}, {_t(q["titel"])}{_sup(q.get("auflage"))} ({_t(q["jahr"])}){zus}'
        if g == "beitrag":
            h = f' in {_azr_autoren(q["hrsg"])} (Hrsg),' if q.get("hrsg") else " in"
            return f'{a}, {_t(q["titel"])},{h} {_t(q["in"])}{_sup(q.get("auflage"))} ({_t(q["jahr"])}){" " + _t(q["seiten"]) if q.get("seiten") else ""}{zus}'
        if g == "kommentar":
            return f'{a} in {_azr_autoren(q["hrsg"])}, {_t(q["in"])}{_sup(q.get("auflage"))} {_t(q["fundstelle"])} ({_t(q["jahr"])}){zus}'
        if g == "aufsatz":
            ort = f'{_t(q["in"])} {_t(q["band"])} ({_t(q["jahr"])})' if q.get("band") else f'{_t(q["in"])} {_t(q["jahr"])},'
            return f'{a}, {_t(q["titel"])}, {ort} {_t(q.get("seiten", ""))}'.rstrip(" ,") + zus
        if g == "lv":
            inst = f', {_t(q["institution"])}' if q.get("autoren") and q.get("institution") else ""
            art = f' ({_t(q["art"])})' if q.get("art") else ""
            return f'{a}, {_t(q["titel"])}{art} ({_t(q["jahr"])}){inst}{zus}'
        # daten, online
        jahr = f' ({_t(q["jahr"])})' if q.get("jahr") else ""
        url = f', <span class="url">{esc(q["url"])}</span>' if q.get("url") else ""
        return f'{a}, {_t(q["titel"])}{jahr}{url} (abgerufen am {_datum(q["abruf"])}){zus}'
    # APA 7, deutschsprachige Fassung
    a = _apa_autoren(wer)
    if not q.get("autoren") and q.get("hrsg"):
        a += " (Hrsg.)"
    jahr = f' ({_t(q["jahr"])})' if q.get("jahr") else " (o. J.)"
    titel = _t(q.get("titel", "")) + (f': {_t(q["untertitel"])}' if q.get("untertitel") else "")
    aufl = f' ({q["auflage"]}. Aufl.)' if q.get("auflage") else ""
    if g == "literatur":
        return f'{a}{jahr}. <i>{titel}</i>{aufl}. {_t(q.get("verlag", ""))}.'.replace(" .", "") + zus
    if g in ("beitrag", "kommentar"):
        h = f'{_apa_autoren(q["hrsg"], True)} (Hrsg.), ' if q.get("hrsg") else ""
        teil = _t(q["fundstelle"]) if g == "kommentar" else titel
        s_ = f' (S. {_t(q["seiten"])})' if q.get("seiten") else ""
        ver = f' {_t(q["verlag"])}.' if q.get("verlag") else ""
        return f'{a}{jahr}. {teil}. In {h}<i>{_t(q["in"])}</i>{aufl}{s_}.{ver}{zus}'
    if g == "aufsatz":
        band = f', <i>{_t(q["band"])}</i>' if q.get("band") else ""
        heft = f'({_t(q["heft"])})' if q.get("heft") else ""
        seiten = f', {_t(q["seiten"])}' if q.get("seiten") else ""
        return f'{a}{jahr}. {titel}. <i>{_t(q["in"])}</i>{band}{heft}{seiten}.{zus}'
    if g == "lv":
        art = _t(q.get("art") or "Lehrveranstaltungsunterlage")
        inst = f' {_t(q["institution"])}.' if q.get("autoren") and q.get("institution") else ""
        return f'{a}{jahr}. <i>{titel}</i> [{art}].{inst}{zus}'
    art = f' [{_t(q.get("art") or "Datensatz")}]' if g == "daten" else ""
    inst = f' {_t(q["institution"])}.' if q.get("autoren") and q.get("institution") else ""
    url = f', <span class="url">{esc(q["url"])}</span>' if q.get("url") else ""
    return f'{a}{jahr}. <i>{titel}</i>{art}.{inst} Abgerufen am {_datum(q["abruf"])}{url}.{zus}'


def verwendung(werk):
    """Kurzzitat → [(Kachelcode, Provinzfarbe)]. Aus kachel.quellen; im Altbestand ersatzweise aus dem Quellenanker."""
    kach = [(k, p["farbe"]) for p in werk["provinzen"] for k in p["kacheln"]]
    gefuehrt = any(k.get("quellen") for k, _ in kach)
    out = {}
    for q in werk.get("quellen", []):
        z = q["kurz"]
        if gefuehrt:
            out[z] = [(k["code"], f) for k, f in kach if z in k.get("quellen", [])]
        else:
            out[z] = [(k["code"], f) for k, f in kach if re.search(r"(?<!\w)" + re.escape(z) + r"(?!\w)", k.get("anker", ""))]
    return out


GLIEDERUNG = {
    "AZR": [(("norm",), "Rechtsquellen"), (("materialien",), "Materialien"), (("entscheidung",), "Rechtsprechung"),
            (("literatur", "kommentar", "beitrag", "aufsatz"), "Literatur"), (("lv",), "Lehrveranstaltungsunterlagen"),
            (("daten",), "Daten und Statistiken"), (("online",), "Online-Quellen"), ((None,), "Weitere Quellen")],
    "APA": [(("literatur", "beitrag", "kommentar", "aufsatz"), "Literatur"), (("lv",), "Lehrveranstaltungsunterlagen"),
            (("daten",), "Daten und Statistiken"), (("online",), "Online-Quellen"), (("norm",), "Rechtsquellen"),
            (("materialien",), "Materialien"), (("entscheidung",), "Entscheidungen"), ((None,), "Weitere Quellen")],
}
STIL_TEXT = {"AZR": "nach den Abkürzungs- und Zitierregeln der österreichischen Rechtssprache (AZR)",
             "APA": "nach der Autor-Jahr-Methode in Anlehnung an APA 7"}


def _sortierschluessel(t):
    t = re.sub(r"<[^>]+>", "", t).casefold()
    for a, b in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss"), ("é", "e"), ("á", "a")):
        t = t.replace(a, b)
    return t


def _quellenfolge(q):
    """Reihenfolge im Quellenverzeichnis: Entscheidungen mit Datum chronologisch (4.0.1), alles andere alphabetisch."""
    if q.get("gattung") == "entscheidung" and q.get("datum"):
        return (0, q["datum"], _sortierschluessel(q["kurz"]))
    return (1, "", _sortierschluessel(q.get("abk") or q["kurz"]))


def quellenverzeichnis(werk):
    """Eigene Seite am Ende: Legende, Gliederung nach Gattungen mit Kurzzitat, Vollangabe und Verwendung, Schluss."""
    m, mo = werk["meta"], werk["modul"]
    stil = zitierstil(werk)
    nutz = verwendung(werk)
    out = [einheit(
        '<div class="titelzeile"><div class="tz-ober">Anhang</div><h1 class="teil" id="t-quellen">Quellenverzeichnis</h1>'
        f'<div class="teil-unter">{esc(m["titel"])}, Version {esc(m["version"])}, {stand_text(werk)}</div></div>'
        '<div class="qv-legende"><div><b>Kurzzitat</b>So wird die Quelle im Werk angeführt.</div>'
        f'<div><b>Vollangabe</b>Zitiert {STIL_TEXT[stil]}; Autorinnen und Autoren in Kapitälchen.</div>'
        '<div><b>Verwendet in</b>Kacheln, die sich auf die Quelle stützen; Farbe der Provinz.</div></div>',
        seite="titelei", neue_seite="1", name="Quellenverzeichnis")]
    nr = 0
    for gattungen, titel in GLIEDERUNG[stil]:
        qs = [q for q in werk.get("quellen", []) if q.get("gattung") in gattungen]
        if not qs:
            continue
        qs.sort(key=_quellenfolge)
        zeilen = []
        for q in qs:
            chips = "".join(f'<a class="kc farbe-{f}" href="#k-{c}">{anzeige(c)}</a>' for c, f in nutz.get(q["kurz"], []))
            zeilen.append(f'<tr><td class="kurz">{md(q["kurz"], latein=True)}</td><td class="voll">{zitat_voll(q, stil)}</td><td class="wo">{chips}</td></tr>')
        out.append(einheit(
            f'<h2 class="qv-h"><span class="nr">{ROEMISCH[nr]}</span>{titel}</h2>'
            '<table class="qv teilbar"><thead><tr><th>Kurzzitat</th><th>Vollangabe</th><th>Verwendet in</th></tr></thead>'
            f'<tbody>{"".join(zeilen)}</tbody></table>', seite="titelei", name=f"Quellen {titel}"))
        nr += 1
    abrufe = sorted(q["abruf"] for q in werk.get("quellen", []) if q.get("abruf"))
    links = ((f'{md(m["kicker"])}. ' if m.get("kicker") else "")
             + f'Primärquelle: {md(mo["primaerquelle"])}. Sekundärquelle: {md(mo["sekundaerquelle"])}.')
    rechts = ""
    if werk.get("quellenkritik") and "LQ" not in (m.get("ohne_generiert") or []):  # 4.0.1: kein Verweis auf eine nicht gesetzte Quellenkritik
        rechts += 'Abweichungen von den Quellen und ihre Korrektur: Repetitorium, Abschnitt Quellenkritik, Seite <span data-ziel="k-LQ"></span>. '
    if abrufe:
        rechts += f'Online-Quellen zuletzt abgerufen am {_datum(abrufe[-1])}. '
    rechts += f'{stand_text(werk)}; Quellenanker je Kachel: {md(mo["anker"])}.'
    out.append(einheit(f'<div class="qv-schluss"><div><b>Grundlagen und Entstehung</b>{links}</div>'
                       f'<div><b>Quellenkritik und Stand</b>{rechts}</div></div>', seite="titelei", name="Quellen Schluss"))
    return out


def inhaltsverzeichnis(werk, generiert, mit_abk):
    out = [einheit('<div class="titelzeile"><div class="tz-ober">Titelei</div><h1 class="teil" id="t-inhalt">Inhalt</h1>'
                   '<div class="teil-unter">Jede Provinz beginnt auf einer neuen Seite und trägt ihre Farbe, auch im Daumenregister am Seitenrand. '
                   'Codes und Seitenzahlen sind im PDF anklickbar; die Lesezeichenleiste bildet die Gliederung ab.</div></div>',
                   seite="spalten", neue_seite="1", name="Inhalt", spann="1")]
    vorn = [("t-gebrauch", "Zum Gebrauch")] + ([("t-abk", "Abkürzungen und Zitierweise" if werk["modul"]["domaene"] in JURISTISCH else "Abkürzungen und Verweise")] if mit_abk else [])
    z = "".join(f'<tr><td class="t"><a href="#{i}">{t}</a></td><td class="n"><span data-ziel="{i}"></span></td></tr>' for i, t in vorn)
    out.append(einheit(f'<div class="tocp tocv farbe-grau"><table>{z}</table></div>', seite="spalten", name="Verzeichnis Titelei"))
    for p in werk["provinzen"]:
        rows = []
        for k in p["kacheln"]:
            sym = RELEVANZ[k["relevanz"]][0]
            rows.append(f'<tr><td class="c">{k["code"]}</td><td class="t"><a href="#k-{k["code"]}">{md(k["titel"], latein=True)}</a>'
                        f'<span class="rs">{sym}</span></td><td class="n"><span data-ziel="k-{k["code"]}"></span></td></tr>')
        if p["code"] == "L":
            for code, titel, _ in generiert:
                rows.append(f'<tr><td class="c">L·{code[1]}</td><td class="t"><a href="#k-{code}">{titel}</a></td>'
                            f'<td class="n"><span data-ziel="k-{code}"></span></td></tr>')
        kopf = (f'<div class="k"><span class="pchip">{p["nr"]} ({p["code"]})</span>'
                f'<a class="pt" href="#p-{p["code"]}">{md(p["name_lat"], latein=True)}</a>'
                f'<div class="pd">{md(p["name_de"], latein=True)}</div><span class="n"><span data-ziel="p-{p["code"]}"></span></span></div>')
        out.append(einheit(f'<div class="tocp farbe-{p["farbe"]}">{kopf}<table>{"".join(rows)}</table></div>',
                           seite="spalten", name=f'Verzeichnis {p["code"]}'))
    abb_zeile = ('<tr><td class="t"><a href="#t-abbildungen">Abbildungsverzeichnis</a></td><td class="n"><span data-ziel="t-abbildungen"></span></td></tr>'
                 if len(abbildungen(werk)) >= ABB_MIN_VERZEICHNIS else "")
    out.append(einheit('<div class="tocp tocv farbe-grau"><table>' + abb_zeile + '<tr><td class="t"><a href="#t-quellen">Quellenverzeichnis</a></td>'
                       '<td class="n"><span data-ziel="t-quellen"></span></td></tr>'
                       + ('<tr><td class="t"><a href="#t-register">Sachregister</a></td><td class="n"><span data-ziel="t-register"></span></td></tr>'
                          if sachregister(werk) else '') + '</table></div>', seite="spalten", name="Verzeichnis Anhang"))
    return out


def zum_gebrauch(werk):
    m = werk["meta"]
    kach = [k for p in werk["provinzen"] for k in p["kacheln"]]
    typen = {b["typ"] for k in kach for b in k["bausteine"]}
    zitat = any(b.get("zitat") for k in kach for b in k["bausteine"])
    p0, k0 = werk["provinzen"][0], werk["provinzen"][0]["kacheln"][0]
    n_prov, n_kach = len(werk["provinzen"]), len(kach)
    links = (
        f'<h3>Aufbau</h3><p>Das Skript gliedert sich in <b>{n_prov} Provinzen</b> mit zusammen <b>{n_kach} Kacheln</b>. '
        f'Jede Kachel entspricht einer Kachel der Wissenslandkarte und trägt deren Code. Die letzte Provinz (L) ist das '
        f'<b>Repetitorium</b>: Prüfungsroute, Klausurfallen, Quellenkritik, Lexicon und Selbsttest.</p>'
        f'<h3>Anatomie einer Kachel</h3>'
        f'<div class="anatomie farbe-{p0["farbe"]}"><div class="an-kopf"><span class="an-code">{k0["code"]}</span>'
        f'<span class="an-titel">{md(k0["titel"], latein=True)}</span><span class="an-anker">{typo(esc(k0["anker"]))}</span></div>'
        f'<div class="an-leg"><span>Code</span><span>Titel und Relevanz</span><span>Quellenanker</span></div></div>'
        f'<h3>Relevanz</h3><p><span class="sym">★</span> Kernstoff · <span class="sym">◆</span> Vertiefung · '
        f'<span class="sym">○</span> laut Lehrveranstaltung auslassbar. Die Marken sind eine Einschätzung, keine Prüfungsauskunft.</p>'
        f'<h3>Verweise</h3><p><a class="vw" href="#k-{k0["code"]}">{k0["code"]}</a> verweist auf eine Kachel dieses Skripts und ist anklickbar; '
        f'<span class="vw-ext">ADM{NBSP}D7</span> auf Kachel D7 einer anderen {GATTUNG}, erkennbar an deren Sigle. '
        f'Der Prüfungsverweis „Karte: D7“ eines Exams führt zum selben Code.</p>'
        f'<h3>Daumenregister</h3><p>Am rechten Seitenrand markiert ein farbiger Reiter mit römischer Ziffer die Provinz. '
        f'Die Farbe kehrt im Kachelrahmen, im Provinzkopf und im Inhaltsverzeichnis wieder.</p>'
        f'<h3>{esc(werk["modul"]["stand_art"])}</h3><p>Primärquelle ist {md(werk["modul"]["primaerquelle"])}. '
        + ('Normtexte erscheinen im Originalwortlaut, auch in historischer Orthographie. ' if zitat else '')
        + f'Maßgeblich ist der {stand_text(werk)}.</p>'
    )
    proben = []
    if zitat:
        proben.append('<blockquote class="zitat"><span class="w">„Wortlaut einer Norm, unverändert aus der Primärquelle.“</span><span class="q">Fundstelle</span></blockquote>')
    reihen = [("merke", "Der prüfungsrelevante Kernsatz der Kachel."),
              ("feinheit", "Dogmatische Nuance, Ausnahme oder Streitstand."),
              ("klausurfalle", "Typischer Fehler, verwechselte Größe oder Frist, Regel ohne ihre Ausnahme."),
              ("austriacum", "Bezug zum österreichischen Recht mit Normzitat."),
              ("aktualisierung", "Rechtslage nach Redaktionsschluss der Quelle."),
              ("luecke", "In der Quelle nicht enthalten, sinngemäß ergänzt.")]
    for t, txt in reihen:
        if t in typen:
            proben.append(f'<div class="box {t}"><div class="lbl">{LABEL[t]}</div>{txt}</div>')
    if "latinum" in typen:
        proben.append('<div class="box latinum"><span class="lat">Proverbium Latinum</span><span class="de">Übersetzung</span><span class="stelle">Quelle oder Stelle</span></div>')
    if "beispiel" in typen:
        proben.append('<div class="fallbeispiel"><div class="fb-kopf">Fallbeispiel</div><div class="fb-teil"><div class="fb-lbl">Sachverhalt</div>'
                      '<div class="sv">Kurzer, eindeutig gefasster Fall.</div></div><div class="fb-teil fb-lo"><div class="fb-lbl">Lösungsskizze</div>'
                      + ('Subsumtion in Schritten, mit Normzitat.' if werk["modul"]["domaene"] in JURISTISCH else 'Lösung in Schritten, mit Quellenanker.')
                      + '</div></div>')
    if typen & {"formel", "rechenweg"}:
        nach = any(probe_bestanden(b) for k in kach for b in k["bausteine"] if b["typ"] == "rechenweg")
        proben.append('<p class="hinweis">Formeln tragen die Gleichungsnummer der Quelle; Rechenwege zeigen jeden Zwischenschritt.'
                      + (' Ein Ergebnis mit <span class="probe">✓ nachgerechnet</span> hat das Kit dezimal exakt nachgerechnet; '
                         'weicht die Quelle ab, steht das in der Quellenkritik.' if nach else '') + '</p>')
    if len(abbildungen(werk)) >= ABB_MIN_VERZEICHNIS:
        proben.append('<p class="hinweis">Abbildungen sind fortlaufend nummeriert (Abb 3) und im <b>Abbildungsverzeichnis</b> des Anhangs mit Nachweis gesammelt.</p>')
    proben.append('<p class="hinweis">Fachtermini stehen kursiv und sind im <b>Lexicon</b> des Repetitoriums mit Kachelverweis gesammelt.</p>')
    rechts = '<h3>Bausteine</h3>' + "".join(proben)
    return einheit(f'<div class="titelzeile"><div class="tz-ober">Titelei</div><h1 class="teil" id="t-gebrauch">Zum Gebrauch</h1></div>'
                   f'<table class="gebrauch"><tr><td>{links}</td><td>{rechts}</td></tr></table>',
                   seite="titelei", neue_seite="1", name="Zum Gebrauch")


ABK = {
    "AB": "Ausschussbericht", "ABGB": "Allgemeines bürgerliches Gesetzbuch", "Abs": "Absatz", "AEUV": "Vertrag über die Arbeitsweise der EU",
    "AktG": "Aktiengesetz", "AngG": "Angestelltengesetz", "ArbVG": "Arbeitsverfassungsgesetz", "Art": "Artikel",
    "ASVG": "Allgemeines Sozialversicherungsgesetz", "AußStrG": "Außerstreitgesetz", "AVG": "Allgemeines Verwaltungsverfahrensgesetz 1991",
    "BAO": "Bundesabgabenordnung", "BFG": "Bundesfinanzgericht", "BGBl": "Bundesgesetzblatt", "BVwG": "Bundesverwaltungsgericht",
    "B-VG": "Bundes-Verfassungsgesetz", "D.": "Digesten (Corpus Iuris Civilis)", "DSG": "Datenschutzgesetz", "EGMR": "Europäischer Gerichtshof für Menschenrechte",
    "EheG": "Ehegesetz", "EMRK": "Europäische Menschenrechtskonvention", "EO": "Exekutionsordnung", "EPG": "Eingetragene Partnerschaft-Gesetz",
    "ErläutRV": "Erläuterungen zur Regierungsvorlage", "EStG": "Einkommensteuergesetz 1988", "EU": "Europäische Union", "EuGH": "Gerichtshof der Europäischen Union",
    "EUV": "Vertrag über die Europäische Union", "FinStrG": "Finanzstrafgesetz", "GewO": "Gewerbeordnung 1994", "Gl.": "Gleichung",
    "GmbHG": "GmbH-Gesetz", "GRC": "Charta der Grundrechte der EU", "GuV": "Gewinn- und Verlustrechnung", "hA": "herrschende Ansicht",
    "hL": "herrschende Lehre", "hM": "herrschende Meinung", "Hs": "Halbsatz", "idF": "in der Fassung", "idgF": "in der geltenden Fassung",
    "IFG": "Informationsfreiheitsgesetz", "IO": "Insolvenzordnung", "iVm": "in Verbindung mit", "JGS": "Justizgesetzsammlung", "JN": "Jurisdiktionsnorm",
    "KSchG": "Konsumentenschutzgesetz", "KStG": "Körperschaftsteuergesetz 1988", "lit": "litera (Buchstabe)", "LVwG": "Landesverwaltungsgericht",
    "MRG": "Mietrechtsgesetz", "OGH": "Oberster Gerichtshof", "RIS": "Rechtsinformationssystem des Bundes", "ROCE": "Return on Capital Employed",
    "ROE": "Return on Equity", "ROI": "Return on Investment", "Rsp": "Rechtsprechung", "Rz": "Randzahl", "StGB": "Strafgesetzbuch",
    "StGG": "Staatsgrundgesetz 1867", "StPO": "Strafprozessordnung 1975", "stRsp": "ständige Rechtsprechung", "UGB": "Unternehmensgesetzbuch",
    "UrhG": "Urheberrechtsgesetz", "USt": "Umsatzsteuer", "UStG": "Umsatzsteuergesetz 1994", "UWG": "Bundesgesetz gegen den unlauteren Wettbewerb 1984",
    "VerG": "Vereinsgesetz 2002", "VfGG": "Verfassungsgerichtshofgesetz 1953", "VfGH": "Verfassungsgerichtshof", "VfSlg": "Sammlung der Erkenntnisse des VfGH",
    "vgl": "vergleiche", "VStG": "Verwaltungsstrafgesetz 1991", "VwGG": "Verwaltungsgerichtshofgesetz 1985", "VwGH": "Verwaltungsgerichtshof",
    "VwGVG": "Verwaltungsgerichtsverfahrensgesetz", "VwSlg": "Sammlung der Erkenntnisse des VwGH", "WEG": "Wohnungseigentumsgesetz 2002",
    "Z": "Ziffer", "zB": "zum Beispiel", "ZPO": "Zivilprozessordnung",
}


def abkuerzungen(werk):
    texte = " ".join(t for pfad, t in _strings(werk) if not pfad.endswith((".svg", ".tex", ".daten", ".ausdruck", ".datei")))
    gefunden = []
    for k in ABK:
        muster = r"(?<![\w-])" + re.escape(k) + (r"(?=\s?\d)" if k == "Z" else r"(?![\w-])")
        if re.search(muster, texte):
            gefunden.append(k)
    gefunden.sort(key=lambda x: x.lower().replace("ä", "a").replace("ö", "o").replace("ü", "u"))
    if len(gefunden) < 5:
        return []
    half = math.ceil(len(gefunden) / 2)
    zeilen = []
    for i in range(half):
        a = gefunden[i]
        b = gefunden[i + half] if i + half < len(gefunden) else None
        zeilen.append([a, ABK[a], b or "", ABK[b] if b else ""])
    tab = '<table class="abk teilbar"><thead><tr><th>Abk.</th><th>Bedeutung</th><th>Abk.</th><th>Bedeutung</th></tr></thead><tbody>' + "".join(
        f'<tr><td class="a">{esc(a)}</td><td>{esc(b)}</td><td class="a">{esc(c)}</td><td>{esc(d)}</td></tr>' for a, b, c, d in zeilen) + "</tbody></table>"
    juristisch = werk["modul"]["domaene"] in JURISTISCH
    zit = [("Paragraph", "§ 915 Hs 2 ABGB", "ohne Punkt nach Abkürzungen, österreichische Legistik"),
           ("Artikel", "Art 7 Abs 1 B-VG", "Absatz und Ziffer werden nachgestellt: Art 10 Abs 1 Z 6 B-VG"),
           ("Digesten", "Celsus, D. 1,3,17", "Buch, Titel, Fragment; Autor vorangestellt"),
           ("Entscheidung", "VwGH 14.5.1992, 92/16/0015", "Gericht, Datum, Geschäftszahl; OGH etwa 1 Ob 33/97b"),
           ("Querverweis", "→ A1, → ADM D7", f"Kachelcode; mit Sigle für Kacheln einer anderen {GATTUNG}")]
    if not juristisch:
        zit = [zit[-1]]
    zt = ('<h2 class="unter">Zitierweise</h2><table class="t zit"><thead><tr><th>Form</th><th>Beispiel</th><th>Hinweis</th></tr></thead><tbody>'
          + "".join(f"<tr><td><b>{a}</b></td><td>{typo(esc(b))}</td><td>{esc(c)}</td></tr>" for a, b, c in zit) + "</tbody></table>")
    titel = "Abkürzungen und Zitierweise" if juristisch else "Abkürzungen und Verweise"
    zt = zt.replace("Zitierweise</h2>", ("Zitierweise" if juristisch else "Verweise") + "</h2>")
    return [einheit(f'<div class="titelzeile"><div class="tz-ober">Titelei</div><h1 class="teil" id="t-abk">{titel}</h1></div>{tab}',
                    seite="titelei", neue_seite="1", name="Abkürzungen"),
            einheit(zt, seite="titelei", name="Zitierweise")]


def _strings(obj, pfad="$"):
    if isinstance(obj, str):
        yield pfad, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, f"{pfad}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{pfad}[{i}]")


# Sachregister (3.4) ─────────────────────────────────────────────────────────
def _klartext(t):
    return re.sub(r"\[\[[^\]]*\]\]|[*=]", "", t)


def register_eintraege(werk):
    """{Stichwort: [Kachelcodes]} aus Lexicon und Latinum, in juristischen Domänen dazu Normen.

    Ein Stichwort verweist auf seine Definitionskachel und jede weitere Kachel, die es
    wörtlich nennt. Seitenzahlen setzt erst die Montage; doppelte Seiten fallen dort weg.
    """
    from pruefliste import RE_NORM
    texte = {}
    for p in werk["provinzen"]:
        for k in p["kacheln"]:
            texte[k["code"]] = " ".join(_klartext(x) for pf, x in _strings(k) if isinstance(x, str) and not pf.endswith((".daten", ".ausdruck", ".datei")))
    begriffe, normen = {}, {}
    quelle = [(b["lat"], k["code"]) for p in werk["provinzen"] for k in p["kacheln"] for b in k["bausteine"] if b["typ"] == "latinum"]
    quelle += [(e["begriff"], e["kachel"]) for e in werk.get("lexicon", [])]
    for wort, heim in quelle:
        wort = _klartext(wort).strip()
        muster = re.compile(r"(?<!\w)" + re.escape(wort) + r"(?!\w)", re.I)
        codes = [heim] + [c for c, t in texte.items() if c != heim and muster.search(t)]
        begriffe[wort] = sorted(set(codes), key=lambda c: list(texte).index(c) if c in texte else 999)
    if werk["modul"]["domaene"] in JURISTISCH:
        for c, t in texte.items():
            for m in RE_NORM.finditer(t):
                n = re.sub(r"\s+", " ", m.group()).strip(" ,")
                if re.search(r"[A-Z]{2,}|StGG|EMRK", n.split(" ", 1)[-1]) and len(n.split()) >= 3:
                    normen.setdefault(n, [])
                    if c not in normen[n]:
                        normen[n].append(c)
    return begriffe, normen


def _normschluessel(n):
    """Nach Gesetz, dann numerisch nach Artikel bzw. Paragraph: Art 2 vor Art 10 vor Art 149."""
    teile = n.split()
    gesetz = teile[-1] if len(teile) > 2 else ""
    m = re.search(r"\d+", n)
    return (gesetz, 0 if n.startswith("Art") else 1, int(m.group()) if m else 0, n)


def _registerzeilen(eintraege):
    z = []
    for wort, codes in eintraege:
        n = ", ".join(f'<a href="#k-{c}" data-ziel="k-{c}">00</a>' for c in codes)
        z.append(f'<tr><td class="t">{md(wort, latein=True)}</td><td class="rz">{n}</td></tr>')
    return z


def sachregister(werk):
    begriffe, normen = register_eintraege(werk)
    if not begriffe and not normen:
        return []
    out = [einheit('<div class="titelzeile"><div class="tz-ober">Anhang</div><h1 class="teil" id="t-register">Sachregister</h1>'
                   '<div class="teil-unter">Seitenzahlen führen zur Kachel; die erste Zahl ist die Definitionsstelle, sofern vorhanden.</div></div>',
                   seite="spalten", neue_seite="1", name="Sachregister", spann="1")]
    gruppen = {}
    for wort in sorted(begriffe, key=_sortierschluessel):
        gruppen.setdefault(_sortierschluessel(wort)[:1].upper() or "#", []).append((wort, begriffe[wort]))
    for buchst, eintr in gruppen.items():
        out.append(einheit(f'<div class="register"><div class="rb">{esc(buchst)}</div><table>{"".join(_registerzeilen(eintr))}</table></div>',
                           seite="spalten", name=f"Register {buchst}"))
    if normen:
        out.append(einheit('<div class="register"><div class="rb rn">Normen</div><table>'
                           + "".join(_registerzeilen(sorted(normen.items(), key=lambda x: _normschluessel(x[0])))) + '</table></div>',
                           seite="spalten", name="Register Normen"))
    return out


def schrift_links():
    css = []
    for fam, gew in (("cormorant-garamond", ["400", "500", "600", "700", "400-italic", "600-italic"]),
                     ("spectral", ["400", "500", "600", "400-italic", "600-italic"]),
                     ("alegreya-sans", ["400", "500", "700", "400-italic"])):
        for g in gew:
            f = NM / "@fontsource" / fam / f"{g}.css"
            if f.exists():
                css.append(f'<link rel="stylesheet" href="{f.as_uri()}">')
    css.append(f'<link rel="stylesheet" href="{(NM / "katex" / "dist" / "katex.min.css").as_uri()}">')
    return "\n".join(css)


# ── Montage, PDF, Prüfung ─────────────────────────────────────────────────
def lesezeichen_plan(werk, anker):
    """[(Ebene, Titel, Seite)] der Lesezeichenleiste: Titelei, Provinzen mit Kachelcodes, Anhang.
    Seiten stammen aus der Montage (anker: id → Seitenzahl, 1-basiert)."""
    plan, fehlend = [], []

    def ein(ebene, titel, ziel):
        if ziel in anker:
            plan.append((ebene, titel, anker[ziel]))
        else:
            fehlend.append(ziel)
    for ziel, titel in (("t-inhalt", "Inhalt"), ("t-gebrauch", "Zum Gebrauch"), ("t-abk", "Abkürzungen")):
        if ziel in anker:
            plan.append((0, titel, anker[ziel]))
    gen = {c: t for c, t, _ in l_generiert(werk)}
    for p in werk["provinzen"]:
        ein(0, f'{p["code"]} · {_klartext(p["name_lat"])}', f'p-{p["code"]}')
        for k in p["kacheln"]:
            ein(1, f'{k["code"]} {_klartext(k["titel"])}', f'k-{k["code"]}')
        if p["code"] == "L":
            for c, t in gen.items():
                ein(1, f"L·{c[1]} {t}", f"k-{c}")
    if "t-abbildungen" in anker:
        ein(0, "Abbildungsverzeichnis", "t-abbildungen")
        for n, b, _, _ in abbildungen(werk):
            ein(1, f"Abb {n} {_klartext(b['titel'])}", f"a-{n}")
    ein(0, "Quellenverzeichnis", "t-quellen")
    if "t-register" in anker:
        plan.append((0, "Sachregister", anker["t-register"]))
    return plan, fehlend


def kontaktabzug(pdf_pfad, ziel, markiert=()):
    """Alle Seiten verkleinert auf einem Blatt; Seiten mit Abbildungen tragen eine ockerfarbene Marke „Abb“ (Sichtprüfung)."""
    from PIL import Image, ImageDraw
    tmp = ziel.with_suffix("")
    subprocess.run(["pdftoppm", "-r", "28", "-png", str(pdf_pfad), str(tmp)], check=True)
    bilder = sorted(tmp.parent.glob(tmp.name + "-*.png"))
    ims = [Image.open(b) for b in bilder]
    sp = 6
    zellw = max(i.width for i in ims) + 14
    zellh = max(i.height for i in ims) + 24
    zeilen = math.ceil(len(ims) / sp)
    blatt = Image.new("RGB", (sp * zellw + 14, zeilen * zellh + 14), (142, 138, 130))
    d = ImageDraw.Draw(blatt)
    for k, im in enumerate(ims):
        x, y = 14 + (k % sp) * zellw, 14 + (k // sp) * zellh
        blatt.paste(im, (x, y + (zellh - 24 - im.height) // 2))
        d.text((x, y + zellh - 20), f"S. {k+1}", fill=(255, 255, 255))
        if k + 1 in markiert:
            d.rectangle([x + 34, y + zellh - 21, x + 58, y + zellh - 9], fill=(168, 116, 42))
            d.text((x + 37, y + zellh - 20), "Abb", fill=(255, 255, 255))
    blatt.save(ziel)
    for b in bilder:
        b.unlink()


def dateiname(werk):
    m = werk["meta"]
    return "_".join(m["titel"].split()) + f'_v{m["version"]}_{m["stand"]}'


# ── Farbumrechnung OKLCH (BSC-Kit: aus der entfallenen Karte übernommen; anki.py nutzt sie für die Dunkelvarianten) ──
def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _delin(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def hex_oklch(hx):
    r, g, b = (_lin(int(hx[i:i + 2], 16) / 255) for i in (1, 3, 5))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def oklch_hex(L, C, h):
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_, m_, s_ = L + 0.3963377774 * a + 0.2158037573 * b, L - 0.1055613458 * a - 0.0638541728 * b, L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    rgb = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
           -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    return "#" + "".join(f"{round(max(0, min(1, _delin(max(0, v)))) * 255):02X}" for v in rgb)
