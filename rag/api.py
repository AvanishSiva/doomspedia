from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
import time, httpx, os
from fastapi.responses import JSONResponse
from graph import ask as graph_ask

from load import get_client
from load_v2 import COLLECTION_V2
from search import EMBED_MODEL

from llm import LLM_ERRORS, MODEL, OLLAMA_MODEL, PROVIDER

from datetime import datetime, timezone
from limits import DAILY_LIMIT, InMemoryStore, check_limit

import logging
import cache

app = FastAPI(title="Doomespedia API")
store = InMemoryStore()
log = logging.getLogger("api")
try:
    cache.ensure_cache_collection()
except Exception as e: 
    log.warning("could not create the answer cache collection: %r", e)

#Base Models

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    after: int | None = Field(
        default = None,
        ge = 1,
        description = "Only consider chunks with release_order >= this value"
    )
class Citation(BaseModel):
    n : int
    page_title : str | None
    source_url : str | None


class Chunk(BaseModel):
    n: int
    page_title: str | None
    section_heading: str | None
    text: str
    score: float
    url: str | None


class Timings(BaseModel):
    route: int
    retrieve: int
    generate: int
    total: int


class AskResponse(BaseModel):
    answer: str
    tool: str
    citations: list[Citation]
    chunks: list[Chunk]
    timings_ms: Timings
    cached: bool = False




#Endpoints

@app.post('/ask', response_model=AskResponse)
def ask(request: AskRequest, http: Request, x_recruiter_token: str | None = Header(default = None)) -> AskResponse:

    limit = check_limit(store, ip=client_ip(http), token=x_recruiter_token)
    if not limit.allowed:
        return limited_response(limit.reset_at)

    start_timer = time.perf_counter()

    try:
        hit, vector = cache.lookup(request.question, request.after)
    except Exception as e:
        log.warning("cache lookup failed: %r", e)
        hit, vector = None, None

    if hit:
        return AskResponse(
            answer=hit["answer"],
            cached=True,
            tool=hit["tool"],
            citations=[Citation(**c) for c in hit["citations"]],
            chunks=[],
            timings_ms=Timings(route=0, retrieve=0, generate=0,
                               total=round((time.perf_counter() - start_timer) * 1000)),
        )

    try:
        result = graph_ask(request.question, after=request.after)
    except LLM_ERRORS as e:
        raise HTTPException(status_code=503, detail=f"Model service unavailable: {e}")

    total_time = round((time.perf_counter() - start_timer) * 1000)

    chunks =[
        Chunk(
            n =i,
            page_title = hit.payload.get("page_title"),
            section_heading = hit.payload.get("section_heading"),
            text = hit.payload.get("text"),
            score = hit.score,
            url = hit.payload.get("source_url")
        )
        for i, hit in enumerate(result["hits"], start=1)
    ]

    citations = [   
        Citation(
            n = c["n"],
            page_title = c.get("page_title"),
            source_url = c.get("source_url")
        )
        for c in result["citations"]
    ]

    if vector is not None and not result.get("dont_know"):
        try:
            cache.store(request.question, request.after, vector, result["answer"],
                        [c.model_dump() for c in citations], result["tool"])
        except Exception as e:
            log.warning("cache store failed: %r", e)

    timings = result["timings"]
    return AskResponse(
        answer = result["answer"],
        tool = result["tool"],
        citations = citations,
        chunks = chunks,
        timings_ms = Timings(
            route = timings.get("route_ms", 0),
            retrieve = timings.get("retrieve_ms", 0),
            generate = timings.get("generate_ms", 0),
            total = total_time
        )
    )


@app.get("/health")
def health_check():
    checks = {"qdrant": check_qdrant(), "ollama": check_ollama(), "llm": check_llm()}
    ok = all(c["ok"] for c in checks.values())
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "checks": checks},
    )




#helper functions
def check_qdrant() -> dict:
    try:
        info = get_client().get_collection(COLLECTION_V2)
        return {"ok": True, "collection": COLLECTION_V2, "points": info.points_count}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def check_ollama() -> dict:
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
    try:
        r = httpx.get(f"{url}/api/tags", timeout=5)
        r.raise_for_status()
        installed = {m["name"] for m in r.json().get("models", [])}
        needed = {EMBED_MODEL} | ({OLLAMA_MODEL} if PROVIDER == "ollama" else set())        
        missing = [m for m in needed if not any(n == m or n.startswith(m + ":") for n in installed)]
        return {"ok": not missing, "missing_models": missing}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def check_llm() -> dict:
    # Only checks the key is configured; a real call per health check would cost money.
    if PROVIDER == "anthropic":
        ok = bool(os.environ.get("ANTHROPIC_API_KEY"))
        return {"ok": ok, "provider": PROVIDER, "model": MODEL, **({} if ok else {"error": "ANTHROPIC_API_KEY not set"})}
    return {"ok": True, "provider": PROVIDER, "model": MODEL}

def limited_response(reset_at) -> JSONResponse:
    seconds = max(int((reset_at - datetime.now(timezone.utc)).total_seconds()), 1)
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(seconds)},
        content={
            "limited": True,
            "message": f"You've used today's {DAILY_LIMIT} free questions. Come back after the reset, ",
            "reset_at": reset_at.isoformat(),
        },
    )

def client_ip(http: Request) -> str:
    """The caller's IP, for the daily limit.

    TODO(#9): behind API Gateway/CloudFront this is the proxy's IP, so everyone would share one
    counter. Use the platform's source IP instead (on Lambda: event requestContext.http.sourceIp).
    Never trust X-Forwarded-For from the client: anyone can set it.
    """
    return http.client.host if http.client else "unknown"