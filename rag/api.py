from fastapi import FastAPI, Header, HTTPException, Request
from contextlib import asynccontextmanager
from pydantic import BaseModel, Field
import time, httpx, os, asyncio
from fastapi.responses import JSONResponse
from graph import ask as graph_ask

from load import get_client
from load_v2 import COLLECTION_V2

from llm import LLM_ERRORS, MODEL, OLLAMA_MODEL, PROVIDER, LLMUnavailable, llm_down

from datetime import datetime, timezone
from limits import DAILY_LIMIT, InMemoryStore, check_limit

import logging
import cache

from search import bm25_model, dense_model, rerank_model
from fastapi.responses import StreamingResponse

log = logging.getLogger("api")
@asynccontextmanager
async def lifespan(app: FastAPI):
    start = time.perf_counter()
    get_client()
    dense_model()
    bm25_model()
    rerank_model()
    try:
        cache.ensure_cache_collection()
    except Exception as e:
        log.warning("could not create the answer cache collection: %r", e)
    log.warning("warm-up done in %.1fs", time.perf_counter() - start)
    yield


app = FastAPI(title="Doomespedia API", lifespan=lifespan)
store = InMemoryStore()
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
    degraded: bool = False  # the LLM is unavailable: answers come from the cache only


RESTING_MESSAGE = ("Doomspedia's AI is resting right now, so I can only repeat answers I've already given, "
                   "and this question isn't one of them yet. Please try again later.")




#Endpoints

@app.post('/ask', response_model=AskResponse)
def ask(request: AskRequest, http: Request, x_recruiter_token: str | None = Header(default = None)) -> AskResponse:

    limit = check_limit(store, ip=client_ip(http), token=x_recruiter_token)
    if not limit.allowed:
        return limited_response(limit.reset_at)

    start_timer = time.perf_counter()

    # While the LLM is known to be down, don't even try the LLM check: exact matches only.
    if llm_down():
        return cache_only(request, start_timer)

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
    except LLMUnavailable as e:  # outage, rate limit or spend limit: never an error page
        log.warning("LLM unavailable, serving cache-only: %r", e)
        return cache_only(request, start_timer)
    except LLM_ERRORS as e:  # anything else is a bug (e.g. a 400 from a bad request): keep it loud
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

@app.get("/stream-test")
async def stream_test():
    async def events():
        for i in range(1, 4):
            yield f"data: event {i} of 3\n\n"
            if i < 3:
                await asyncio.sleep(1)
    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})


def cache_only(request: AskRequest, start_timer: float) -> AskResponse:
    """Degraded mode: an exact cache match (no LLM call), else the friendly resting message. Always 200."""
    try:
        hit, _ = cache.lookup(request.question, request.after, verify=False)
    except Exception as e:
        log.warning("cache lookup failed in cache-only mode: %r", e)
        hit = None

    total = round((time.perf_counter() - start_timer) * 1000)
    timings = Timings(route=0, retrieve=0, generate=0, total=total)
    if hit:
        return AskResponse(answer=hit["answer"], tool=hit["tool"], cached=True, degraded=True,
                           citations=[Citation(**c) for c in hit["citations"]], chunks=[], timings_ms=timings)
    return AskResponse(answer=RESTING_MESSAGE, tool="none", degraded=True,
                       citations=[], chunks=[], timings_ms=timings)


@app.get("/health")
def health_check():
    checks = {"qdrant": check_qdrant(), "llm": check_llm()}
    if PROVIDER == "ollama":
        checks["ollama"] = check_ollama()    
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
        needed = {OLLAMA_MODEL}        
        missing = [m for m in needed if not any(n == m or n.startswith(m + ":") for n in installed)]
        return {"ok": not missing, "missing_models": missing}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def check_llm() -> dict:
    # Only checks the key is configured; a real call per health check would cost money.
    down = llm_down()
    if down:  # a recent call failed: /ask is serving cache-only until the cooldown ends
        return {"ok": False, "provider": PROVIDER, "model": MODEL, "error": f"cache-only mode: {down}"}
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