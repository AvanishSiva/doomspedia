
import json
import os
import sys
import urllib.error
import urllib.request

EXPECTED_POINTS = 3468
QUESTION = "Who is Doctor Doom?"
TIMEOUT = 60  # long enough for a cold start right after a deploy


def call(url: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, object]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                     headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:500]


def check_health(base: str) -> str | None:
    status, body = call(base + "health")
    points = body.get("checks", {}).get("qdrant", {}).get("points") if isinstance(body, dict) else None
    if status != 200 or points != EXPECTED_POINTS:
        return f"/health: status {status}, qdrant points {points} (want 200 and {EXPECTED_POINTS}). Body: {body}"
    print(f"ok  /health: 200, {points} points")
    return None


def check_ask(base: str, token: str) -> str | None:
    status, body = call(base + "ask", {"question": QUESTION}, {"x-recruiter-token": token, "x-skip-cache": "1"})
    if not isinstance(body, dict):
        return f"/ask: status {status}, body {body}"
    answer = (body.get("answer") or "").strip()
    citations = body.get("citations") or []
    cached = body.get("cached")
    if status != 200 or not answer or not citations or cached is not False:
        return (f"/ask: status {status}, answer {answer[:80]!r}, {len(citations)} citations, cached={cached} "
                f"(want 200, an answer, 1+ citations, cached=False)")
    print(f"ok  /ask: 200, {len(citations)} citations, cached={body.get('cached')}")
    return None


def main() -> None:
    base = os.environ["FUNCTION_URL"].rstrip("/") + "/"
    token = os.environ["RECRUITER_TOKEN"]
    failures = [f for f in (check_health(base), check_ask(base, token)) if f]
    if failures:
        print(f"SMOKE TEST FAILED for {base}")
        for f in failures:
            print("  " + f)
        sys.exit(1)
    print(f"smoke test passed for {base}")


if __name__ == "__main__":
    main()