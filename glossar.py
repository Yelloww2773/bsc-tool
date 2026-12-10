#!/usr/bin/env python3
"""glossar.py (BSC-Kit 4.0.1): Glossar zu einem gesetzten Großband.

Aufruf:
  python3 glossar.py grossband.json --grossband GROSSBAND.pdf [--aus ORDNER]
         [--motto-lat … --motto-de … --motto-stelle …] [--untertitel …]

Liest das Lexicon des Großbands (dieselben Einträge wie L·V, skript.lexicon_eintraege) und die Seiten des gesetzten
Großbands (Satzbericht *_bericht.json und Lesezeichen des PDF) und setzt ein eigenes Heft:
Umschlag „Register“ (die Bände als Spalte in der Umschlagfarbe), Inhalt, Zum Gebrauch, Abkürzungen,
Glossar A–Z (zweispaltig, Fundstelle mit Seite im Großband) und Register nach Bänden (Seite im Glossar).

Der Umbruch ist vorausberechnet: Jeder Baustein wird in Chromium in seiner Spaltenbreite gemessen und Seite für Seite
verteilt; jede Seite ist ein festes A4-Blatt, das kein weiterer Umbruch teilt. Seitenzahlen, Kolumnen und Reiter stehen
damit schon im ersten Satz fest (kein target-counter, der nach dem Umbruch die Zeilen verlängert), und die Prüfung
weist nach, dass kein Blatt über seinen Satzspiegel läuft und jeder Begriff im PDF steht.
"""
import argparse
import functools
import http.server
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

KIT = Path(__file__).resolve().parent
sys.path.insert(0, str(KIT))
import satz  # noqa: E402
import skript  # noqa: E402
from satz import esc, NBSP  # noqa: E402

SEITE_H, RAND_O, RAND_U, RAND_S = 297.0, 17.0, 19.0, 17.0
SPIEGEL_H = SEITE_H - RAND_O - RAND_U          # 261 mm
SPIEGEL_B = 210.0 - 2 * RAND_S                 # 176 mm
SPALTE_ABSTAND = 8.0
SPALTE_B = (SPIEGEL_B - SPALTE_ABSTAND) / 2    # 84 mm
LUFT = 0.6                                     # mm Reserve je Spalte gegen Rundung
ZUSATZ_SCHRIFTEN = (("source-serif-4", ["latin-300-normal", "latin-600-normal", "latin-400-italic", "latin-ext-400-italic"]),
                    ("source-sans-3", ["latin-400-normal", "latin-600-normal", "latin-700-normal"]),
                    ("eb-garamond", ["latin-400-italic", "latin-ext-400-italic"]))
GEBRAUCH = False  # BSC-Kit: ohne Seite „Zum Gebrauch“ (--mit-gebrauch)
EINLEITUNG = False  # BSC-Kit: ohne Einleitungssatz unter „Glossar A–Z“ (--mit-einleitung)
TITEL = None  # eigener Titel des Glossars (--titel), etwa „Glossarium Atlantis“; sonst „<Werktitel> · Glossar“
ZAHLWORT = {2: "zwei", 3: "drei", 4: "vier", 5: "fünf", 6: "sechs", 7: "sieben", 8: "acht", 9: "neun", 10: "zehn"}
MOTTO = {"lat": "Omnis definitio in iure civili periculosa est: parum est enim, ut non subverti posset.",
         "de": "Jede Begriffsbestimmung im Zivilrecht ist gefährlich, denn selten gibt es eine, die nicht umgestoßen werden könnte.",
         "stelle": "Iavolenus, D. 50,17,202"}


# ── Daten aus Werk und gesetztem Großband ─────────────────────────────────
def grossband_seiten(pdf):
    """Lesezeichen und Satzbericht des Großbands: Seiten der Bände, Provinzen, Abschnitte, Abkürzungen und des Lexicons."""
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    flach = []

    def lauf(o, tiefe=0):
        for x in o:
            if isinstance(x, list):
                lauf(x, tiefe + 1)
            else:
                flach.append((tiefe, x.title, r.get_destination_page_number(x) + 1))
    lauf(r.outline)
    bericht_pfad = Path(pdf).with_name(Path(pdf).stem + "_bericht.json")
    bericht = json.loads(bericht_pfad.read_text(encoding="utf-8"))
    abschnitte = {a["code"]: a["seite"] for a in bericht["anfaenge"]}
    baende, provinzen, band = {}, {}, None
    for i, (t, titel, s) in enumerate(flach):
        m = re.match(r"Band ([IVX]+) · ", titel)
        if t == 0:
            band = m.group(1) if m else None
            if m:
                baende[band] = s
        elif t == 1 and band and re.match(r"[A-G] · ", titel):
            provinzen[(band, titel[0])] = s
    def bereich(praefix, tiefe):
        for i, (t, titel, s) in enumerate(flach):
            if t == tiefe and titel.startswith(praefix):
                ende = next((s2 for t2, _, s2 in flach[i + 1:] if t2 <= tiefe and s2 >= s), len(r.pages) + 1)
                return s, max(s, ende - 1)
        return None
    return {"baende": baende, "provinzen": provinzen, "abschnitte": abschnitte, "seiten": len(r.pages),
            "abk": bereich("Abkürzungen", 0), "lexicon": bereich("L·V", 1)}


def seite_fuer(code, gb):
    """Seite eines Abschnitts (1A3) oder einer Provinz (1A) im Großband."""
    if code in gb["abschnitte"]:
        return gb["abschnitte"][code]
    roem = satz.ROEM[int(code[0])]
    return gb["provinzen"].get((roem, code[1]))


def sortbuchstabe(begriff):
    return satz._sortierschluessel(begriff.strip("*"))[:1].upper()


def eintraege(werk, gb):
    """Lexicon wie L·V: (Nr, Begriff, lateinisch, Bedeutung, Code, Seite im Großband, Buchstabe)."""
    aus = []
    for i, (b, d, c) in enumerate(skript.lexicon_eintraege(werk)):
        lat = b.startswith("*") and b.endswith("*")
        aus.append({"nr": i, "begriff": b.strip("*"), "lat": lat, "bedeutung": skript.ohne_belege(d), "code": c,
                    "gb_seite": seite_fuer(c, gb), "buchstabe": sortbuchstabe(b)})
    fehlend = [e["code"] for e in aus if not e["gb_seite"]]
    if fehlend:
        sys.exit(f"Seite im Großband unbekannt für {sorted(set(fehlend))}: passt der Großband zum Werk?")
    return aus


def verwendete_abkuerzungen(werk, liste):
    texte = " ".join(e["bedeutung"] for e in liste)
    aus = []
    for abk, bed in werk.get("abkuerzungen", []):
        if re.search(r"(?<![A-Za-zÄÖÜäöüß])" + re.escape(abk) + (r"(?![A-Za-zÄÖÜäöüß])" if abk[-1].isalnum() else ""), texte):
            aus.append((abk, bed))
    return sorted(aus, key=lambda x: satz._sortierschluessel(x[0]))


def nat(code):
    """Natürliche Folge der Abschnittscodes: A2 vor A10."""
    m = re.match(r"(\d)([A-Z])(\d*)", code)
    return (m.group(1), m.group(2), int(m.group(3) or 0)) if m else (code, "", 0)


def verlauf(n, a="#213529", b="#266D3B"):
    """Farbverlauf für die Reiter der Buchstaben (wie die Bände: Tannengrün zu Smaragdgrün)."""
    ha, hb = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return ["#" + "".join(f"{round(x + (y - x) * k / max(n - 1, 1)):02X}" for x, y in zip(ha, hb)) for k in range(n)]


# ── Markup der Bausteine ──────────────────────────────────────────────────
def roem(code):
    return satz.ROEM[int(code[0])]


def verweis(e):
    return (f'<span class="ge-v">→{NBSP}<b>{roem(e["code"])}{NBSP}{esc(e["code"][1:])}</b>, S{NBSP}{e["gb_seite"]}</span>')


def begriff_html(e):
    return f'<em>{esc(e["begriff"])}</em>' if e["lat"] else esc(e["begriff"])


def eintrag_html(e):
    return (f'<div class="ge" id="ge-{e["nr"]}"><div class="ge-k"><span class="ge-b">{begriff_html(e)}</span>{verweis(e)}</div>'
            f'<div class="ge-d">{satz.md(e["bedeutung"])}</div></div>')


def buchstabenkopf(b, n, oben=False):
    return (f'<div class="gb{" oben" if oben else ""}" id="gl-{b}"><span class="gb-l">{b}</span>'
            f'<span class="gb-n">{n} {"Begriff" if n == 1 else "Begriffe"}</span></div>')


def bandkopf(x, n, gb, oben=False):
    return (f'<div class="rb{" oben" if oben else ""}" id="rb-{x["code"]}" style="--p:{satz.PALETTE[x["farbe"]][0]};--h:{satz.PALETTE[x["farbe"]][1]}">'
            f'<div class="rb-in"><span class="rb-nr">Band {x["nr"]}</span><span class="rb-t">{esc(x["titel"])}</span>'
            f'<span class="rb-u">{esc(x["untertitel"])}</span><span class="rb-z">{n} Begriffe · Großband ab S{NBSP}{gb["baende"].get(x["nr"], "")}</span></div></div>')


def provinzkopf(k, gb, farbe):
    s = gb["provinzen"].get((roem(k["code"]), k["code"][1]), "")
    return (f'<div class="rk" style="--p:{farbe}"><span class="rk-c">{k["code"][1]}</span><span class="rk-t">{esc(k["name_lat"])}'
            f'<small>{esc(k["name_de"])} · S{NBSP}{s}</small></span></div>')


def registerzeile(e, seite, farbe):
    return (f'<div class="rz" style="--p:{farbe}"><span class="rz-c">{esc(e["code"][1:]) or "·"}</span>'
            f'<a class="rz-t" href="#ge-{e["nr"]}">{begriff_html(e)}</a><span class="rz-p"></span>'
            f'<a class="rz-n" href="#ge-{e["nr"]}">{seite}</a></div>')


def titelblock(kicker, titel, text, klasse="st"):
    if not text:  # ohne Einleitung trägt die Titelzeile selbst die Linie
        return f'<div class="{klasse} ohne"><div class="kicker">{kicker}</div><h1>{titel}</h1></div>'
    return f'<div class="{klasse}"><div class="kicker">{kicker}</div><h1>{titel}</h1><p class="intro">{text}</p></div>'


# ── Messen und Verteilen ──────────────────────────────────────────────────
class Chromium:
    """Ein Browser für Messung und Satz; die Schriften liegen im Kit und werden über einen lokalen Server geladen."""

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        class Stumm(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Stumm, directory="/"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.basis = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.pw = sync_playwright().start()
        self.br = self.pw.chromium.launch()
        return self

    def seite(self, html_text, pfad):
        pfad.write_text(html_text.replace("§BASIS§", self.basis), encoding="utf-8")
        pg = self.br.new_page()
        pg.emulate_media(media="print")
        pg.goto(self.basis + str(pfad))
        pg.evaluate("document.fonts.ready.then(() => true)")
        pg.wait_for_timeout(300)
        return pg

    def __exit__(self, *a):
        self.br.close()
        self.pw.stop()
        self.srv.shutdown()


def kopf_html(werk):
    m = werk["meta"]
    css = (KIT / "vorlage" / "glossar.css").read_text(encoding="utf-8")
    return (f'<!DOCTYPE html><html lang="de-AT"><head><meta charset="utf-8"><title>{esc(TITEL or m["titel"] + " · Glossar")}</title>'
            f'<style>{skript.schriften_css("§BASIS§", ZUSATZ_SCHRIFTEN)}</style><style>{satz.palette_css()}</style>'
            f'<style>{css}</style><style>{skript.GRUNDTON.get(m.get("grundton", "gruen-weiss"), "")}</style></head><body>')


MESS_JS = """() => { const mm = px => px * 25.4 / 96; const h = {};
  document.querySelectorAll('[data-m]').forEach(e => { h[e.dataset.m] = mm(e.getBoundingClientRect().height); }); return h; }"""


def messen(ch, werk, bausteine, ordner):
    """bausteine: {schlüssel: (html, breite_mm)} → Höhe in mm, gemessen im endgültigen Stil."""
    teile = [f'<div class="mess" style="width:{b}mm"><div data-m="{k}">{h}</div></div>' for k, (h, b) in bausteine.items()]
    pg = ch.seite(kopf_html(werk) + "".join(teile) + "</body></html>", ordner / "glossar_mess.html")
    hoehen = pg.evaluate(MESS_JS)
    pg.close()
    return hoehen


def teile_spalten(hoehen, halt):
    """Spaltenweise Teilung einer Folge in zwei Spalten mit möglichst kleiner Höhe; halt[i]: Baustein i bleibt beim folgenden."""
    best = None
    for k in range(0, len(hoehen) + 1):
        if 0 < k < len(hoehen) and halt[k - 1]:
            continue
        h = max(sum(hoehen[:k]), sum(hoehen[k:]))
        if best is None or h <= best[0] + 1e-6:  # bei Gleichstand die längere linke Spalte (ein Eintrag steht links)
            best = (h, k) if best is None or h < best[0] - 1e-6 or k > best[1] else best
    return best


def fuelle(hoehen, halt, start, hoehe):
    """So viele Bausteine ab start, wie in eine Spalte der Höhe passen, ohne nach einem gebundenen zu enden."""
    summe, i, letzte_gute = 0.0, start, start
    while i < len(hoehen) and summe + hoehen[i] <= hoehe:
        summe += hoehen[i]
        i += 1
        if not halt[i - 1]:
            letzte_gute = i
    return letzte_gute


def verteile(gruppen, erste_hoehe, kopf_min=2):
    """gruppen: [{'kopf': (html_oben, html, h_oben, h), 'teile': [(html, h, halt)]}] → Blätter mit Segmenten.
    Ein Blatt: [('kopf', html) | ('spalten', [html…], [html…], hoehe) | ('voll', html)]. Erstes Blatt mit Resthöhe erste_hoehe."""
    blaetter, blatt, rest = [], [], erste_hoehe
    gi, ti = 0, 0
    while gi < len(gruppen):
        g = gruppen[gi]
        hs = [t[1] for t in g["teile"]]
        halt = [t[2] for t in g["teile"]]
        if ti == 0:  # Kopf der Gruppe mit mindestens kopf_min Bausteinen in der ersten Spalte
            oben = not blatt
            kh = g["kopf"][2] if oben else g["kopf"][3]
            mindest = kh + sum(hs[:kopf_min]) + LUFT
            if rest < mindest and blatt:
                blaetter.append(blatt)
                blatt, rest = [], SPIEGEL_H
                continue
            blatt.append(("kopf", g["kopf"][0] if oben else g["kopf"][1]))
            rest -= kh
        h_alle, k = teile_spalten(hs[ti:], halt[ti:])
        if h_alle + LUFT <= rest:
            blatt.append(("spalten", [t[0] for t in g["teile"][ti:ti + k]], [t[0] for t in g["teile"][ti + k:]], h_alle))
            rest -= h_alle
            gi, ti = gi + 1, 0
            continue
        links_ende = fuelle(hs, halt, ti, rest - LUFT)
        rechts_ende = fuelle(hs, halt, links_ende, rest - LUFT)
        if links_ende == ti:  # nichts passt mehr: neues Blatt
            blaetter.append(blatt)
            blatt, rest = [], SPIEGEL_H
            continue
        blatt.append(("spalten", [t[0] for t in g["teile"][ti:links_ende]], [t[0] for t in g["teile"][links_ende:rechts_ende]],
                      max(sum(hs[ti:links_ende]), sum(hs[links_ende:rechts_ende]))))
        ti = rechts_ende
        if ti >= len(hs):
            gi, ti = gi + 1, 0
        blaetter.append(blatt)
        blatt, rest = [], SPIEGEL_H
    if blatt:
        blaetter.append(blatt)
    return blaetter


def segmente_html(blatt):
    o = []
    for s in blatt:
        if s[0] == "kopf" or s[0] == "voll":
            o.append(s[1])
        else:
            o.append(f'<div class="seg"><div class="sp">{"".join(s[1])}</div><div class="sp">{"".join(s[2])}</div></div>')
    return "".join(o)


# ── Blätter ───────────────────────────────────────────────────────────────
def rahmen(werk, nr, gesamt, links, rechts="", reiter=""):
    m = werk["meta"]
    kopf = f"<b>{esc(TITEL)}</b>" if TITEL else f'<b>{esc(m["titel"])}</b> · Glossar'
    return (f'<div class="kopf"><span class="l">{kopf}{(" · " + links) if links else ""}</span>'
            f'<span class="r">{rechts}</span></div><div class="fuss"><span>{skript.stand_text(werk)}</span>'
            f'<span>Seite {nr} von {gesamt}</span></div>{reiter}')


def reiter_html(marken, aktiv=None):
    """marken: [(text, ziel, farbe)]; aktiv: Menge der Marken, die auf diesem Blatt stehen (None: alle)."""
    n = len(marken)
    o, oben, unten = [], 24.0, 26.0
    h = (SEITE_H - oben - unten) / n - 1.2
    for j, (t, ziel, farbe) in enumerate(marken):
        if aktiv is not None and t not in aktiv:
            continue
        o.append(f'<a class="reiter" href="#{ziel}" style="--p:{farbe};top:{oben + j * (h + 1.2):.1f}mm;height:{h:.1f}mm">{t}</a>')
    return "".join(o)


def umschlag(werk, untertitel, motto):
    m = werk["meta"]
    sp = "".join(f'<a class="ub" href="#rb-{x["code"]}"><b>{esc(x["nr"])}</b><span>{esc(x["titel"])}</span><i>{esc(x["untertitel"])}</i></a>'
                 for x in m["baende"])
    return (f'<section class="blatt umschlag" style="--g:{m.get("umschlagfarbe", "#0E4438")}"><div class="u-spalte">{sp}</div>'
            f'<div class="u-reihe">{esc(m.get("reihe", "Lernskripten zur Prüfungsvorbereitung"))}</div>'
            f'<div class="u-kopf"><h1 class="u-titel">{"<br>".join(esc(w) for w in (TITEL or m["titel"]).split(" ", 1))}</h1>'
            f'<div class="u-unter">{esc(untertitel)}</div></div>'
            f'<div class="u-motto"><span class="u-lat">{esc(motto["lat"])}</span><span class="u-de">{esc(motto["de"])}</span>'
            f'<small>{esc(motto["stelle"])}</small></div>'
            f'<div class="u-fuss"><span>Version {esc(m["version"])} · {skript.stand_text(werk)}</span><span>{esc(m.get("ort", "Wien"))} {m["stand"][:4]}</span></div>'
            f'{skript._deckvermerk()}</section>')


def baue(werk, gb, liste, abk, seiten_von, blaetter_gl, blaetter_rg, untertitel, motto):
    """Setzt alle Blätter; seiten_von: Anker → Seite (aus der Verteilung, nicht aus einem Satzlauf)."""
    m = werk["meta"]
    n = len(liste)
    buchst = sorted({e["buchstabe"] for e in liste})
    farben = dict(zip(buchst, verlauf(len(buchst))))
    marken = [(b, f"gl-{b}", farben[b]) for b in buchst] + [("Reg", "t-register", satz.PALETTE.get("tinte", ("#0E4438",))[0])]
    vorn = 4 if GEBRAUCH else 3  # Umschlag, Inhalt, (Zum Gebrauch,) Abkürzungen
    gesamt = vorn + len(blaetter_gl) + len(blaetter_rg)
    lat = sum(e["lat"] for e in liste)
    lats = [e["begriff"] for e in liste if e["lat"]]
    bevorzugt = [b for b in ("culpa in contrahendo", "Nemo plus iuris ad alium transferre potest, quam ipse haberet") if b in lats] or lats[:2]
    beispiele = " oder ".join(f"<em>{esc(b if len(b) < 30 else ' '.join(b.split()[:3]))}</em>" for b in bevorzugt[:2])
    erster = liste[0]
    lv = gb["lexicon"] or (0, 0)
    bz = {x["code"]: sum(1 for e in liste if e["code"][0] == x["code"]) for x in m["baende"]}
    o = [kopf_html(werk), umschlag(werk, untertitel, motto)]

    # Inhalt
    kacheln = "".join(f'<a class="ik" href="#gl-{b}" style="--p:{farben[b]}"><span class="ik-l">{b}</span><span class="ik-z">'
                      f'{sum(1 for e in liste if e["buchstabe"] == b)} {"Begriff" if sum(1 for e in liste if e["buchstabe"] == b) == 1 else "Begriffe"}'
                      f'<b>{seiten_von[f"gl-{b}"]}</b></span></a>' for b in buchst)
    kacheln += f'<div class="ik summe"><span class="ik-z">{n} Begriffe<br>{len(buchst)} Buchstaben</span></div>'
    karten = "".join(f'<a class="ibk" href="#rb-{x["code"]}" style="--p:{satz.PALETTE[x["farbe"]][0]};--h:{satz.PALETTE[x["farbe"]][1]}">'
                     f'<span class="chip">Band {esc(x["nr"])}</span><span class="ibk-t">{esc(x["titel"])}<i>{esc(x["untertitel"])}</i></span>'
                     f'<span class="ibk-n"><b>{seiten_von["rb-" + x["code"]]}</b>{bz[x["code"]]} Begriffe</span></a>' for x in m["baende"])
    o.append(f'<section class="blatt" id="t-inhalt">{rahmen(werk, 2, gesamt, "", "", reiter_html(marken))}<div class="satzspiegel">'
             f'<div class="kicker">Titelei</div><h1 class="ht">Inhalt</h1><p class="intro">Titelei: ' + (f'<a href="#t-gebrauch">Zum Gebrauch</a>, S{NBSP}3; ' if GEBRAUCH else "")
             + f'<a href="#t-abk">Abkürzungen</a>, S{NBSP}{vorn}. Buchstaben, Bände, Seitenzahlen und Reiter sind anklickbar.</p>'
             f'<div class="ilab"><span>Glossar A–Z</span><a href="#t-glossar">{seiten_von["t-glossar"]}</a></div><div class="ikacheln">{kacheln}</div>'
             f'<div class="ilab"><span>Register nach Bänden</span><a href="#t-register">{seiten_von["t-register"]}</a></div>'
             f'<div class="ikarten">{karten}</div></div></section>')

    # Zum Gebrauch
    zeilen = "".join(f'<tr><td><span class="chip" style="--p:{satz.PALETTE[x["farbe"]][0]}">Band {esc(x["nr"])}</span></td>'
                     f'<td class="zt">{esc(x["titel"])}</td><td class="zu">{esc(x["untertitel"])}</td>'
                     f'<td class="zn">S{NBSP}{gb["baende"].get(x["nr"], "")}</td><td class="zn"><b>{bz[x["code"]]}</b></td></tr>' for x in m["baende"])
    bsp = (f'{verweis(erster)}')
    bsp_band = next(x for x in m["baende"] if x["code"] == erster["code"][0])
    gebrauch_seite = (f'<section class="blatt" id="t-gebrauch">{rahmen(werk, 3, gesamt, "")}<div class="satzspiegel">'
             f'<div class="kicker">Titelei</div><h1 class="ht">Zum Gebrauch</h1><div class="zg">'
             f'<div class="zg-sp"><h3>Aufbau</h3><p>Das Glossar enthält alle {n} Begriffe des Lexicons ' + (f'das das Repetitorium des Großbands '
             f'unter L·V sammelt (Seiten {lv[0]} bis {lv[1]})' if gb["lexicon"] else 'des Großbands') + f'. Jeder Begriff ist dort nur einmal erklärt, mit Verweis auf den Abschnitt, '
             f'in dem er eingeführt wird.</p><h3>Ordnung</h3><p>Die Stichwörter stehen alphabetisch; Umlaute werden wie der '
             f'Grundbuchstabe eingeordnet, ß wie ss. Die Kopfzeile nennt den ersten und den letzten Begriff der Seite, der Reiter am '
             f'rechten Rand den Buchstaben.</p><h3>Kursiv</h3><p>Kursiv gesetzt sind die {lat} lateinischen Fachtermini und '
             f'Rechtssprichwörter, etwa {beispiele}.</p><h3>Register nach Bänden</h3>'
             f'<p>Am Ende ordnet ein Register dieselben Begriffe nach Band, Provinz und Abschnitt des Großbands; die Zahl rechts ist '
             f'die Seite in diesem Glossar. So lässt sich der Wortschatz einer ganzen {satz.GATTUNG} auf einmal wiederholen.</p></div>'
             f'<div class="zg-sp"><h3>Anatomie eines Eintrags</h3><div class="anatomie">{eintrag_html(erster).replace(chr(32) + "id=" + chr(34) + "ge-0" + chr(34), "")}'
             f'<div class="an-l"><span><b>Stichwort</b> fett, lateinisch kursiv</span><span><b>Fundstelle</b> im Großband</span>'
             f'<span><b>Bedeutung</b> wie im Lexicon des Großbands</span></div></div>'
             f'<h3>Verweise</h3><p>Der Pfeil führt in den Großband: {bsp} bedeutet Band {roem(erster["code"])} '
             f'<em>{esc(bsp_band["titel"])}</em>, Provinz {erster["code"][1]}'
             + (f', Abschnitt {esc(erster["code"][2:])}' if len(erster["code"]) > 2 else "")
             + f', Seite {erster["gb_seite"]}. Abschnittscodes und Seitenzahlen entsprechen der Version {esc(m["version"])} des Großbands.</p>'
             f'<h3>Im PDF</h3><p>Inhalt, Reiter und Seitenzahlen des Registers sind anklickbar; die Lesezeichen führen zu jedem '
             f'Buchstaben und jedem Band.</p></div></div>'
             f'<h3 class="zg-tk">Die {ZAHLWORT.get(len(m["baende"]), len(m["baende"]))} Bände des Großbands</h3><table class="zg-t"><thead><tr><th>Band</th><th>Terra</th>'
             f'<th>Rechtsgebiet</th><th class="zn">Großband</th><th class="zn">Begriffe</th></tr></thead><tbody>{zeilen}</tbody></table>'
             f'</div></section>')
    if GEBRAUCH:
        o.append(gebrauch_seite)

    # Abkürzungen
    halb = (len(abk) + 1) // 2
    def abk_tab(t):
        return ('<table class="abk"><thead><tr><th>Abk.</th><th>Bedeutung</th></tr></thead><tbody>'
                + "".join(f'<tr><td class="a">{esc(a)}</td><td>{esc(b)}</td></tr>' for a, b in t) + "</tbody></table>")
    ab = gb["abk"]
    ab_txt = (f'S{NBSP}{ab[0]}' + (f'{NBSP}f' if ab[1] == ab[0] + 1 else (f' bis {ab[1]}' if ab[1] > ab[0] else ""))) if ab else ""
    o.append(f'<section class="blatt" id="t-abk">{rahmen(werk, vorn, gesamt, "")}<div class="satzspiegel"><div class="kicker">Titelei</div>'
             f'<h1 class="ht">Abkürzungen</h1><p class="intro">Auszug aus dem Abkürzungsverzeichnis des Großbands ({ab_txt}): die '
             f'{len(abk)} Abkürzungen, die in den Bedeutungen vorkommen. In den Verweisen steht S für die Seite im Großband.</p>'
             f'<div class="abk-sp">{abk_tab(abk[:halb])}{abk_tab(abk[halb:])}</div></div></section>')

    # Glossar A–Z und Register
    nr = vorn
    for i, (blatt, info) in enumerate(blaetter_gl):
        nr += 1
        bs = info["buchstaben"]
        links = bs[0] if len(bs) == 1 else f"{bs[0]}–{bs[-1]}"
        o.append(f'<section class="blatt"{" id=" + chr(34) + "t-glossar" + chr(34) if i == 0 else ""}>'
                 f'{rahmen(werk, nr, gesamt, links, esc(info["erster"]) + " bis " + esc(info["letzter"]), reiter_html(marken, set(bs)))}'
                 f'<div class="satzspiegel">{segmente_html(blatt)}</div></section>')
    for i, (blatt, info) in enumerate(blaetter_rg):
        nr += 1
        bd = info["baende"]
        rechts = f"Band {bd[0]}" if len(bd) == 1 else f"Band {bd[0]} bis {bd[-1]}"
        o.append(f'<section class="blatt"{" id=" + chr(34) + "t-register" + chr(34) if i == 0 else ""}>'
                 f'{rahmen(werk, nr, gesamt, "Register nach Bänden", rechts, reiter_html(marken, {"Reg"}))}'
                 f'<div class="satzspiegel">{segmente_html(blatt)}</div></section>')
    o.append("</body></html>")
    return "".join(o), gesamt


def setze_glossar(werk, gb_pdf, ordner, untertitel=None, motto=None, titel=None, gebrauch=False, einleitung=False):
    """BSC-Kit: Titel aus meta.glossar_titel (etwa „Glossarium Atlantis“), Motto aus meta.glossar_motto, sonst aus dem Werk."""
    global TITEL, GEBRAUCH, EINLEITUNG
    m0 = werk["meta"]
    titel = titel or m0.get("glossar_titel")
    motto = motto or m0.get("glossar_motto") or (werk.get("motto") if (werk.get("motto") or {}).get("lat") else None)
    TITEL, GEBRAUCH, EINLEITUNG = titel, gebrauch, einleitung
    ordner.mkdir(parents=True, exist_ok=True)
    satz.urheber_setzen(werk)
    satz.grossband_setzen(werk)
    satz.palette_setzen(werk)
    m = werk["meta"]
    if not m.get("baende"):
        sys.exit("glossar.py setzt das Glossar eines Großbands (meta.baende fehlt).")
    untertitel = untertitel or (m["untertitel"] if titel else f"Glossar · {m['untertitel']}")
    motto = motto or MOTTO
    gb = grossband_seiten(gb_pdf)
    liste = eintraege(werk, gb)
    abk = verwendete_abkuerzungen(werk, liste)
    buchst = sorted({e["buchstabe"] for e in liste})
    n = len(liste)
    gl_titel = titelblock("Lexicon aller Bände", "Glossar A–Z", EINLEITUNG and f"{n} Begriffe aus allen {ZAHLWORT.get(len(m['baende']), len(m['baende']))} {satz.GATTUNG_PL}, alphabetisch geordnet. "
                          "Der Pfeil nennt die Fundstelle im Großband: Band, Provinz und Abschnitt, dann die Seite.")
    rg_titel = titelblock(f"Erschließung nach {satz.GATTUNG_PL}", "Register nach Bänden", f"Dieselben {n} Begriffe, geordnet nach Band, Provinz und "
                          "Abschnitt des Großbands. Die Zahl rechts ist die Seite in diesem Glossar.")
    farbe = {x["code"]: satz.PALETTE[x["farbe"]][0] for x in m["baende"]}
    kap = {k["code"]: k for k in werk["kapitel"]}
    # Register: Gruppen je Band, Teile je Provinz (Kopf gebunden) und Zeile; Seitenzahl als 999 gemessen (breiteste)
    reg_gruppen = []
    for x in m["baende"]:
        es = sorted((e for e in liste if e["code"][0] == x["code"]), key=lambda e: (nat(e["code"]), satz._sortierschluessel(e["begriff"])))
        teile, vor = [], None
        for e in es:
            pc = e["code"][:2]
            if pc != vor and pc in kap:
                teile.append(("prov", pc, None))
                vor = pc
            teile.append(("zeile", pc, e))
        reg_gruppen.append((x, es, teile))
    bausteine = {"gl_titel": (gl_titel, SPIEGEL_B), "rg_titel": (rg_titel, SPIEGEL_B)}
    for e in liste:
        bausteine[f"e{e['nr']}"] = (eintrag_html(e), SPALTE_B)
        bausteine[f"z{e['nr']}"] = (registerzeile(e, 999, farbe[e["code"][0]]), SPALTE_B)
    for b in buchst:
        k = sum(1 for e in liste if e["buchstabe"] == b)
        bausteine[f"b{b}"] = (buchstabenkopf(b, k), SPIEGEL_B)
        bausteine[f"bo{b}"] = (buchstabenkopf(b, k, oben=True), SPIEGEL_B)
    for x, es, _ in reg_gruppen:
        bausteine[f"r{x['code']}"] = (bandkopf(x, len(es), gb), SPIEGEL_B)
        bausteine[f"ro{x['code']}"] = (bandkopf(x, len(es), gb, oben=True), SPIEGEL_B)
    for pc, k in kap.items():
        bausteine[f"p{pc}"] = (provinzkopf(k, gb, farbe.get(pc[0], "#0E4438")), SPALTE_B)
    with Chromium() as ch:
        h = messen(ch, werk, bausteine, ordner)
        # Glossar verteilen
        gl_gruppen = []
        for b in buchst:
            es = [e for e in liste if e["buchstabe"] == b]
            gl_gruppen.append({"kopf": (buchstabenkopf(b, len(es), oben=True), buchstabenkopf(b, len(es)), h[f"bo{b}"], h[f"b{b}"]),
                               "teile": [(eintrag_html(e), h[f"e{e['nr']}"], False, e) for e in es]})
        bl_gl = verteile([{"kopf": g["kopf"], "teile": [t[:3] for t in g["teile"]]} for g in gl_gruppen], SPIEGEL_H - h["gl_titel"])
        bl_gl[0].insert(0, ("voll", gl_titel))
        # Seiten der Einträge und Buchstaben aus der Verteilung
        vorn = 4 if GEBRAUCH else 3
        seiten_von, info_gl = {"t-glossar": vorn + 1}, []
        for i, bl in enumerate(bl_gl):
            ids = re.findall(r'id="(ge-\d+|gl-[A-ZÄÖÜ])"', segmente_html(bl))
            for a in ids:
                seiten_von.setdefault(a, vorn + 1 + i)
            nrs = [int(a[3:]) for a in ids if a.startswith("ge-")]
            info_gl.append({"buchstaben": sorted({liste[j]["buchstabe"] for j in nrs}) or [buchst[0]],
                            "erster": liste[min(nrs)]["begriff"], "letzter": liste[max(nrs)]["begriff"]})
        # Register verteilen (Seitenzahlen jetzt bekannt)
        rg = []
        for x, es, teile in reg_gruppen:
            tl = []
            for art, pc, e in teile:
                if art == "prov":
                    tl.append((provinzkopf(kap[pc], gb, farbe[pc[0]]), h[f"p{pc}"], True))
                else:
                    tl.append((registerzeile(e, seiten_von[f"ge-{e['nr']}"], farbe[pc[0]]), h[f"z{e['nr']}"], False))
            rg.append({"kopf": (bandkopf(x, len(es), gb, oben=True), bandkopf(x, len(es), gb), h[f"ro{x['code']}"], h[f"r{x['code']}"]),
                       "teile": tl})
        bl_rg = verteile(rg, SPIEGEL_H - h["rg_titel"], kopf_min=3)
        bl_rg[0].insert(0, ("voll", rg_titel))
        start_rg = vorn + len(bl_gl) + 1
        seiten_von["t-register"] = start_rg
        info_rg = []
        for i, bl in enumerate(bl_rg):
            codes = re.findall(r'id="rb-(\d)"', segmente_html(bl))
            for c in codes:
                seiten_von[f"rb-{c}"] = start_rg + i
            info_rg.append(codes)
        # Bände je Registerblatt: vom ersten Band auf dem Blatt (oder dem fortgesetzten) bis zum letzten
        aktuell, infos = None, []
        for codes in info_rg:
            bd = ([aktuell] if aktuell and (not codes or codes[0] != aktuell) else []) + codes
            aktuell = bd[-1] if bd else aktuell
            infos.append({"baende": [satz.ROEM[int(c)] for c in bd]})
        html_text, gesamt = baue(werk, gb, liste, abk, seiten_von, list(zip(bl_gl, info_gl)), list(zip(bl_rg, infos)), untertitel, motto)
        pfad = ordner / "glossar_satz.html"
        pg = ch.seite(html_text, pfad)
        pruefung = pg.evaluate(PRUEF_JS)
        stamm = re.sub(r"[^A-Za-z0-9]+", "_", TITEL).strip("_") if TITEL else re.sub(r"[^A-Za-z0-9]+", "_", m["titel"]).strip("_") + "_Glossar"
        pdf = ordner / f'{stamm}_v{m["version"]}_{m["stand"]}.pdf'
        pg.pdf(path=str(pdf), prefer_css_page_size=True, print_background=True, tagged=True)
        pg.close()
    nachbereiten(pdf, werk, liste, buchst, seiten_von, gesamt)
    fehler = pruefung["fehler"] + pdf_pruefen(pdf, werk, liste, seiten_von, gb_pdf, gb, gesamt)
    bericht = {"seiten": gesamt, "eintraege": n, "buchstaben": len(buchst), "abkuerzungen": len(abk), "fehler": fehler,
               "glossar_blaetter": len(bl_gl), "register_blaetter": len(bl_rg), "fuellung": pruefung["fuellung"]}
    pdf.with_name(pdf.stem + "_bericht.json").write_text(json.dumps(bericht, ensure_ascii=False, indent=1), encoding="utf-8")
    return pdf, bericht


PRUEF_JS = """() => { const fehler = [], fuellung = [];
  const mm = px => px * 25.4 / 96;
  document.querySelectorAll('.blatt').forEach((b, i) => {
    const r = b.getBoundingClientRect();
    if (Math.abs(mm(r.height) - 297) > 0.5) fehler.push('Blatt ' + (i + 1) + ': Höhe ' + mm(r.height).toFixed(1) + ' mm');
    const s = b.querySelector('.satzspiegel'); if (!s) return;
    const sr = s.getBoundingClientRect(); let tief = sr.top;
    s.querySelectorAll('*').forEach(e => { const q = e.getBoundingClientRect(); if (q.height && q.width) tief = Math.max(tief, q.bottom); });
    fuellung.push(Math.round(mm(tief - sr.top)));
    if (tief > sr.bottom + 0.5 || s.scrollHeight > s.clientHeight + 1)
      fehler.push('Blatt ' + (i + 1) + ': Inhalt läuft über den Satzspiegel (' + mm(tief - sr.top).toFixed(1) + ' mm)');
    s.querySelectorAll('.sp').forEach(sp => { const q = sp.getBoundingClientRect(); if (q.bottom > sr.bottom + 0.5) fehler.push('Blatt ' + (i + 1) + ': Spalte zu lang'); });
  });
  return { fehler, fuellung }; }"""


def nachbereiten(pdf, werk, liste, buchst, seiten_von, gesamt):
    """Lesezeichen (Titelei, Buchstaben, Bände) und Metadaten; anonym ohne Autor."""
    from pypdf import PdfReader, PdfWriter
    m = werk["meta"]
    w = PdfWriter(clone_from=PdfReader(str(pdf)))
    w.add_outline_item("Umschlag", 0)
    for t, s in (("Inhalt", 2), ("Zum Gebrauch", 3), ("Abkürzungen", 4)) if GEBRAUCH else (("Inhalt", 2), ("Abkürzungen", 3)):
        w.add_outline_item(t, s - 1)
    g = w.add_outline_item("Glossar A–Z", seiten_von["t-glossar"] - 1)
    for b in buchst:
        w.add_outline_item(b, seiten_von[f"gl-{b}"] - 1, parent=g)
    r = w.add_outline_item("Register nach Bänden", seiten_von["t-register"] - 1)
    for x in m["baende"]:
        w.add_outline_item(f'Band {x["nr"]} · {x["titel"]}', seiten_von[f'rb-{x["code"]}'] - 1, parent=r)
    meta = {"/Title": TITEL or f'{m["titel"]} · Glossar', "/Subject": f'Glossar zum Großband {m["titel"]}: {len(liste)} Begriffe des Lexicons mit Bedeutung und Fundstelle; '
            f'Version {m["version"]}, {skript.stand_text(werk)}', "/Keywords": ", ".join([m["titel"], "Glossar", "Lexicon"] + [x["titel"] for x in m["baende"]]),
            "/Creator": f"BSC-Kit {satz.VERSION}, glossar.py"}
    if satz.autor():
        meta["/Author"] = satz.vermerk()
    w.add_metadata(meta)
    w.page_mode = "/UseOutlines"
    with open(pdf, "wb") as f:
        w.write(f)


def pdf_pruefen(pdf, werk, liste, seiten_von, gb_pdf, gb, gesamt):
    """Jeder Begriff mit Bedeutung auf seiner Seite; Register vollständig; Fundstellen gegen den Großband; Seitenzahl; Vermerk."""
    norm = lambda s: re.sub(r"[\s­\-‐]+", "", s)  # noqa: E731
    seiten = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout.split("\f")
    fehler = []
    if len([s for s in seiten if s.strip()]) != gesamt:
        fehler.append(f"PDF hat {len([s for s in seiten if s.strip()])} Seiten, erwartet {gesamt}")
    for e in liste:
        s = seiten_von[f"ge-{e['nr']}"]
        t = norm(seiten[s - 1])
        if norm(e["begriff"]) not in t or norm(re.sub(r"[*]", "", e["bedeutung"]))[:24] not in t:
            fehler.append(f'Begriff fehlt auf S {s}: {e["begriff"]}')
    reg = norm("".join(seiten[seiten_von["t-register"] - 1:]))
    fehler += [f'Begriff fehlt im Register: {e["begriff"]}' for e in liste if norm(e["begriff"]) not in reg]
    gbt = subprocess.run(["pdftotext", str(gb_pdf), "-"], capture_output=True, text=True).stdout.split("\f")
    titel = {a["code"]: a["titel"] for k in werk["kapitel"] for a in k["abschnitte"]}
    for code in sorted({e["code"] for e in liste}):
        s = seite_fuer(code, gb)
        if code in titel and norm(titel[code])[:20] not in norm(gbt[s - 1]):
            fehler.append(f"Fundstelle {code}: Abschnittstitel nicht auf S {s} des Großbands")
    from pypdf import PdfReader
    md_ = {str(k): str(x) for k, x in (PdfReader(str(pdf)).metadata or {}).items()}
    if any(satz.anonym_verletzt(s) for s in seiten) or md_.get("/Author") or any(satz.anonym_verletzt(x) for x in md_.values()):
        fehler.append("anonymes Werk enthält einen Urhebervermerk oder Autor")
    return fehler


def main():
    ap = argparse.ArgumentParser(description="Glossar zu einem gesetzten Großband (BSC-Kit 4.0.1)")
    ap.add_argument("werk")
    ap.add_argument("--grossband", required=True, help="PDF des gesetzten Großbands (mit *_bericht.json daneben)")
    ap.add_argument("--aus", default=None)
    ap.add_argument("--untertitel", default=None)
    ap.add_argument("--mit-gebrauch", action="store_true", help="mit der Seite „Zum Gebrauch“ (BSC-Standard: ohne)")
    ap.add_argument("--mit-einleitung", action="store_true", help="mit Einleitungssatz unter „Glossar A–Z“ (BSC-Standard: ohne)")
    ap.add_argument("--ohne-gebrauch", action="store_true", help=argparse.SUPPRESS)  # Standard; aus Gründen der Verträglichkeit
    ap.add_argument("--ohne-einleitung", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--titel", default=None, help="eigener Titel des Glossars, etwa „Glossarium Atlantis“")
    ap.add_argument("--motto-lat", default=None)
    ap.add_argument("--motto-de", default=None)
    ap.add_argument("--motto-stelle", default=None)
    a = ap.parse_args()
    werk = json.loads(Path(a.werk).read_text(encoding="utf-8"))
    motto = ({"lat": a.motto_lat, "de": a.motto_de, "stelle": a.motto_stelle} if a.motto_lat else None)
    ordner = Path(a.aus) if a.aus else Path(a.werk).resolve().parent / "glossar"
    pdf, b = setze_glossar(werk, Path(a.grossband), ordner, a.untertitel, motto, a.titel, a.mit_gebrauch, a.mit_einleitung)
    print(f"Glossar: {b['seiten']} Seiten · {b['eintraege']} Begriffe · {b['buchstaben']} Buchstaben · {b['abkuerzungen']} Abkürzungen")
    for f in b["fehler"]:
        print("FEHLER  " + f)
    print(f"Ergebnis: {len(b['fehler'])} Fehler · {pdf}")
    sys.exit(1 if b["fehler"] else 0)


if __name__ == "__main__":
    main()
