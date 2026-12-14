
import hashlib
import logging
import os
import re
import time
from concurrent.futures import Future, ThreadPoolExecutor

import httpx

log = logging.getLogger("meta")

GRAPH_URL = "https://graph.facebook.com/v25.0"
SITE_URL = os.environ.get("META_SITE_URL", "https://doomspedia.sivaavanish.dev/")

FBP = re.compile(r"^fb\.\d\.\d{10,16}\.\d{1,20}$")
FBC = re.compile(r"^fb\.\d\.\d{10,16}\.[\w-]{1,250}$")
EVENT_ID = re.compile(r"^[0-9a-f-]{36}$")

_pool = ThreadPoolExecutor(max_workers=2)


def enabled() -> bool:
    """On only when both the Pixel ID and a real token are set (the SSM placeholder is skipped)."""
    return bool(os.environ.get("META_PIXEL_ID") and os.environ.get("META_CAPI_TOKEN"))


def sha256(value: str) -> str:
    return hashlib.sha256(value.strip().lower().encode()).hexdigest()


def build_event(name: str, event_id: str, ip: str | None, user_agent: str,
                fbp: str | None = None, fbc: str | None = None, client_id: str | None = None) -> dict | None:
    """One website event in Meta's format, or None if the event_id is malformed."""
    if not EVENT_ID.match(event_id or ""):
        return None
    user: dict = {"client_user_agent": user_agent[:512]}
    if ip and ip != "unknown":
        user["client_ip_address"] = ip 
    if fbp and FBP.match(fbp):
        user["fbp"] = fbp
    if fbc and FBC.match(fbc):
        user["fbc"] = fbc
    if client_id:
        user["external_id"] = [sha256(client_id)]  
    return {
        "event_name": name,
        "event_time": int(time.time()),
        "event_id": event_id,
        "action_source": "website",
        "event_source_url": SITE_URL,
        "user_data": user,
    }


def _send(event: dict) -> None:
    body: dict = {"data": [event]}
    test_code = os.environ.get("META_TEST_EVENT_CODE")
    if test_code:
        body["test_event_code"] = test_code
    try:
        r = httpx.post(f"{GRAPH_URL}/{os.environ['META_PIXEL_ID']}/events", json=body, timeout=3,
                       headers={"Authorization": f"Bearer {os.environ['META_CAPI_TOKEN']}"})
        if r.is_success:
            log.info("capi %s sent", event["event_name"])
        else:
            log.warning("capi %s rejected: HTTP %s", event["event_name"], r.status_code)
    except httpx.HTTPError as e:
        log.warning("capi %s failed: %s", event["event_name"], type(e).__name__)


def send_async(event: dict | None) -> Future | None:
    """Starts the POST in the background, so it runs while the question is being answered."""
    if event is None or not enabled():
        return None
    return _pool.submit(_send, event)


def wait(future: Future | None, timeout: float = 1.5) -> None:
    """Lambda freezes once the response is sent, so give the POST a moment to finish first."""
    if future is None:
        return
    try:
        future.result(timeout=timeout)
    except Exception:
        pass 