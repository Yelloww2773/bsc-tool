#!/usr/bin/env python3
"""BSC-Kit · Großband

Vereinigt mehrere Terrae (werk.json, Standard 4.0) zu einem Großband: jede Terra wird ein Band, ihre Kapitel tragen die
Bandziffer voran (3B, Abschnitte 3B2), das Repetitorium eines Bandes wird dessen letztes Kapitel (3L). Gemeinsam werden
Quellen, Rollen, Lexicon, Abkürzungen, Personen und Quellenkritik; das Repetitorium des Großbands (L) sammelt Klausurfallen,
Quellenkritik, Lexicon und Selbsttest aller Bände.

Mechanisch und ohne Rückfrage erledigt das Werkzeug:
  · Codes und Verweise ([[B2]] → [[3B2]]), Abschnittsangaben in Kontrollfragen, Lexicon und Quellenkritik;
  · Kennungen von Abbildungen und Tabellen ({{abb:x}} → {{abb:b3_x}});
  · Siglen, die in zwei Bänden verschiedene Quellen meinen (@LC im dritten Band → @LCIII);
  · Rollen gleichen Schlüssels mit anderem Namen oder anderer Farbe (dritter → dritter_5).
Was ein Mensch entscheiden muss, steht in der Redaktionsdatei; fehlt eine Entscheidung, nennt die Konfliktliste die Stelle:
  · Quellen gleichen Kurzzitats mit abweichender Angabe (redaktion.quellen),
  · Lexicon-Begriffe aus mehreren Bänden (redaktion.lexicon, ein zusammengeführter Eintrag je Begriff),
  · Abkürzungen mit abweichender Auflösung (redaktion.abkuerzungen),
  · Rahmen des Großbands: meta, modul, motto, Repetitorium des Großbands, Einleitungen der Bandrepetitorien, Änderungen.

Aufruf:
  python3 grossband.py redaktion.json --aus grossband.json [--saat saat.json] [--liste konflikte.md]
Die Saat ist der Satzplan der Einzelterrae mit den Codes des Großbands (für skript.py --saat).
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

HIER = Path(__file__).resolve().parent
sys.path.insert(0, str(HIER))
import satz  # noqa: E402

ROEM = satz.ROEM
FARBFOLGE = None  # BSC-Kit: Bänder nach Position im Grünverlauf (satz.provinzfarbe)
ROH = (".tex", ".svg", ".ausdruck", ".daten")
RE_VW = re.compile(r"\[\[(?:([A-Z]{2,5}):)?([A-GL][1-9][0-9]?)\]\]")
RE_ABB = re.compile(r"\{\{(abb|tab):([a-z0-9_]+)\}\}")
RE_SIGLE = re.compile(r"@([A-Za-z0-9ÄÖÜäöü]+)")
ROLLENFELDER = ("knoten", "bahnen", "ereignisse", "schritte")
GEN_HINWEIS = "Klausurfallen, Quellenkritik, Lexicon und Selbsttest"


def schluessel(q):
    """Schlüssel einer Quelle für @-Randbelege (wie skript.quell_schluessel)."""
    return [x for x in (q.get("sigle"), q["kurz"]) if x and re.fullmatch(r"[A-Za-z0-9ÄÖÜäöü]+", x)] or [q["kurz"]]


def strings_ersetzen(obj, f, pfad=""):
    """Wendet f(text, pfad) auf jede Zeichenkette an (außer Rohfeldern), rekursiv; gibt das veränderte Objekt zurück."""
    if isinstance(obj, str):
        return obj if pfad.endswith(ROH) else f(obj, pfad)
    if isinstance(obj, list):
        return [strings_ersetzen(x, f, f"{pfad}[{i}]") for i, x in enumerate(obj)]
    if isinstance(obj, dict):
        return {k: strings_ersetzen(v, f, f"{pfad}.{k}") for k, v in obj.items()}
    return obj


def dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from dicts(v)


class Grossband:
    def __init__(self, red, basis):
        self.red, self.basis = red, basis
        self.konflikte, self.protokoll = [], []
        self.quellen, self.quellen_band = {}, {}  # Kurzzitat → Quelle; Kurzzitat → Band der ersten Nennung
        self.sigle_von = {}  # Sigle → Kurzzitat (über alle Bände)
        self.rollen = {}
        self.lexicon = {}  # Begriff (klein) → [(Band, Eintrag)]
        self.abk = {}  # Abkürzung → {Auflösung: [Bände]}
        self.personen = {}

    # ── je Band ────────────────────────────────────────────────────────────
    def band(self, i, eintrag):
        n = str(i + 1)
        pfad = (self.basis / eintrag["werk"]).resolve()
        w = json.loads(pfad.read_text(encoding="utf-8"))
        m = w["meta"]
        for r in eintrag.get("ersetzen", []):  # redaktionelle Vereinheitlichung im Wortlaut des Bandes (gezählt)
            zahl = [0]

            def rep(t, p, r=r):
                k = t.count(r["alt"])
                if k and (not r.get("nur") or re.search(r["nur"], p)):
                    zahl[0] += k
                    return t.replace(r["alt"], r["neu"])
                return t
            for feld in ("kapitel", "repetitorium", "lexicon", "quellenkritik"):
                if feld in w:
                    w[feld] = strings_ersetzen(w[feld], rep, "$." + feld)
            if zahl[0] != r.get("anzahl", 1):
                self.konflikte.append(f"Band {ROEM[i + 1]}: Ersetzung „{r['alt'][:50]}“ {zahl[0]}-mal statt {r.get('anzahl', 1)}-mal")
            self.protokoll.append(f"Band {ROEM[i + 1]}: „{r['alt'][:60]}“ → „{r['neu'][:60]}“ ({zahl[0]}×)")

        # Quellen: Umbenennung, Siglen, Zusammenführung
        umben = eintrag.get("quellen_umbenennen", {})
        sigle_neu = {}
        for q in w["quellen"]:
            alt_schl = schluessel(q)
            q = dict(q)
            if q["kurz"] in umben:
                q["kurz"] = umben[q["kurz"]]
            kurz = q["kurz"]
            if kurz in self.red.get("quellen", {}):
                q = dict(self.red["quellen"][kurz])
            if kurz in self.quellen:
                if q != self.quellen[kurz]:
                    self.konflikte.append(f"Quelle „{kurz}“ in Band {ROEM[i + 1]} weicht ab von Band {self.quellen_band[kurz]}; "
                                          "Fassung des früheren Bandes übernommen (redaktion.quellen entscheidet)")
                ziel = self.quellen[kurz]
            else:
                # Sigle schon von einer anderen Quelle belegt: bandeigene Sigle (Randbelege des Bandes werden umgeschrieben)
                for s in [x for x in (q.get("sigle"),) if x]:
                    if s in self.sigle_von and self.sigle_von[s] != kurz:
                        q["sigle"] = s + ROEM[i + 1]
                        self.protokoll.append(f"Band {ROEM[i + 1]}: Sigle @{s} → @{q['sigle']} ({kurz})")
                self.quellen[kurz], self.quellen_band[kurz] = q, ROEM[i + 1]
                ziel = q
                for s in schluessel(q):
                    self.sigle_von.setdefault(s, kurz)
            neu = schluessel(ziel)
            for s in alt_schl:
                if s not in neu:
                    sigle_neu[s] = ziel.get("sigle") or neu[0]
        # Rollen
        rollen_neu = {}
        for k, r in (w.get("rollen") or {}).items():
            if k in self.rollen and self.rollen[k] != r:
                gleich = next((x for x, y in self.rollen.items() if y == r and x.split("_")[0] == k), None)
                rollen_neu[k] = gleich or f"{k}_{n}"
                if not gleich:
                    self.rollen[rollen_neu[k]] = r
                    self.protokoll.append(f"Band {ROEM[i + 1]}: Rolle {k} → {rollen_neu[k]} ({r['name']})")
            else:
                self.rollen.setdefault(k, r)
        # Kennungen von Abbildungen und Tabellen
        ids = {d["id"] for d in dicts([w["kapitel"], w.get("repetitorium", {})]) if "id" in d and "typ" in d}

        def text(t, p):
            t = RE_VW.sub(lambda m_: f"[[{n}{m_.group(2)}]]" if not m_.group(1) or m_.group(1) == m.get("kurz") else m_.group(0), t)
            t = RE_ABB.sub(lambda m_: f"{{{{{m_.group(1)}:b{n}_{m_.group(2)}}}}}" if m_.group(2) in ids else m_.group(0), t)
            if sigle_neu and "@" in t:
                t = RE_SIGLE.sub(lambda m_: "@" + sigle_neu.get(m_.group(1), m_.group(1)), t)
            return t
        kap = strings_ersetzen(w["kapitel"], text, "$.kapitel")
        rep = strings_ersetzen(w.get("repetitorium") or {}, text, "$.repetitorium")
        for d in dicts([kap, rep]):
            if "id" in d and "typ" in d:
                d["id"] = f"b{n}_{d['id']}"
            for feld in ROLLENFELDER:
                for x in d.get(feld, []) if isinstance(d.get(feld), list) else []:
                    if isinstance(x, dict) and x.get("rolle") in rollen_neu:
                        x["rolle"] = rollen_neu[x["rolle"]]
            if isinstance(d.get("spaltenrollen"), list):
                d["spaltenrollen"] = [rollen_neu.get(x, x) for x in d["spaltenrollen"]]
        # Kapitel und Repetitorium des Bandes
        kapitel = []
        for k in kap:
            k["code"] = n + k["code"]
            for a in k["abschnitte"]:
                a["code"] = n + a["code"]
            for q in k.get("kontrollfragen", []):
                q["abschnitt"] = n + q["abschnitt"]
            kapitel.append(k)
        if rep and rep.get("abschnitte"):  # ohne eigene Abschnitte bleibt vom Repetitorium des Bandes nichts (die generierten Teile sammelt L)
            be = eintrag.get("repetitorium", {})
            ohne = set(self.red["meta"].get("ohne_generiert") or [])  # 4.0.1: nur die Teile nennen, die L tatsächlich setzt
            teile = [t for c, t in (("LF", "Klausurfallen"), ("LQ", "Quellenkritik"), ("LV", "Lexicon"), ("LS", "Selbsttest")) if c not in ohne]
            gen = ", ".join(teile[:-1]) + " und " + teile[-1] if len(teile) > 1 else "".join(teile)
            kompakt = [be.get("kompakt_gen", f"{gen} des Bandes stehen gesammelt im Repetitorium des Großbands.")
                       if x.startswith(GEN_HINWEIS) else x for x in be.get("kompakt", rep["kompakt"])]
            rk = {"code": n + "L", "nr": rep["nr"], "name_lat": be.get("name_lat", rep["name_lat"]), "name_de": be.get("name_de", rep["name_de"]),
                  "leitfrage": be.get("leitfrage", rep["leitfrage"]), "kompakt": kompakt,
                  "einleitung": be.get("einleitung") or [], "abschnitte": rep.get("abschnitte", [])}
            if not rk["einleitung"]:
                self.konflikte.append(f"Band {ROEM[i + 1]}: Repetitorium des Bandes ohne Einleitung (redaktion.baende[{i}].repetitorium.einleitung)")
            for a in rk["abschnitte"]:
                a["code"] = n + a["code"]
            kapitel.append(rk)
        # Lexicon, Abkürzungen, Personen, Quellenkritik
        for e in strings_ersetzen(w.get("lexicon", []), text):
            e = {**e, "abschnitt": n + e["abschnitt"]}
            self.lexicon.setdefault(e["begriff"].lower(), []).append((ROEM[i + 1], e))
        for a, b in w.get("abkuerzungen", []):
            self.abk.setdefault(a, {}).setdefault(b, []).append(ROEM[i + 1])
        for p in w.get("personen", []):
            self.personen.setdefault(p["name"], p)
        kritik = []
        for e in strings_ersetzen(w.get("quellenkritik", []), text):
            e = {**e, "abschnitt": n + e["abschnitt"]}
            for alt, neu in umben.items():
                if re.match(re.escape(alt) + r"(?=\s*\(|$)", e["quelle"]):
                    e["quelle"] = neu + e["quelle"][len(alt):]
            kritik.append(e)
        aend = [{"version": f'{ROEM[i + 1]} {a["version"]}', "datum": a["datum"], "text": f'{m["titel"]}: {a["text"]}'} for a in w.get("aenderungen", [])]
        band = {"code": n, "nr": ROEM[i + 1], "titel": m["titel"], "untertitel": m["untertitel"], "kurz": m.get("kurz", ""),
                "farbe": eintrag.get("farbe", satz.provinzfarbe(i, len(self.red["baende"]))), "version": m["version"], "stand": m["stand"],
                "pruefdimensionen": w["modul"].get("pruefdimensionen", [])}
        if m.get("lehrveranstaltung"):
            band["lehrveranstaltung"] = m["lehrveranstaltung"]
        if w.get("motto"):
            band["motto"] = w["motto"]
        return band, kapitel, kritik, aend, w["modul"]

    # ── Gesamtwerk ─────────────────────────────────────────────────────────
    def baue(self):
        red = self.red
        baende, kapitel, kritik, aend, module = [], [], [], [], []
        for i, e in enumerate(red["baende"]):
            b, k, q, a, mo = self.band(i, e)
            baende.append(b)
            kapitel += k
            kritik += q
            aend += a
            module.append(mo)
        # Lexicon: Begriffe aus mehreren Bänden nach der Redaktion
        rl = {e["begriff"].lower(): e for e in red.get("lexicon", [])}
        lexicon = []
        for low, eintr in self.lexicon.items():
            if low in rl:
                lexicon.append(rl[low])
            else:
                if len(eintr) > 1:
                    self.konflikte.append(f"Lexicon „{eintr[0][1]['begriff']}“ in Band " + ", ".join(b for b, _ in eintr)
                                          + ": erster Eintrag übernommen (redaktion.lexicon führt zusammen)")
                lexicon.append(eintr[0][1])
        for low, e in rl.items():
            if low not in self.lexicon:
                lexicon.append(e)
        # Abkürzungen
        ra = red.get("abkuerzungen", {})
        abk = []
        for a, var in self.abk.items():
            if a in red.get("abkuerzungen_entfernen", []):
                continue
            if a in ra:
                abk.append([a, ra[a]])
            else:
                if len(var) > 1:
                    self.konflikte.append(f"Abkürzung {a}: " + " / ".join(f"„{b}“ ({', '.join(x)})" for b, x in var.items()))
                abk.append([a, next(iter(var))])
        abk += [list(x) for x in red.get("abkuerzungen_neu", [])]
        abk.sort(key=lambda x: satz._sortierschluessel(x[0]))
        dims = []
        for mo in module:
            dims += [d for d in mo.get("pruefdimensionen", []) if d not in dims]
        modul = {**module[0], **red.get("modul", {}), "pruefdimensionen": dims}
        meta = {**red["meta"], "baende": baende,
                "provinzen": [{"code": b["code"], "nr": b["nr"], "name_de": b["untertitel"], "farbe": b["farbe"]} for b in baende]
                + [{"code": "L", "nr": "L", "name_de": red["repetitorium"]["name_de"], "farbe": "tinte"}]}
        # BSC-Kit: Quellenkritik und Lexicon setzt das Glossarium (glossar.py), nicht der Atlas; die Daten bleiben im Werk
        meta.setdefault("ohne_generiert", ["LQ", "LV"])
        werk = {"standard": "4.0", "meta": meta, "modul": modul, "rollen": self.rollen, "quellen": list(self.quellen.values()) + red.get("quellen_neu", []),
                "kapitel": kapitel, "repetitorium": red["repetitorium"], "abkuerzungen": abk, "motto": red["motto"],
                "lexicon": sorted(lexicon, key=lambda e: satz._sortierschluessel(e["begriff"])),
                "quellenkritik": kritik + red.get("quellenkritik_neu", []),
                "aenderungen": sorted(aend, key=lambda a: a["datum"]) + red.get("aenderungen", [])}
        if self.personen:
            werk["personen"] = list(self.personen.values())
        return werk

    def saat(self):
        """Satzplan der Einzelterrae mit den Codes des Großbands: Blockkennungen erhalten die Bandziffer; die
        generierten Teile des Repetitoriums (LF, LQ, LV, LS, LA) gehören nicht mehr zum Band und entfallen."""
        sys.path.insert(0, str(HIER))
        import skript
        plan = {"gleiten": {}, "umbruch": [], "laufweite": {}}
        for i, e in enumerate(self.red["baende"]):
            n = str(i + 1)
            if e.get("plan"):
                p = skript.plan_laden(self.basis / e["plan"])
            elif e.get("bericht"):
                p = skript.plan_aus_bericht(json.loads((self.basis / e["bericht"]).read_text(encoding="utf-8")))
            else:
                continue
            band = lambda bid: re.match(r"(?:[A-G]|L\d)", bid) is not None  # noqa: E731
            plan["gleiten"].update({n + b: v for b, v in p["gleiten"].items() if band(b)})
            plan["umbruch"] += [n + b for b in sorted(p["umbruch"]) if band(b)]
            plan["laufweite"].update({n + b: v for b, v in p["laufweite"].items() if band(b)})
        return plan


def main():
    ap = argparse.ArgumentParser(description="BSC-Kit · Großband aus mehreren Terrae")
    ap.add_argument("redaktion")
    ap.add_argument("--aus", required=True)
    ap.add_argument("--saat")
    ap.add_argument("--liste")
    arg = ap.parse_args()
    rp = Path(arg.redaktion).resolve()
    red = json.loads(rp.read_text(encoding="utf-8"))
    g = Grossband(red, rp.parent)
    werk = g.baue()
    Path(arg.aus).write_text(json.dumps(werk, ensure_ascii=False, indent=1), encoding="utf-8")
    if arg.saat:
        Path(arg.saat).write_text(json.dumps(g.saat(), ensure_ascii=False, indent=1), encoding="utf-8")
    zeilen = ["# Großband: Konflikte und Protokoll", "", f"BSC-Kit {satz.VERSION}", "", "## Konflikte (Redaktion entscheidet)", ""]
    zeilen += [f"- {k}" for k in g.konflikte] or ["- keine"]
    zeilen += ["", "## Mechanische Anpassungen", ""] + [f"- {p}" for p in g.protokoll]
    if arg.liste:
        Path(arg.liste).write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    n_ab = sum(len(k["abschnitte"]) for k in werk["kapitel"]) + len(werk["repetitorium"].get("abschnitte", []))
    print(f"Großband {werk['meta']['titel']}: {len(werk['meta']['baende'])} Bände, {len(werk['kapitel'])} Kapitel, {n_ab} Abschnitte, "
          f"{len(werk['quellen'])} Quellen, {len(werk['lexicon'])} Lexicon-Einträge, {len(werk['rollen'])} Rollen")
    print(f"Konflikte: {len(g.konflikte)} · mechanische Anpassungen: {len(g.protokoll)}")
    for k in g.konflikte:
        print("KONFLIKT", k)
    sys.exit(1 if g.konflikte else 0)


if __name__ == "__main__":
    main()
