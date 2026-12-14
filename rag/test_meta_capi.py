import hashlib

import meta_capi

EVENT_ID = "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c"


def test_build_event_has_the_fields_meta_requires_for_website_events():
    e = meta_capi.build_event("Search", EVENT_ID, ip="203.0.113.7", user_agent="Mozilla/5.0")
    assert e["action_source"] == "website"
    assert e["event_source_url"].startswith("https://")
    assert e["event_id"] == EVENT_ID
    assert e["user_data"] == {"client_user_agent": "Mozilla/5.0", "client_ip_address": "203.0.113.7"}


def test_client_id_is_sent_only_as_a_sha256_hash():
    cid = "6F1C2D3E-4A5B-4C6D-8E7F-901234567890"
    e = meta_capi.build_event("Search", EVENT_ID, ip=None, user_agent="ua", client_id=cid)
    assert e["user_data"]["external_id"] == [hashlib.sha256(cid.lower().encode()).hexdigest()]
    assert cid not in str(e)


def test_malformed_cookies_are_dropped():
    e = meta_capi.build_event("Search", EVENT_ID, ip=None, user_agent="ua",
                              fbp="<script>", fbc="fb.1.1554763741205.AbC-123_x")
    assert "fbp" not in e["user_data"]
    assert e["user_data"]["fbc"] == "fb.1.1554763741205.AbC-123_x"


def test_bad_event_id_means_no_event():
    assert meta_capi.build_event("Search", "not-a-uuid", ip=None, user_agent="ua") is None


def test_nothing_is_sent_without_a_token(monkeypatch):
    monkeypatch.setenv("META_PIXEL_ID", "123")
    monkeypatch.delenv("META_CAPI_TOKEN", raising=False)
    e = meta_capi.build_event("Search", EVENT_ID, ip=None, user_agent="ua")
    assert meta_capi.send_async(e) is None