from conftest import TEST_ORIGIN

LOGIN = {"email": "a@example.test", "password": "whatever-1"}


def test_post_without_the_custom_header_is_refused(raw_client):
    r = raw_client.post("/api/auth/login", json=LOGIN)
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_rejected"


def test_post_from_another_website_is_refused_even_with_the_header(raw_client):
    r = raw_client.post("/api/auth/login", json=LOGIN, headers={"Origin": "https://evil.example", "X-Requested-With": "CampusConnect"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_rejected"


def test_wrong_header_value_is_refused(raw_client):
    assert raw_client.post("/api/auth/login", json=LOGIN, headers={"X-Requested-With": "other"}).status_code == 403


def test_our_frontend_origin_with_the_header_gets_through_csrf(raw_client):
    # No database is configured here, so the request passes CSRF and then fails safely with 503 (not 403).
    r = raw_client.post("/api/auth/login", json=LOGIN, headers={"Origin": TEST_ORIGIN, "X-Requested-With": "CampusConnect"})
    assert r.status_code == 503


def test_reads_do_not_need_the_header(raw_client):
    assert raw_client.get("/api/health").status_code == 200
    assert raw_client.get("/api/auth/me").status_code == 401


def test_csrf_refusal_still_carries_cors_headers_for_our_origin(raw_client):
    r = raw_client.post("/api/auth/login", json=LOGIN, headers={"Origin": TEST_ORIGIN})
    assert r.status_code == 403 and r.headers.get("access-control-allow-origin") == TEST_ORIGIN


def test_cors_preflight_allows_the_custom_header(raw_client):
    r = raw_client.options("/api/auth/login", headers={
        "Origin": TEST_ORIGIN, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "x-requested-with,content-type"})
    assert r.status_code == 200 and "x-requested-with" in r.headers["access-control-allow-headers"].lower()
