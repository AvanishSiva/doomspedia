# Doomspedia

**Ask anything about the MCU before *Avengers: Doomsday*, and get a short answer with its sources.**

Live: **[doomspedia.sivaavanish.dev](https://doomspedia.sivaavanish.dev)**

<p align="center">
  <a href="https://doomspedia.sivaavanish.dev"><img src="docs/media/comic.gif" width="720" alt="Scrolling through the Doomspedia intro: three comic panels with Doom's monologue typed into caption boxes, then his rune sigil spins up and carries over to 'Doom is here. Are you ready for Doom?'"></a>
</p>

Doomspedia is a retrieval-augmented question answerer over 84 wiki pages (3,468 passages) covering the 33 releases on the road to *Doomsday*. A router picks one of three tools for each question. Every sentence in an answer cites a numbered source, and when the sources don't contain the answer it says "I don't know" rather than guess.

---

## What it looks like

| Ask a question | Answers cite their sources |
|---|---|
| <img src="docs/media/ask-answer.webp" alt="The Ask Doomspedia section: a question box, a timeline filter and the answer to 'Who is Doctor Doom?' with green numbered citations and source chips"> | <img src="docs/media/ask-captain-america.webp" alt="A misspelled question, 'who is the current caption america', answered correctly: Sam Wilson took up the shield, with citations 3 and 4"> |

The intro is a three-chapter scroll comic. Doom's sigil turns as you scroll, then fills the screen and carries over into the Ask section, where it keeps spinning behind the question box.

| Chapter I | Chapter III | The sigil |
|---|---|---|
| <img src="docs/media/comic-panel-1.webp" alt="Chapter I: Doom's armoured fist strikes an armoured foe, with a close-up inset of the fist"> | <img src="docs/media/comic-panel-3.webp" alt="Chapter III: Doom stands before a golden tapestry in a torchlit hall, with an inset of his boot on the stairs"> | <img src="docs/media/sigil.webp" alt="Doom's green rune sigil glowing over the tapestry hall"> |

## How a question is answered

```
browser ──► Lambda Function URL (CORS: the site only)
              │
              ├─ daily limit ── DynamoDB  (10 per browser, 40 per network; recruiter token skips it)
              ├─ answer cache ─ Qdrant    (exact match, then semantic match checked by the LLM)
              │
              ▼
          LangGraph
            route ──► Claude Haiku picks a tool (or "out of scope": instant reply, no search)
              │
              ├─ lore_search       dense search, top 30 ─► cross-encoder rerank ─► top 5, max 2 per section
              ├─ timeline          release order from the watch path, with an "only after <title>" filter
              └─ character_lookup  a character's page: its whole intro plus the latest biography sections
              │
            answer ──► Claude Haiku writes 1–3 sentences, each one cited [n]
```

- **Out-of-scope questions** ("capital of France", code, anything harmful) are caught by the router and answered in about 1 s, without a search or a second model call.
- **If the model is down or over its budget**, `/ask` serves only cached answers and says so ("cache-only mode"). It never shows an error page.

## Numbers

| | |
|---|---|
| Retrieval, golden v1 (30 questions) | **hit@5 93.3%**, MRR@5 0.793 (rerank, 30 candidates) |
| Router, golden v2 (43 questions, Haiku) | **43/43** correct tool and arguments |
| Answer eval (Haiku) | 10/10 routes, 0 invalid citations |
| Latency, live (warm) | cached ~0.1 s · off-topic ~1 s · character ~2 s · lore ~7–9 s |
| Cost | Lambda, DynamoDB and Qdrant on free tiers; about $0.003 per uncached answer |

The eval data and write-ups are in `data/eval/` (`comparison.md` compares dense, hybrid and rerank; `ROUTES.md` defines the routing rules).

## Stack

| Layer | What |
|---|---|
| Frontend | Vite + React 19 + TypeScript + Tailwind v4, a scroll comic intro, on **Cloudflare Pages** |
| API | FastAPI + LangGraph in a container on **AWS Lambda** (arm64, Lambda Web Adapter, Function URL) |
| LLM | Claude Haiku (`claude-haiku-5-5`) through the official `anthropic` SDK; Ollama (`qwen2.5:7b`) for local dev |
| Retrieval | `nomic-embed-text-v1.5` embeddings and the `ms-marco-MiniLM-L-6-v2` reranker, both on CPU via fastembed (ONNX), baked into the image |
| Vector store | **Qdrant Cloud** (eu-west-1), with a gzipped JSONL copy of the corpus as an embedded fallback |
| Limits | DynamoDB with TTL. Counter keys hold a salted HMAC of the IP, never the IP |
| Secrets | SSM Parameter Store (SecureString), read at cold start |
| Infra | **Terraform** (S3 state with lockfile): Lambda, ECR, DynamoDB, SSM, IAM, EventBridge, budget alarm, CloudWatch query |
| CI/CD | GitHub Actions: tests and `terraform validate` on every push; on `master` an image build, deploy and live smoke test, using **OIDC** with no stored AWS keys |

## Design decisions worth knowing

- **Chunks never cross a section.** Each wiki section is split on its own, so every chunk has exactly one URL anchor to cite and one release date. Long sections split on paragraphs, then sentences (median 1,021 characters).
- **Every chunk knows when its facts happened.** Fandom cites almost every paragraph with a reference code. `ingest/timeline.py` maps each code to a release and tags the chunk with the latest one (`release_order`). That's what powers "only after *Endgame*". Every fallback rounds *later*, never earlier: a fact tagged too late gets repeated, but one tagged too early would vanish from a recap.
- **Rerank was kept although page-level MRR dropped.** Fandom retells the same event on several pages, so the passage that actually answers is often on an "unexpected" page. Judged by hand, rerank answered 5 of the 8 questions where the top 5 changed, against 2 for dense. Hybrid (BM25) was dropped: worse ranking for no recall gain.
- **Rerank pool of 30, not 50.** It's the same eval score at half the rerank time, which is most of a lore answer's latency on Lambda.
- **Two daily limits.** Per-IP limits punish shared networks (a home, an office), and per-browser limits are trivially reset. So each browser gets 10 (a random ID in `localStorage`), and an IP gets a ceiling of 40. A recruiter link (`?key=…`) skips both, and the key is removed from the address bar on load.
- **Terraform is applied by hand, and CI only deploys images.** That way CI never holds a role that can change IAM. CI can push to one ECR repo and update one function, nothing else.
- **No question text or IPs in the logs.** Each `/ask` writes one JSON line (route, cached, timings, "don't know"). A saved Logs Insights query (`infra/logs.tf`) turns those lines into a daily summary: questions, cache hit rate, p50/p95 and the "don't know" share.

## Repo layout

```
ingest/     fetch.py → build.py → chunk.py: wiki pages → sections → chunks, with timeline tags
rag/        api.py (FastAPI), graph.py (LangGraph), router.py, tools.py, search.py, answer.py,
            cache.py, limits.py, llm.py, prompts/ (versioned), eval_*.py, tests
data/       watch_path.yaml (the 33 releases), corpus/ (the corpus as gzipped JSONL), eval/ (golden sets, results)
infra/      Terraform for everything on AWS
web/        the site
docs/media/ README screenshots and the intro GIF
.github/    CI: test → build → deploy → smoke test
```

## Running it locally

**API.** You need Python 3.12, Docker, and either Ollama or an Anthropic key.

```bash
docker compose up -d                      # Qdrant on :6333
pip install -r rag/requirements.txt
printf 'LLM_PROVIDER=ollama\nQDRANT_URL=http://localhost:6333\n' > .env   # or anthropic + ANTHROPIC_API_KEY
cd rag && uvicorn api:app --port 8000     # loads the models at startup
curl -s localhost:8000/ask -H 'content-type: application/json' -d '{"question":"Who is Doctor Doom?"}'
```

With `QDRANT_URL` unset, the API loads `data/corpus/doomspedia_v2.jsonl.gz` into an in-memory Qdrant, so no server is needed for a quick try.

**Site:**

```bash
cd web && npm install && npm run dev      # http://localhost:5173, proxies /api to :8000
```

Add `?mock` to the URL to work on the UI without spending questions. `?mock=limit`, `?mock=network`, `?mock=error` and `?mock=resting` show each special state.

**Tests and evals:**

```bash
cd rag && pytest -q                       # API, limits, cache, router, LLM wrapper
python eval_retrieval.py --mode rerank_div
python eval_router.py                     # needs an LLM
```

**Rebuilding the corpus:**

```bash
cd ingest && python fetch.py && python build.py && python chunk.py   # cached and deterministic
```

`fetch.py` only calls the API for pages that aren't cached yet, and the same cache always produces byte-identical chunks. After an ingest, export the corpus again (`python rag/corpus.py export`) and re-upload it to Qdrant Cloud, or production keeps serving the old data.

## Known limits

- **Coverage:** Iron Man, Spider-Man and Scarlet Witch have no character pages in the 39-page set, so "Who is…?" questions about them go through lore search.
- **Speed:** lore answers take 7–9 s. On arm64 Lambda, ONNX Runtime can't detect the CPU's features, so reranking runs on generic kernels. Moving to x86_64 and streaming the answer are the next steps.
- **Rumours:** the *Doomsday* page mixes confirmed facts with rumours.

## Credits

Answers are drawn from the [Marvel Cinematic Universe Wiki](https://marvelcinematicuniverse.fandom.com) (Fandom) and Wikipedia, both under CC BY-SA. Every answer links to its source page.

The comic art is AI-generated (Kling AI, Gemini), and the tapestry hall is a wallpaper by azureasuraz. The scroll comic is based on the Inkwell Scroll Comic component.

Doomspedia is a fan project. It is not affiliated with Marvel, Disney or Fandom.
