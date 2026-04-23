# cosine_eval.py
# Vergleicht BGE-M3 und Snowflake Arctic Embed 2.0 anhand von 4 vordefinierten
# Testqueries. Fuer jede Query wird geprueft, welche der 30 Testtickets in den
# Top-3-Treffern landen und ob das den vorher definierten Erwartungen entspricht.
#
# Ablauf:
#   1. Testqueries und Ticket-Embeddings aus JSON laden
#   2. Fuer jede Query: Embedding berechnen, Cosine Similarity gegen alle Tickets
#   3. Top-5 pro Modell ausgeben, Recall gegenueber den Erwartungen berechnen
#   4. Ergebnis nach results/ap09_cosine_results.json schreiben

import os
import json, numpy as np, requests, ollama
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# .env im Projektroot laden (3 Ebenen hoch)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

BASE = Path(os.environ.get("EVAL_OUTPUT_DIR") or Path(__file__).resolve().parent / "output").resolve()
(BASE / "data").mkdir(parents=True, exist_ok=True)
(BASE / "results").mkdir(parents=True, exist_ok=True)

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")

# Arctic benoetigt diesen Prefix fuer Query-Embeddings (Hersteller-Empfehlung).
# Fuer Dokument-Embeddings (die Tickets) wird der Prefix nicht verwendet.
ARCTIC_PREFIX = "Represent this sentence for searching relevant passages: "


def cosine_sim(a, b):
    # Standardformel: Skalarprodukt geteilt durch das Produkt der Normen.
    # Ergibt einen Wert zwischen 0 (keine Aehnlichkeit) und 1 (identisch).
    a = np.array(a, dtype=np.float32)
    b = np.array(b, dtype=np.float32)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def embed_bge(text):
    # BGE-M3 via CPU (Workaround wegen NaN-Bug auf Quadro T1000)
    resp = requests.post(f"{OLLAMA_URL}/api/embed", json={
        "model": "bge-m3",
        "input": text,
        "options": {"num_gpu": 0},
        "keep_alive": "5m",
    })
    return resp.json()["embeddings"][0]


def embed_arctic(text):
    resp = ollama.embed(model="snowflake-arctic-embed2", input=text)
    return resp["embeddings"][0]


with open(str(BASE / "data" / "ap09_test_queries.json"), encoding="utf-8") as f:
    queries = json.load(f)["queries"]

with open(str(BASE / "results" / "eval_bge_m3.json"), encoding="utf-8") as f:
    bge_data = json.load(f)["results"]

with open(str(BASE / "results" / "eval_snowflake_arctic.json"), encoding="utf-8") as f:
    arctic_data = json.load(f)["results"]

output = {
    "timestamp": datetime.now().isoformat(),
    "methodik": {
        "formel":           "cos(A,B) = (A·B) / (||A|| × ||B||)",
        "wertebereich":     "0.0 (keine Aehnlichkeit) bis 1.0 (identisch) bei positiven Embeddings",
        "hinweis_pgvector": "pgvector nutzt <=> als Cosine Distance. Wertebereich dort: 0 (identisch) bis 2 (gegensaetzlich). Umrechnung: Similarity = 1 - (Distance/2).",
        "schwellenwert":    0.75,
        "bge_query_prefix":     "keiner (nicht erforderlich)",
        "arctic_query_prefix":  ARCTIC_PREFIX,
    },
    "queries": [],
}

for q in queries:
    erwartete = set(q["erwartete_treffer"])

    # BGE-M3: kein Prefix noetig
    q_vec_bge = embed_bge(q["text"])
    scores_bge = [(t["ticket_number"], t["lang"], t["queue_name"],
                   cosine_sim(q_vec_bge, t["vector"])) for t in bge_data]
    scores_bge.sort(key=lambda x: x[3], reverse=True)
    top3_bge = [s[0] for s in scores_bge[:3]]
    hits_bge = erwartete & set(top3_bge)

    # Arctic: mit Query-Prefix
    q_vec_arc = embed_arctic(ARCTIC_PREFIX + q["text"])
    scores_arc = [(t["ticket_number"], t["lang"], t["queue_name"],
                   cosine_sim(q_vec_arc, t["vector"])) for t in arctic_data]
    scores_arc.sort(key=lambda x: x[3], reverse=True)
    top3_arc = [s[0] for s in scores_arc[:3]]
    hits_arc = erwartete & set(top3_arc)

    output["queries"].append({
        "query_id":              q["id"],
        "lang":                  q["lang"],
        "kategorie":             q["kategorie"],
        "text":                  q["text"],
        "uebersetzung":          q.get("uebersetzung"),
        "erwartete_treffer":     q["erwartete_treffer"],
        "erwartete_count":       len(erwartete),

        "bge_m3_top5": [
            {"rank": i+1, "ticket": s[0], "lang": s[1], "queue": s[2],
             "similarity": round(s[3], 4)} for i, s in enumerate(scores_bge[:5])
        ],
        "bge_m3_hits_in_top3":   sorted(list(hits_bge)),
        "bge_m3_recall_top3":    f"{len(hits_bge)}/{len(erwartete)}",
        "bge_m3_erwartung_erf":  len(hits_bge) > 0,

        "arctic_top5": [
            {"rank": i+1, "ticket": s[0], "lang": s[1], "queue": s[2],
             "similarity": round(s[3], 4)} for i, s in enumerate(scores_arc[:5])
        ],
        "arctic_hits_in_top3":   sorted(list(hits_arc)),
        "arctic_recall_top3":    f"{len(hits_arc)}/{len(erwartete)}",
        "arctic_erwartung_erf":  len(hits_arc) > 0,
    })

    print(f"\n=== {q['id']} [{q['lang']}] {q['kategorie']} ===")
    print(f"Query: {q['text']}")
    print(f"Erwartet: {q['erwartete_treffer']}")
    print(f"BGE-M3  Top-3: {top3_bge}")
    print(f"  Recall: {len(hits_bge)}/{len(erwartete)} — Hits: {sorted(list(hits_bge))}")
    print(f"Arctic  Top-3: {top3_arc}")
    print(f"  Recall: {len(hits_arc)}/{len(erwartete)} — Hits: {sorted(list(hits_arc))}")

# Zusammenfassung ueber alle Queries
total_erw = sum(len(set(q["erwartete_treffer"])) for q in queries)
total_bge = sum(len(set(q["erwartete_treffer"]) & set([r["ticket"] for r in o["bge_m3_top5"][:3]]))
                for q, o in zip(queries, output["queries"]))
total_arc = sum(len(set(q["erwartete_treffer"]) & set([r["ticket"] for r in o["arctic_top5"][:3]]))
                for q, o in zip(queries, output["queries"]))

output["gesamt"] = {
    "anzahl_queries":          len(queries),
    "erwartete_treffer_total": total_erw,
    "bge_m3_recall_gesamt":    f"{total_bge}/{total_erw}",
    "arctic_recall_gesamt":    f"{total_arc}/{total_erw}",
    "bge_m3_erwartungen_erf":  sum(1 for q in output["queries"] if q["bge_m3_erwartung_erf"]),
    "arctic_erwartungen_erf":  sum(1 for q in output["queries"] if q["arctic_erwartung_erf"]),
}

with open(str(BASE / "results" / "ap09_cosine_results.json"), "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print(f"\n" + "="*70)
print(f"GESAMT")
print(f"  BGE-M3 Recall gesamt:  {total_bge}/{total_erw}")
print(f"  Arctic Recall gesamt:  {total_arc}/{total_erw}")
print(f"  BGE-M3 Queries erfuellt: {output['gesamt']['bge_m3_erwartungen_erf']}/{len(queries)}")
print(f"  Arctic Queries erfuellt: {output['gesamt']['arctic_erwartungen_erf']}/{len(queries)}")
print("="*70)
