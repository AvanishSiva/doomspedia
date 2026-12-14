import params  # noqa: F401  must run first: loads secrets before limits.py reads IP_SALT and RECRUITER_TOKEN
import json

from fastapi import FastAPI, Header, HTTPException, Request
from contextlib import asynccontextmanager
from pydantic import BaseModel, Field
import time, httpx, os
from fastapi.responses import JSONResponse
from graph import ask as graph_ask

from load import get_client
from load_v2 import COLLECTION_V2

from llm import LLM_ERRORS, OLLAMA_MODEL, PROVIDER, LLMUnavailable, llm_down

from datetime import datetime, timezone
from limits import DAILY_LIMIT, IP_DAILY_LIMIT, check_limit, is_recruiter, make_store, valid_client_id
import meta_capi

import logging
import cache

from search import bm25_model, dense_model, rerank_model

log = logging.getLogger("api")
logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

events = logging.getLogger("events")
events.propagate = False
_events_handler = logging.StreamHandler()
_events_handler.setFormatter(logging.Formatter("%(message)s"))
events.addHandler(_events_handler)
events.setLevel(logging.INFO)


def log_ask(response: "AskResponse", dont_know: bool = False) -> "AskResponse":
    t = response.timings_ms
    line = {"event": "ask", "tool": response.tool, "cached": int(response.cached),
            "degraded": int(response.degraded), "dont_know": int(dont_know),
            "route_ms": t.route, "retrieve_ms": t.retrieve, "generate_ms": t.generate, "total_ms": t.total}
    if not response.cached and not response.degraded:
        line["uncached_ms"] = t.total
    events.info(json.dumps(line))
    return response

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


ON_LAMBDA = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))
app = FastAPI(title="Doomspedia API", lifespan=lifespan,
              **({"docs_url": None, "redoc_url": None, "openapi_url": None} if ON_LAMBDA else {}))

MAX_BODY = 8 * 1024 


class LimitAskBody:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/ask":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > MAX_BODY:
            return await too_large(send)
        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] != "http.request":  # the client went away
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY:
                return await too_large(send)
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


async def too_large(send) -> None:
    body = json.dumps({"detail": f"Request body over {MAX_BODY} bytes"}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


class CatchErrors:
    """Turns an unhandled exception into a plain JSON 500, without re-raising. Re-raised, uvicorn drops the
    connection after its 500, and the Lambda Web Adapter then fails the *next* request on that instance
    with "client error (SendRequest)" (seen live on 13 Dec)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def tracked(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked)
        except Exception:
            log.exception("unhandled error on %s", scope.get("path"))
            if not started:
                body = b'{"detail":"Internal error"}'
                await send({"type": "http.response.start", "status": 500,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"content-length", str(len(body)).encode())]})
                await send({"type": "http.response.body", "body": body})


app.add_middleware(LimitAskBody)
app.add_middleware(CatchErrors)  # added last, so it's the outermost of ours
store = make_store()
#Base Models

class MetaFields(BaseModel):
    event_id: str = Field(max_length=64)
    fbp: str | None = Field(default=None, max_length=100)
    fbc: str | None = Field(default=None, max_length=300)
class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    meta: MetaFields | None = None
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
def ask(request: AskRequest, http: Request, x_recruiter_token: str | None = Header(default = None),
        x_skip_cache: str | None = Header(default = None),
        x_client_id: str | None = Header(default = None)) -> AskResponse:

    sent = track_search(request, http, x_client_id)              
    try:                                                         
        return answer_question(request, http, x_recruiter_token, x_skip_cache, x_client_id)
    finally:                                                     
        meta_capi.wait(sent)

def track_search(request: AskRequest, http: Request, client_id: str | None):
    if request.meta is None:                                     
        return None       
    try:                                       
        event = meta_capi.build_event("Search", request.meta.event_id, ip=client_ip(http), user_agent=http.headers.get("user-agent", ""), fbp=request.meta.fbp, fbc=request.meta.fbc, client_id=valid_client_id(client_id))
    except Exception:
        log.warning("capi: event not built")
        return None
    return meta_capi.send_async(event)                           


def answer_question(request: AskRequest, http: Request, x_recruiter_token: str | None,
                    x_skip_cache: str | None, x_client_id: str | None):

    try:
        limit = check_limit(store, ip=client_ip(http), token=x_recruiter_token, client_id=x_client_id)
    except Exception:
        # Fail open: a broken limit store (say, a missing IAM permission) must not turn every
        # question into an error page. The Console spend limit and reserved concurrency still cap cost.
        log.exception("limit store failed, letting the request through")
        limit = None
    if limit and not limit.allowed:
        events.info(json.dumps({"event": "limited", "scope": limit.scope}))
        return limited_response(limit.reset_at, limit.scope)

    skip_cache = x_skip_cache == "1" and is_recruiter(x_recruiter_token)

    start_timer = time.perf_counter()

    # While the LLM is known to be down, don't even try the LLM check: exact matches only.
    if llm_down():
        return log_ask(cache_only(request, start_timer))

    hit, vector = None, None
    if not skip_cache:  # vector stays None, so nothing is stored either
        try:
            hit, vector = cache.lookup(request.question, request.after)
        except Exception as e:
            log.warning("cache lookup failed: %r", e)

    if hit:
        return log_ask(AskResponse(
            answer=hit["answer"],
            cached=True,
            tool=hit["tool"],
            citations=[Citation(**c) for c in hit["citations"]],
            chunks=[],
            timings_ms=Timings(route=0, retrieve=0, generate=0,
                               total=round((time.perf_counter() - start_timer) * 1000)),
        ))

    try:
        result = graph_ask(request.question, after=request.after)
    except LLMUnavailable as e:  # outage, rate limit or spend limit: never an error page
        log.warning("LLM unavailable, serving cache-only: %r", e)
        return log_ask(cache_only(request, start_timer))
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
        for i, hit in enumerate(result.get("hits", []), start=1)  # the off-topic route searches nothing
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
    return log_ask(AskResponse(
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
    ), dont_know=bool(result.get("dont_know")))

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


@app.api_route("/health", methods=["GET", "POST"])
def health_check(http: Request):
    checks = {"qdrant": check_qdrant(), "llm": check_llm()}
    if PROVIDER == "ollama":
        checks["ollama"] = check_ollama()    
    ok = all(c["ok"] for c in checks.values())
    log.info("health %s: %s", http.method, "ok" if ok else "degraded")
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "checks": checks},
    )




#helper functions
def check_qdrant() -> dict:
    try:
        info = get_client().get_collection(COLLECTION_V2)
        return {"ok": True, "points": info.points_count}
    except Exception as e:
        log.warning("health: qdrant check failed: %r", e)  # details go to the logs, not to the public
        return {"ok": False}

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
        log.warning("health: cache-only mode: %s", down)
        return {"ok": False, "cache_only": True}
    if PROVIDER == "anthropic" and not os.environ.get("ANTHROPIC_API_KEY"):
        log.warning("health: ANTHROPIC_API_KEY not set")
        return {"ok": False}
    return {"ok": True}

def limited_response(reset_at, scope: str = "device") -> JSONResponse:
    seconds = max(int((reset_at - datetime.now(timezone.utc)).total_seconds()), 1)
    if scope == "network":
        message = (f"Your network has used today's {IP_DAILY_LIMIT} free questions, shared by everyone on it. "
                   "Come back after the reset at midnight UTC.")
    else:
        message = f"You've used today's {DAILY_LIMIT} free questions. Come back after the reset at midnight UTC."
    return JSONResponse(
        status_code=429,
        headers={"Retry-After": str(seconds)},
        content={
            "limited": True,
            "message": message,
            "scope": scope,
            "reset_at": reset_at.isoformat(),
        },
    )

def client_ip(http: Request) -> str:
    """The caller's IP, for the daily limit. On Lambda it comes from the request context the Web
    Adapter adds (x-amzn-request-context). X-Forwarded-For is never trusted: any client can set it."""
    raw = http.headers.get("x-amzn-request-context")
    if raw:
        try:
            context = json.loads(raw)
            ip = (context.get("http") or {}).get("sourceIp") or (context.get("identity") or {}).get("sourceIp")
            if ip:
                return ip
        except (ValueError, AttributeError):
            pass
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        # Behind the Lambda Web Adapter the socket IP is 127.0.0.1 for everyone.
        log.warning("no request context on Lambda: every caller shares one limit counter")
    return http.client.host if http.client else "unknown"
