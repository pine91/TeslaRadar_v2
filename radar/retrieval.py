import json
import os
import uuid
from pathlib import Path

from langchain_openai import OpenAIEmbeddings
from qdrant_client import AsyncQdrantClient, models

from radar.evidence import hybrid_order

COLLECTION = "teslaradar_policy_qwen3_06"
POLICIES = Path(__file__).parent / "policies.json"


async def retrieve(documents: list[dict], query: str, inline: bool = False) -> list[dict]:
    embedding = OpenAIEmbeddings(
        model=os.getenv("EMBED_MODEL", "qwen3-embedding:0.6b"),
        base_url=os.getenv("EMBED_URL", "http://127.0.0.1:11434/v1"),
        api_key="local", check_embedding_ctx_length=False, chunk_size=16, request_timeout=90,
    )
    candidates = json.loads(POLICIES.read_text(encoding="utf-8-sig")) + documents
    ids = [str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(item, sort_keys=True))) for item in candidates]
    client = AsyncQdrantClient(location=":memory:") if inline else AsyncQdrantClient(
        url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"), timeout=20
    )
    try:
        vector = await embedding.aembed_query(query)
        if not await client.collection_exists(COLLECTION):
            await client.create_collection(COLLECTION, vectors_config=models.VectorParams(
                size=len(vector), distance=models.Distance.COSINE
            ))
        indexed = {str(point.id) for point in await client.retrieve(COLLECTION, ids, with_payload=False)}
        missing = [(point_id, item) for point_id, item in zip(ids, candidates) if point_id not in indexed]
        if missing:
            vectors = await embedding.aembed_documents([
                f'{item["category"]} {item["title"]} {item.get("summary", "")}' for _, item in missing
            ])
            await client.upsert(COLLECTION, [
                models.PointStruct(id=point_id, vector=vector, payload=item)
                for (point_id, item), vector in zip(missing, vectors)
            ])
        output = []
        for group in (ids[:len(candidates) - len(documents)], ids[len(candidates) - len(documents):]):
            if group:
                response = await client.query_points(
                    COLLECTION, query=vector, query_filter=models.Filter(
                        must=[models.HasIdCondition(has_id=group)]
                    ), limit=min(16, len(group)), with_payload=True
                )
                by_id = {point_id: item for point_id, item in zip(ids, candidates)}
                group_rows = {point_id: by_id[point_id] for point_id in group}
                order = hybrid_order(group_rows, [str(hit.id) for hit in response.points], query)
                output.extend(group_rows[point_id] for point_id in order[:8])
        return output
    finally:
        await client.close()
