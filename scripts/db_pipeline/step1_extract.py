# step1_extract.py
# Liest alle relevanten Tickets aus der OTOBO-Datenbank und bereitet den Text
# fuer die Vektorisierung vor.
#
# Ablauf:
#   1. Verbindung zur MySQL-Datenbank, Tickets aus den letzten 36 Monaten laden
#      (HR-Queues und System-Auto-Replies ausgeschlossen)
#   2. Jeden Article-Body einzeln bereinigen (Disclaimer, Forward-Header, Zitate usw.)
#   3. Laengenfilter auf den ersten Article anwenden (>= 30 Zeichen, bei CJK >= 5)
#   4. Titel + alle bereinigten Articles pro Ticket zusammenfuehren (combined_text)
#   5. Ergebnis nach data/tickets_clean.json schreiben + kurze Validierung

import os
import re
import json
import random
from pathlib import Path
from datetime import datetime
from collections import defaultdict, OrderedDict
from dotenv import load_dotenv
import mysql.connector

# .env liegt im Projektroot (3 Ebenen ueber diesem Script).
# So haben Backend und Scripts EINE gemeinsame Konfigurationsquelle.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Output-Ordner aus .env ODER Default: "output" neben diesem Script.
BASE = Path(os.environ.get("PIPELINE_OUTPUT_DIR") or Path(__file__).resolve().parent / "output").resolve()
(BASE / "data").mkdir(parents=True, exist_ok=True)
(BASE / "results").mkdir(parents=True, exist_ok=True)
(BASE / "docs").mkdir(parents=True, exist_ok=True)

db_config = {
    "host":     os.environ["MYSQL_HOST"],
    "port":     int(os.environ.get("MYSQL_PORT", 3306)),
    "user":     os.environ["MYSQL_USER"],
    "password": os.environ["MYSQL_PASSWORD"],
    "database": os.environ["MYSQL_DATABASE"],
    "charset":  "utf8mb4",
}

# Queues 16, 23, 24, 25, 26, 33 sind HR-sensibel oder TimeRocket — kein Scope
EXCLUDED_QUEUES = [16, 23, 24, 25, 26, 33]
MIN_LENGTH_LATIN = 30
MIN_LENGTH_CJK   = 5


# ─── Bereinigungsfunktionen ────────────────────────────────────────────────

def ist_meist_cjk(text):
    # Nur wenn mehr als die Haelfte der nicht-Whitespace-Zeichen CJK sind,
    # wenden wir die lockere 5-Zeichen-Schwelle an.
    nicht_whitespace = [c for c in text if not c.isspace()]
    if not nicht_whitespace:
        return False
    cjk = 0
    for c in nicht_whitespace:
        if '\u4e00' <= c <= '\u9fff' or '\u3400' <= c <= '\u4dbf':
            cjk += 1
    return cjk > 0.5 * len(nicht_whitespace)


def bereinige_article(text):
    # Bereinigt einen einzelnen Article-Body.
    # Reihenfolge ist wichtig: erst Disclaimer weg, dann Forward-Header, dann Zitate.
    if not text:
        return ""

    # TESTEX-Disclaimer am Ende abschneiden (10+ Bindestriche als Trenner)
    text = re.split(r'-{10,}', text)[0]

    # Eingebettete Forward-Header entfernen (wenn Agents Mails weiterleiten)
    text = re.split(
        r'\n(From:|Von:|Sent:|Gesendet:|-----Original)',
        text, maxsplit=1
    )[0]

    zeilen = text.splitlines()

    # Reply-Zitate rausfiltern (Zeilen die mit > anfangen)
    zeilen = [z for z in zeilen if not z.strip().startswith('>')]

    # URL-Referenz-Zeilen rausfiltern (z.B. [1] https://...)
    zeilen = [z for z in zeilen if not re.match(r'^\s*\[\d+\]\s*https?://', z)]

    # Standard-Footer-Zeile entfernen
    zeilen = [z for z in zeilen
              if 'consider the environment before printing' not in z.lower()]

    text = '\n'.join(zeilen)

    # Mehrfach-Leerzeilen auf maximal zwei reduzieren
    text = re.sub(r'\n{3,}', '\n\n', text)

    return text.strip()


def laenge_ok(text):
    if ist_meist_cjk(text):
        return len(text) >= MIN_LENGTH_CJK
    return len(text) >= MIN_LENGTH_LATIN


# ─── Extraktion ────────────────────────────────────────────────────────────

excl_str = ",".join(str(q) for q in EXCLUDED_QUEUES)

main_sql = """
SELECT
    t.id          AS ticket_id,
    t.tn          AS ticket_number,
    t.title       AS title,
    q.name        AS queue_name,
    t.customer_id AS customer_id,
    t.create_time AS create_time,
    a.id          AS article_id,
    adm.a_body    AS body
FROM ticket t
JOIN queue q             ON q.id         = t.queue_id
JOIN article a           ON a.ticket_id  = t.id
JOIN article_data_mime adm ON adm.article_id = a.id
WHERE t.queue_id NOT IN (""" + excl_str + """)
  AND a.article_sender_type_id != 2
  AND adm.a_body IS NOT NULL
  AND t.create_time >= DATE_SUB(NOW(), INTERVAL 36 MONTH)
ORDER BY t.id ASC, a.id ASC
"""

print("Starte MySQL-Extraktion...")
conn = mysql.connector.connect(**db_config)
cursor = conn.cursor(dictionary=True)
cursor.execute("SET SESSION group_concat_max_len = 1000000;")
cursor.execute(main_sql)
rows = cursor.fetchall()
print("  ", len(rows), "Article-Rows geladen")

# Branch-Feld aus Dynamic Fields (optional, kann in manchen Systemen fehlen)
branch_map = {}
try:
    cursor.execute("""
        SELECT tdf.object_id AS ticket_id, tdf.value_text AS branch
        FROM dynamic_field_value tdf
        JOIN dynamic_field df ON df.id = tdf.field_id
        WHERE df.name = 'Branch' AND tdf.value_text IS NOT NULL
    """)
    for r in cursor.fetchall():
        branch_map[r["ticket_id"]] = r["branch"]
    print("  Branch-Feld gefunden:", len(branch_map), "Tickets haben einen Branch-Wert")
except Exception as e:
    ts = datetime.now().isoformat(timespec="seconds")
    with open(str(BASE / "docs" / "findings.txt"), "a", encoding="utf-8") as f:
        f.write("[" + ts + "] [SCHEMA] Branch-Feld nicht gefunden: " + str(e) + "\n")

cursor.close()
conn.close()


# ─── Gruppieren + Bereinigen + Konkatenieren ───────────────────────────────

# Pro Ticket: Articles in Reihenfolge sammeln (SQL liefert bereits nach a.id ASC).
# Der Laengenfilter greift auf den ersten Article (niedrigste article_id).
# Der combined_text fuer das spaetere Embedding enthaelt Titel + alle Articles.

ticket_articles = defaultdict(list)
ticket_meta = OrderedDict()

for row in rows:
    tid = row["ticket_id"]
    if tid not in ticket_meta:
        ticket_meta[tid] = {
            "ticket_id":     tid,
            "ticket_number": row["ticket_number"],
            "title":         (row["title"] or "").strip(),
            "queue_name":    row["queue_name"] or "",
            "branch":        branch_map.get(tid),
            "customer_id":   row["customer_id"] or "",
            "create_time":   str(row["create_time"]),
        }
    bereinigt = bereinige_article(row["body"])
    # Auch leere bereinigte Bodies anhaengen, damit der Index des ersten Articles stimmt
    ticket_articles[tid].append((row["article_id"], bereinigt))

# Tickets zusammenbauen
stats = {
    "raw_article_rows":       len(rows),
    "raw_tickets":            len(ticket_meta),
    "filtered_no_articles":   0,
    "filtered_first_short":   0,
    "final_count":            0,
    "timestamp":              datetime.now().isoformat(timespec="seconds"),
}

tickets_clean = []

for tid, meta in ticket_meta.items():
    articles = ticket_articles.get(tid, [])
    if not articles:
        stats["filtered_no_articles"] += 1
        continue

    # Laengenfilter auf den ersten Article (ohne Titel)
    erster_body = articles[0][1]
    if not laenge_ok(erster_body):
        stats["filtered_first_short"] += 1
        continue

    # Leere bereinigte Articles weglassen beim Konkatenieren
    bodies_nicht_leer = [(aid, body) for aid, body in articles if body]
    bodies_text = "\n\n".join(body for _, body in bodies_nicht_leer)

    titel = meta["title"]
    if titel:
        combined = titel + "\n\n" + bodies_text
    else:
        combined = bodies_text

    meta["combined_text"]        = combined
    meta["article_ids"]          = [aid for aid, _ in bodies_nicht_leer]
    meta["char_length"]          = len(combined)
    meta["first_article_length"] = len(erster_body)
    tickets_clean.append(meta)

stats["final_count"] = len(tickets_clean)

# Ausgabe schreiben
output_path = str(BASE / "data" / "tickets_clean.json")
with open(output_path, "w", encoding="utf-8") as f:
    json.dump({"meta": stats, "tickets": tickets_clean}, f,
              ensure_ascii=False, indent=2)

# Stats ergaenzen
stats_path = str(BASE / "results" / "s1_stats.json")
try:
    with open(stats_path, "r", encoding="utf-8") as f:
        existing = json.load(f)
except FileNotFoundError:
    existing = {}
existing["extraction"] = stats
with open(stats_path, "w", encoding="utf-8") as f:
    json.dump(existing, f, indent=2, ensure_ascii=False)

print("\n=== Extraktions-Statistik ===")
print("Roh-Rows aus MySQL:             ", stats["raw_article_rows"])
print("Roh-Tickets vor Filter:         ", stats["raw_tickets"])
print("Gefiltert (keine Articles):     ", stats["filtered_no_articles"])
print("Gefiltert (Article 1 zu kurz):  ", stats["filtered_first_short"])
print("Final:                          ", stats["final_count"])
print("\n→", output_path)


# ─── Validierung ────────────────────────────────────────────────────────────

print("\n=== Validierung ===")

# Stichprobe: 3 zufaellige Tickets anzeigen
random.seed(42)
for t in random.sample(tickets_clean, 3):
    print("\n", t["ticket_number"], "|", t["queue_name"], "|", t["char_length"], "Zeichen")
    print(" ", t["combined_text"][:200].replace("\n", " / ") + "...")

# Laengenverteilung
buckets = {"<30": 0, "30-99": 0, "100-499": 0, "500+": 0}
for t in tickets_clean:
    l = t["char_length"]
    if l < 30:     buckets["<30"] += 1
    elif l < 100:  buckets["30-99"] += 1
    elif l < 500:  buckets["100-499"] += 1
    else:          buckets["500+"] += 1

print("\nLaengenverteilung im Output:")
for k, v in buckets.items():
    prozent = 100 * v / len(tickets_clean) if tickets_clean else 0
    print("  " + k.rjust(8) + ":", v, "(" + str(round(prozent, 1)) + "%)")

# Sicherstellen dass kein Ticket den Filter unterlaufen hat
verletzungen = 0
for t in tickets_clean:
    if t["first_article_length"] < MIN_LENGTH_CJK:
        verletzungen += 1

print("\nErste-Article-Laenge (Minimum in Output):")
min_first = min(t["first_article_length"] for t in tickets_clean) if tickets_clean else 0
print("  kleinste erste-Article-Laenge:", min_first)
print("  Tickets mit erste-Article < 5 (SOLLTE 0):", verletzungen)

assert verletzungen == 0, "Laengenfilter hat Article-1 unter 5 Zeichen durchgelassen!"
print("\nValidierung OK.")
