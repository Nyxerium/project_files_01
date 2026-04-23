# step2_vectorize.py
# Nimmt den Output aus Schritt 1 und berechnet fuer jedes Ticket einen Embedding-Vektor,
# der dann in PostgreSQL gespeichert wird.
#
# Ablauf:
#   1. tickets_clean.json einlesen, Validation-Pool-IDs ausschliessen
#   2. PostgreSQL-Tabelle anlegen falls noch nicht vorhanden
#   3. Bereits embedded Tickets ueberspringen (damit man bei Abbruch weitermachen kann)
#   4. Batch-weise Embeddings via Ollama berechnen und in die DB schreiben
#   5. HNSW-Index anlegen, dann Smoke Test mit einer fixen Testquery

import os
import json
import time
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv
import psycopg2
from psycopg2.extras import execute_values
import ollama

# .env im Projektroot (3 Ebenen hoch) — gemeinsame Config fuer Backend und Scripts.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

# Output-Ordner aus .env ODER Default: "output" neben dem Script.
BASE = Path(os.environ.get("PIPELINE_OUTPUT_DIR") or Path(__file__).resolve().parent / "output").resolve()
(BASE / "data").mkdir(parents=True, exist_ok=True)
(BASE / "results").mkdir(parents=True, exist_ok=True)
(BASE / "docs").mkdir(parents=True, exist_ok=True)

pg_config = {
    "host":     os.environ["PG_HOST"],
    "port":     int(os.environ.get("PG_PORT", 5432)),
    "dbname":   os.environ["PG_DATABASE"],
    "user":     os.environ["PG_USER"],
    "password": os.environ["PG_PASSWORD"],
}

MODEL      = "bge-m3"
BATCH_SIZE = 16

# ─── Validation Pool laden ─────────────────────────────────────────────────

with open(str(BASE / "data" / "validation_pool.json"), encoding="utf-8") as f:
    pool_data = json.load(f)
EXCLUDED_IDS = set(pool_data["ticket_ids"])
print("Validation Pool:", len(EXCLUDED_IDS), "Tickets (werden uebersprungen)")

# ─── Input einlesen ───────────────────────────────────────────────────────

with open(str(BASE / "data" / "tickets_clean.json"), encoding="utf-8") as f:
    tickets = json.load(f)["tickets"]
print("Tickets im clean-File:", len(tickets))


# ─── Schema anlegen ───────────────────────────────────────────────────────

# embedding NOT NULL: der INSERT passiert erst nachdem der Vektor erfolgreich
# berechnet wurde. Abgebrochene Batches hinterlassen deshalb keine halb-fertigen Zeilen.
create_sql = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS tickets (
    id            SERIAL PRIMARY KEY,
    ticket_id     INTEGER      NOT NULL UNIQUE,
    ticket_number VARCHAR(25)  NOT NULL,
    title         TEXT         NOT NULL,
    queue_name    VARCHAR(200),
    branch        VARCHAR(200),
    customer_id   VARCHAR(200),
    create_time   TIMESTAMP    NOT NULL,
    combined_text TEXT         NOT NULL,
    article_ids   INTEGER[],
    embedding     vector(1024) NOT NULL
);
"""

conn = psycopg2.connect(**pg_config)
with conn.cursor() as cur:
    cur.execute(create_sql)
conn.commit()
print("Schema OK")


# ─── Schon erledigte Tickets pruefen (Wiederaufnahme) ─────────────────────

with conn.cursor() as cur:
    cur.execute("SELECT ticket_id FROM tickets WHERE embedding IS NOT NULL")
    schon_erledigt = {r[0] for r in cur.fetchall()}

print("Bereits embedded:    ", len(schon_erledigt))

zu_verarbeiten = [
    t for t in tickets
    if t["ticket_id"] not in EXCLUDED_IDS
    and t["ticket_id"] not in schon_erledigt
]
print("Zu verarbeiten jetzt:", len(zu_verarbeiten))


# ─── Batch-Embedding + Insert ─────────────────────────────────────────────

stats = {
    "embedded":     0,
    "errors":       0,
    "batches":      0,
    "total_time_s": 0.0,
}

start_total = time.perf_counter()

for i in range(0, len(zu_verarbeiten), BATCH_SIZE):
    batch = zu_verarbeiten[i:i + BATCH_SIZE]
    texte = [t["combined_text"] for t in batch]

    try:
        t0 = time.perf_counter()
        # num_gpu=0 erzwingt CPU-Inferenz fuer BGE-M3.
        # Grund: GPU-Inferenz auf der Quadro T1000 produziert NaN-Werte im Vektor-Output
        # (getestet mit Ollama 0.17.4). Snowflake Arctic Embed 2.0 ist nicht betroffen.
        resp = ollama.embed(model=MODEL, input=texte, options={"num_gpu": 0})
        elapsed = time.perf_counter() - t0
        embeddings = resp["embeddings"]
        stats["total_time_s"] += elapsed

        rows = []
        for ticket, vector in zip(batch, embeddings):
            art_ids_pg = "{" + ",".join(str(x) for x in ticket["article_ids"]) + "}"
            vec_pg     = "[" + ",".join(str(x) for x in vector) + "]"
            rows.append((
                ticket["ticket_id"],
                ticket["ticket_number"],
                ticket["title"],
                ticket["queue_name"],
                ticket["branch"],
                ticket["customer_id"],
                ticket["create_time"],
                ticket["combined_text"],
                art_ids_pg,
                vec_pg,
            ))

        with conn.cursor() as cur:
            execute_values(cur, """
                INSERT INTO tickets
                    (ticket_id, ticket_number, title, queue_name, branch,
                     customer_id, create_time, combined_text, article_ids, embedding)
                VALUES %s
                ON CONFLICT (ticket_id) DO UPDATE SET
                    embedding     = EXCLUDED.embedding,
                    combined_text = EXCLUDED.combined_text
            """, rows,
            template="(%s,%s,%s,%s,%s,%s,%s,%s,%s::integer[],%s::vector)")
        conn.commit()

        stats["embedded"] += len(batch)
        stats["batches"]  += 1

    except Exception as e:
        stats["errors"] += len(batch)
        ts = datetime.now().isoformat(timespec="seconds")
        with open(str(BASE / "docs" / "findings.txt"), "a", encoding="utf-8") as f:
            f.write("[" + ts + "] [ERROR] Batch fehlgeschlagen bei index "
                    + str(i) + " (" + str(len(batch)) + " tickets): " + str(e) + "\n")

    # Progress alle 10 Batches ausgeben
    if stats["batches"] % 10 == 0 and stats["embedded"] > 0:
        ms_pro_ticket = (stats["total_time_s"] / stats["embedded"]) * 1000
        print("  Batch", stats["batches"], "|",
              stats["embedded"], "/", len(zu_verarbeiten),
              "| Ø", round(ms_pro_ticket, 0), "ms/Ticket |",
              "Fehler:", stats["errors"])

gesamt_zeit = time.perf_counter() - start_total
print("\nEmbedding fertig in", round(gesamt_zeit / 60, 1), "Minuten")
print("Embedded:", stats["embedded"], "|  Fehler:", stats["errors"])


# ─── HNSW Index anlegen ───────────────────────────────────────────────────

print("\nHNSW Index wird angelegt (kann ein paar Minuten dauern)...")
with conn.cursor() as cur:
    t0 = time.perf_counter()
    cur.execute("""
        CREATE INDEX IF NOT EXISTS idx_tickets_embedding_hnsw
        ON tickets USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
    conn.commit()
    print("HNSW Index fertig in", round(time.perf_counter() - t0, 1), "Sekunden")


# ─── Smoke Test ───────────────────────────────────────────────────────────

TEST_QUERY = "Bestellung nicht uebertragen ULU Fehler"
print("\n=== Smoke Test ===")
print("Query:", TEST_QUERY)

resp = ollama.embed(model=MODEL, input=TEST_QUERY, options={"num_gpu": 0})
q_vec = "[" + ",".join(str(x) for x in resp["embeddings"][0]) + "]"

with conn.cursor() as cur:
    cur.execute("SELECT COUNT(*) FROM tickets WHERE embedding IS NOT NULL")
    total_vektorisiert = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM tickets WHERE embedding IS NULL")
    fehlt = cur.fetchone()[0]

    cur.execute("""
        SELECT ticket_number, queue_name,
               ROUND((1 - (embedding <=> %s::vector))::numeric, 4) AS similarity
        FROM tickets
        ORDER BY embedding <=> %s::vector
        LIMIT 3
    """, (q_vec, q_vec))
    top3 = cur.fetchall()

print("\nTickets mit Vektor:   ", total_vektorisiert)
print("Tickets ohne Vektor:  ", fehlt)
print("\nTop 3:")
for r in top3:
    print("  ", r[0], "|", r[1], "| Similarity:", r[2])

conn.close()


# ─── Stats-File schreiben ─────────────────────────────────────────────────

s2_stats = {
    "model":                     MODEL,
    "num_gpu":                   0,
    "batch_size":                BATCH_SIZE,
    "total_vectorized":          total_vektorisiert,
    "missing_vectors":           fehlt,
    "validation_pool_excluded":  len(EXCLUDED_IDS),
    "errors":                    stats["errors"],
    "batches":                   stats["batches"],
    "avg_embed_time_ms":         round((stats["total_time_s"] / stats["embedded"] * 1000), 1) if stats["embedded"] else None,
    "total_runtime_min":         round(gesamt_zeit / 60, 1),
    "index":                     "HNSW m=16 ef_construction=64 vector_cosine_ops",
    "smoke_test_query":          TEST_QUERY,
    "smoke_test_top3":           [
        {"ticket": r[0], "queue": r[1], "similarity": float(r[2])} for r in top3
    ],
    "timestamp":                 datetime.now().isoformat(timespec="seconds"),
}

with open(str(BASE / "results" / "s2_stats.json"), "w", encoding="utf-8") as f:
    json.dump(s2_stats, f, indent=2, ensure_ascii=False)

print("\n→ results/s2_stats.json geschrieben")

assert fehlt == 0, "Es fehlen Embeddings!"
print("\nS2 Validierung OK.")
