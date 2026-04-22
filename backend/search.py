import logging
from typing import Optional
from pydantic import BaseModel, Field
from fastapi import HTTPException
from psycopg import connect
from pgvector.psycopg import register_vector
from ollama import Client
from config import (
	DATABASE_URL, OLLAMA_URL, EMBEDDING_MODEL,
	SIMILARITY_THRESHOLD, QUERY_MIN_LENGTH, QUERY_MAX_LENGTH,
	TOP_N, MAX_RESULTS, MSG_SERVICE_UNAVAILABLE,
)

logger = logging.getLogger("search")

OTOBO_URL_PREFIX = "https://ticket.testex.com/otobo/index.pl?Action=AgentTicketZoom;TicketID="

# Länge des Vorschautexts, der an das Frontend gesendet wird
PREVIEW_LENGTH = 140


class SearchRequest(BaseModel):
	query: str = Field(min_length=QUERY_MIN_LENGTH, max_length=QUERY_MAX_LENGTH)


class TicketResult(BaseModel):
	ticket_id: int
	ticket_nr: str
	title: str
	queue: Optional[str]
	created_on: str
	created_by: Optional[str] = None
	branch: Optional[str] = None
	score_pct: int
	otobo_url: str
	preview: str
	combined_text: str


class SearchResponse(BaseModel):
	no_match: bool
	threshold_pct: int
	total_matches: int
	top_results: list[TicketResult]
	more_results: list[TicketResult]


def get_embedding(text: str) -> list:
	try:
		client = Client(host=OLLAMA_URL)
		# num_gpu=0: CPU-Inferenz erzwingen — verhindert NaN-Bug auf Quadro T1000
		response = client.embed(model=EMBEDDING_MODEL, input=text, options={"num_gpu": 0})
		return response["embeddings"][0]
	except Exception as error:
		logger.error("Ollama call failed: %s", error)
		raise HTTPException(status_code=503, detail=MSG_SERVICE_UNAVAILABLE)


def query_similar_tickets(query_vector: list) -> list:
	conn = None
	try:
		conn = connect(DATABASE_URL)
		register_vector(conn)

		sql = """
			SELECT
				ticket_id,
				ticket_number,
				title,
				queue_name,
				branch,
				customer_id,
				create_time,
				combined_text,
				embedding <=> %s::vector AS distance
			FROM tickets
			ORDER BY distance ASC
			LIMIT %s
		"""

		with conn.cursor() as cursor:
			cursor.execute(sql, (query_vector, MAX_RESULTS))
			rows = cursor.fetchall()
			columns = [desc[0] for desc in cursor.description]

		return [dict(zip(columns, row)) for row in rows]

	except Exception as error:
		logger.error("Database query failed: %s", error)
		raise HTTPException(status_code=503, detail=MSG_SERVICE_UNAVAILABLE)

	finally:
		if conn is not None:
			conn.close()


def distance_to_similarity_pct(distance: float) -> int:
	similarity = 1 - distance
	return round(max(similarity, 0) * 100)


def build_ticket_result(row: dict, pct: int) -> TicketResult:
	combined = row["combined_text"] or ""
	return TicketResult(
		ticket_id=row["ticket_id"],
		ticket_nr=row["ticket_number"],
		title=row["title"],
		queue=row["queue_name"],
		created_on=row["create_time"].isoformat(),
		created_by=row.get("customer_id"),
		branch=row.get("branch"),
		score_pct=pct,
		otobo_url=OTOBO_URL_PREFIX + str(row["ticket_id"]),
		preview=combined[:PREVIEW_LENGTH],
		combined_text=combined,
	)


def perform_search(query_text: str) -> SearchResponse:
	query_vector = get_embedding(query_text)
	rows = query_similar_tickets(query_vector)
	threshold_pct = round(SIMILARITY_THRESHOLD * 100)

	if not rows:
		logger.info("No tickets in database (unexpected)")
		return SearchResponse(
			no_match=True,
			threshold_pct=threshold_pct,
			total_matches=0,
			top_results=[],
			more_results=[],
		)

	matched = []
	for row in rows:
		pct = distance_to_similarity_pct(row["distance"])
		if pct >= threshold_pct:
			matched.append((row, pct))

	if not matched:
		best_pct = distance_to_similarity_pct(rows[0]["distance"])
		logger.info("No match - best similarity %d%% below threshold %d%%", best_pct, threshold_pct)
		return SearchResponse(
			no_match=True,
			threshold_pct=threshold_pct,
			total_matches=0,
			top_results=[],
			more_results=[],
		)

	top_pairs = matched[:TOP_N]
	more_pairs = matched[TOP_N:]

	top_results = [build_ticket_result(row, pct) for row, pct in top_pairs]
	more_results = [build_ticket_result(row, pct) for row, pct in more_pairs]

	total = len(matched)
	logger.info("Search returned %d matches (%d top, %d more)", total, len(top_results), len(more_results))

	return SearchResponse(
		no_match=False,
		threshold_pct=threshold_pct,
		total_matches=total,
		top_results=top_results,
		more_results=more_results,
	)
