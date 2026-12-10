# BSC-Kit

Werkzeugsatz für **anonyme Gruppenskripten** in der Gestaltung des Atlas Transcripti. Inhalt wird ausschließlich als `werk.json` (Werkschema Standard 4.0) geschrieben; daraus entstehen automatisch und einheitlich zwei Ausgaben: **PDF** (Tabula im Buchsatz, Atlas als Großband, Glossarium) und **Anki-Deck**. Wissenslandkarte und Exam gehören nicht zum BSC-Kit.

## Grundsätze

- **Anonym.** Kein Werk trägt einen Namen, einen Urhebervermerk oder einen Autor in den Metadaten: weder Fußzeile noch Titelseite, Impressum, Grafik, Anki-Karte oder PDF-Eigenschaften. `validate.py` weist `meta.urheber` und jeden Vermerk der Form „(c) Vorname Nachname“ ab; jeder Renderer prüft seine Ausgabe darauf.
- **Gestaltung des Atlas Transcripti als Standard.** Umschlag „Gradnetz“ in RAL 6005 Moosgrün, weißes Papier mit grün getönten Flächen (Grundton `gruen-weiss`), Provinzen und Bände als Verlauf von RAL 6009 Tannengrün (dunkel) zu RAL 6001 Smaragdgrün (hell), Repetitorium in Moosgrün, Diagrammrollen gedämpft und ohne Braun. Alles bleibt je Werk über `meta.titelseite`, `meta.grundton`, `meta.umschlagfarbe` und `meta.palette` änderbar.
- **Gattungen.** Einzelwerk: *Tabula* (Plural *Tabulae*; in `satz.GATTUNG` änderbar). Mehrere Tabulae ergeben einen *Atlas* (Großband), dazu ein *Glossarium* mit Umschlag „Register“.
- **Daten statt Nachbau.** Gestaltung, Satz, Register und Prüfungen liegen im Code. Was das Kit nicht kann, wird im Kit ergänzt (mit Test), nicht von Hand gebaut.

## Werkzeuge

| Aufruf | Ergebnis |
|---|---|
| `python3 validate.py werk.json` | Prüfung: Schema, Typografie, Bausteine, Rechenprobe, Bilder, Satzregeln, Anonymität |
| `python3 pruefliste.py werk.json` | Prüfliste für den Advocatus diaboli |
| `python3 skript.py werk.json --aus ORDNER` | Lernskript (PDF, Buchsatz mit Randbelegen, Register, Lesezeichen, Satzbericht, Kontaktabzug) |
| `python3 anki.py werk.json` | Anki-Deck (.apkg, auch AnkiDroid), Schlagwörter `BSC::`, `Abschnitt::` |
| `python3 grossband.py redaktion.json --aus atlas.json` | Atlas aus mehreren Tabulae (Bände, gemeinsame Quellen, Register); Quellenkritik und Lexicon setzt das Glossarium (`meta.ohne_generiert` Standard `["LQ","LV"]`) |
| `python3 glossar.py atlas.json --grossband ATLAS.pdf` | Glossarium zum gesetzten Atlas: Umschlag „Register“, Inhalt, Abkürzungen, Glossar A–Z, Register nach Bänden; Titel aus `meta.glossar_titel`, Motto aus `meta.glossar_motto`; `--mit-gebrauch`, `--mit-einleitung` auf Wunsch |
| `python3 diff.py alt.json werk.json --eintragen` | Änderungsprotokoll beim Neusetzen |
| `python3 umsetzen.py alt.json neu.json --liste nacharbeit.md` | Werk im alten Format (3.x) in Standard 4.0 überführen |
| `python3 bild.py werk.json --einbetten` | Rasterbilder einbetten |

## Neu gegenüber dem Werkschema 4.0

- `meta.titelseite` Standard `gradnetz`; `meta.umschlagfarbe` (Standard `#0E4438`); `meta.grundton` Standard `gruen-weiss`; `meta.palette` für eigene Farben.
- `meta.ohne_generiert`: generierte Teile des Repetitoriums auslassen (`LF`, `LQ`, `LV`, `LS`, `LA`); die Daten bleiben im Werk.
- `meta.glossar_titel`, `meta.glossar_motto`: Titel und Umschlagmotto des Glossariums.
- `meta.urheber` ist nicht zulässig; `meta.ohne_urheber` bleibt ohne Wirkung.

## Einrichten

```
bash einrichten.sh
```

Prüft Systemwerkzeuge, installiert die fest versionierten Python- und npm-Abhängigkeiten, startet Chromium, führt beide Testreihen aus und setzt das Referenzwerk. Erst „BSC-Kit bereit.“ heißt: einsatzbereit. Die Versionsprüfung gegen GitHub läuft nur, wenn in der Datei `REPO` (oder `BSC_REPO`) ein Repository eingetragen ist.

## Prüfungen im Satz

Blocksatz, geteilte Absätze und Einzelzeilen, Überschrift oder Tabellenkopf am Seitenfuß, Verweisziele und veraltete Seitenzahlen, Inhalt außerhalb des Satzspiegels, Randbelege, Bildnachweise, Lesezeichen, Anonymität (Text und Metadaten). Verweise tragen ihre Seitenzahl aus dem vorigen Lauf als Text, damit keine Zeile nach dem Umbruch wächst und am Seitenende verloren geht.

## Änderungen

**1.0.0** Erste Fassung, nur PDF (Tabula, Atlas, Glossarium) und Anki-Deck; ohne Wissenslandkarte, Exam und Seitenmontage. Anonyme Gruppenwerke; Gestaltung des Atlas Transcripti als Standard (Umschlag Gradnetz, Grundton grün-weiß, Grünverlauf für Provinzen und Bände); Gattungen Tabula, Atlas und Glossarium; Glossarium mit Umschlag „Register“ ohne Gebrauchsseite und Einleitung; Atlas ohne Quellenkritik und Lexicon im Repetitorium; Verweise mit fester Seitenzahl und Prüfung auf Inhalt außerhalb des Satzspiegels.
