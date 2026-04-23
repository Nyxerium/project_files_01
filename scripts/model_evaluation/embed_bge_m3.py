# embed_bge_m3.py
# Berechnet BGE-M3 Embeddings fuer alle 30 Testtickets der Modell-Evaluation.
# Das Ergebnis (Vektoren + Zeitangaben) wird als JSON gespeichert und spaeter
# fuer den Cosine-Similarity-Vergleich mit Arctic Embed 2.0 verwendet.
#
# Ablauf:
#   1. Testtickets aus data/ap09_test_tickets.json laden
#   2. Fuer jedes Ticket ein Embedding via Ollama-API berechnen
#   3. NaN-Werte im Output pruefen (als Fehler markieren, nicht abspeichern)
#   4. Ergebnis nach results/eval_bge_m3.json schreiben

import os
import time, json, requests
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# .env im Projektroot laden (3 Ebenen hoch)
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(PROJECT_ROOT / ".env")

MODEL = os.environ.get("EMBEDDING_MODEL", "bge-m3")
BASE = Path(os.environ.get("EVAL_OUTPUT_DIR") or Path(__file__).resolve().parent / "output").resolve()
(BASE / "data").mkdir(parents=True, exist_ok=True)
(BASE / "results").mkdir(parents=True, exist_ok=True)

ENDPOINT = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/") + "/api/embed"

with open(BASE / "data" / "ap09_test_tickets.json", encoding="utf-8") as f:
    tickets = json.load(f)["tickets"]

results = []
errors = []
for ticket in tickets:
    start = time.perf_counter()
    resp = requests.post(ENDPOINT, json={
        "model":      MODEL,
        "input":      ticket["body"],
        # num_gpu=0 erzwingt CPU-Inferenz.
        # GPU-Inferenz auf der Quadro T1000 produziert NaN-Werte im Vektor-Output
        # (Ollama 0.17.4). Arctic Embed 2.0 ist auf derselben GPU problemlos.
        # Workaround dokumentiert im Progress Log.
        "options":    {"num_gpu": 0},
        "keep_alive": "5m",
    })
    elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

    if resp.status_code != 200:
        errors.append({"ticket": ticket["ticket_number"], "error": resp.text[:200]})
        print(f"  [ERROR] {ticket['ticket_number']}: {resp.text[:100]}")
        continue

    vector = resp.json()["embeddings"][0]
    has_nan = any(x != x for x in vector)
    if has_nan:
        errors.append({"ticket": ticket["ticket_number"], "error": "NaN im Output"})
        print(f"  [NAN] {ticket['ticket_number']}")
        continue

    results.append({
        "ticket_number": ticket["ticket_number"],
        "ticket_id":     ticket["ticket_id"],
        "lang":          ticket["lang"],
        "queue_name":    ticket["queue_name"],
        "title":         ticket["title"],
        "model":         MODEL,
        "dims":          len(vector),
        "time_ms":       elapsed_ms,
        "body_preview":  ticket["body"][:100],
        "vector":        vector,
    })
    print(f"  {ticket['ticket_number']} ({ticket['lang']}): {len(vector)} dims | {elapsed_ms} ms")

avg_time = round(sum(r["time_ms"] for r in results) / len(results), 1)
min_time = round(min(r["time_ms"] for r in results), 1)
max_time = round(max(r["time_ms"] for r in results), 1)

with open(str(BASE / "results" / "eval_bge_m3.json"), "w", encoding="utf-8") as f:
    json.dump({
        "model":            MODEL,
        "timestamp":        datetime.now().isoformat(),
        "inferenz_modus":   "CPU (num_gpu=0)",
        "grund_cpu_modus":  "GPU-Inferenz auf Quadro T1000 produziert NaN-Werte (Ollama 0.17.4). Arctic Embed 2.0 nicht betroffen. Workaround dokumentiert im Progress Log.",
        "avg_time_ms":      avg_time,
        "min_time_ms":      min_time,
        "max_time_ms":      max_time,
        "ticket_count":     len(results),
        "dims":             results[0]["dims"] if results else 0,
        "errors":           errors,
        "results":          results
    }, f, ensure_ascii=False, indent=2)

print(f"\nBGE-M3 fertig")
print(f"  Tickets erfolgreich: {len(results)}/{len(tickets)}")
print(f"  Dimensionen: {results[0]['dims'] if results else 'n/a'}")
print(f"  Ø Zeit (CPU): {avg_time} ms | Min: {min_time} ms | Max: {max_time} ms")
print(f"  Fehler: {len(errors)}")
