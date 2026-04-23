# step1_validation_pool.py
# Zieht eine Stichprobe von ca. 100 Tickets aus dem Extrakt und speichert sie
# separat als Validierungs-Pool. Diese Tickets werden in Schritt 2 beim Embedding
# uebersprungen, damit man spaeter manuell pruefen kann, ob die Suche sinnvolle
# Treffer liefert.
#
# Ablauf:
#   1. tickets_clean.json einlesen
#   2. Tickets grob nach Sprache aufteilen (CN / DE / EN)
#   3. Pro Sprache ca. 33 Tickets zufaellig auswaehlen
#   4. Ergebnis als data/validation_pool.json speichern

import os
import json
import random
from pathlib import Path
from dotenv import load_dotenv

# .env im Projektroot laden (3 Ebenen hoch)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Gleicher Output-Ordner wie step1_extract.py — liest dessen Ergebnis ein.
BASE = Path(os.environ.get("PIPELINE_OUTPUT_DIR") or Path(__file__).resolve().parent / "output").resolve()
(BASE / "data").mkdir(parents=True, exist_ok=True)

with open(BASE / "data" / "tickets_clean.json", encoding="utf-8") as f:
    daten = json.load(f)

alle_tickets = daten["tickets"]
print("Tickets im clean-File:", len(alle_tickets))


def grob_sprache(text):
    # Einfache Heuristik — fuer die Pool-Verteilung reicht das.
    cjk = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    if cjk > 10:
        return "CN"
    text_lower = text.lower()
    de_marker = ['die ', 'der ', 'das ', 'und ', 'mit ', 'bitte', 'ich ', 'nicht']
    if any(m in text_lower for m in de_marker):
        return "DE"
    return "EN"


# Nach Sprache gruppieren
nach_sprache = {"CN": [], "DE": [], "EN": []}
for t in alle_tickets:
    sprache = grob_sprache(t["combined_text"])
    nach_sprache[sprache].append(t)

print("\nSprachverteilung insgesamt (grobe Heuristik):")
for s, lst in nach_sprache.items():
    print(" ", s + ":", len(lst))

# Pro Sprache max. 34 Tickets auswaehlen (ergibt total ~100)
random.seed(42)
pool = []
for sprache, tickets in nach_sprache.items():
    n = min(34, len(tickets))
    stichprobe = random.sample(tickets, n)
    for t in stichprobe:
        eintrag = dict(t)
        eintrag["detected_lang"] = sprache
        pool.append(eintrag)

pool_ids = {t["ticket_id"] for t in pool}

output = {
    "count":      len(pool),
    "ticket_ids": sorted(pool_ids),
    "tickets":    pool,
}

out_path = str(BASE / "data" / "validation_pool.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print("\n=== Validation Pool ===")
print("Gesamt:", len(pool), "Tickets")
for sprache in ["CN", "DE", "EN"]:
    n = sum(1 for t in pool if t["detected_lang"] == sprache)
    print(" ", sprache + ":", n)
print("\n→", out_path)
