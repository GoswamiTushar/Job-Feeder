import json
import os
from fastapi.testclient import TestClient

from jobfeed.config import Settings, get_settings
from jobfeed.feed import load, search
from main import create_app


SAMPLE_JOBS = [
    {
        "id": "1",
        "title": "Data Analyst",
        "company": "Acme Labs",
        "city": "pune",
        "experience": "0-2 yrs",
        "posted_on": "2026-11-10",
        "url": "https://example.com/1",
    },
    {
        "id": "2",
        "title": "Senior Data Analyst",
        "company": "Beta Corp",
        "city": "Pune",
        "experience": "0-1 years",
        "posted_on": "2026-11-25",
        "url": "https://example.com/2",
    },
    {
        "id": "3",
        "title": "Business Analyst",
        "company": "Gamma Inc",
        "city": "Pune",
        "experience": "3-5 years",
        "posted_on": "2026-11-28",
        "url": "https://example.com/3",
    },
    {
        "id": "4",
        "title": "Backend Engineer",
        "company": "Quanta AI",
        "city": "bangalore",
        "experience": "Fresher",
        "posted_on": "2026-11-20",
        "url": "https://example.com/4",
    },
]


def _make_settings(jobs_path, api_key="test-key", require_api_key=False):
    return Settings(
        app_title="Test Job Feed",
        app_version="1.0.0",
        app_env="test",
        host="127.0.0.1",
        port=8000,
        jobs_data_path=str(jobs_path),
        cors_origins=("http://localhost:3000",),
        api_key=api_key,
        require_api_key=require_api_key,
    )


def test_search_filters_and_sorts_newest_first():
    res = search(SAMPLE_JOBS, city="Pune", role_contains="analyst")
    assert [j["id"] for j in res] == ["2", "1"]
    assert all(j["city"] == "Pune" for j in res)

    all_res = search(SAMPLE_JOBS, city="pune", role_contains="analyst", fresher_only=False)
    assert [j["id"] for j in all_res] == ["3", "2", "1"]

    blr_res = search(SAMPLE_JOBS, city="Bengaluru")
    assert [j["id"] for j in blr_res] == ["4"]
    assert blr_res[0]["city"] == "Bengaluru"


def test_get_jobs_endpoint_query_and_sort(tmp_path):
    data_file = tmp_path / "jobs.json"
    data_file.write_text(json.dumps(SAMPLE_JOBS), encoding="utf-8")
    client = TestClient(create_app(_make_settings(data_file)))

    r = client.get("/jobs", params={"city": "Pune", "q": "analyst"})
    assert r.status_code == 200
    assert r.headers["X-Cache"] == "MISS"
    payload = r.json()
    assert [j["id"] for j in payload] == ["2", "1"]
    assert payload[0]["posted_on"] >= payload[1]["posted_on"]

    r_all = client.get("/jobs", params={"city": "Pune", "q": "analyst", "fresher_only": False})
    assert r_all.status_code == 200
    assert [j["id"] for j in r_all.json()] == ["3", "2", "1"]


def test_cache_hit_and_mtime_invalidation(tmp_path, monkeypatch):
    data_file = tmp_path / "jobs.json"
    data_file.write_text(json.dumps(SAMPLE_JOBS), encoding="utf-8")

    load_calls = 0
    real_load = load

    def counting_load(path=None):
        nonlocal load_calls
        load_calls += 1
        return real_load(path)

    monkeypatch.setattr("main.load", counting_load)

    client = TestClient(create_app(_make_settings(data_file)))

    r1 = client.get("/jobs", params={"city": "Pune", "q": "analyst"})
    assert r1.status_code == 200
    assert r1.headers["X-Cache"] == "MISS"
    assert load_calls == 1

    r2 = client.get("/jobs", params={"city": "Pune", "q": "analyst"})
    assert r2.status_code == 200
    assert r2.headers["X-Cache"] == "HIT"
    assert load_calls == 1

    # Different query while mtime is unchanged reuses in-memory jobs without calling load()
    r3 = client.get("/jobs", params={"city": "bangalore"})
    assert r3.status_code == 200
    assert r3.headers["X-Cache"] == "MISS"
    assert load_calls == 1
    assert [j["id"] for j in r3.json()] == ["4"]

    # Update jobs.json and advance mtime so cache reloads automatically
    updated_jobs = SAMPLE_JOBS + [
        {
            "id": "5",
            "title": "Junior Data Analyst",
            "company": "Delta Tech",
            "city": "Pune",
            "experience": "Fresher",
            "posted_on": "2026-12-01",
            "url": "https://example.com/5",
        }
    ]
    old_mtime = os.path.getmtime(data_file)
    data_file.write_text(json.dumps(updated_jobs), encoding="utf-8")
    os.utime(data_file, (old_mtime + 2, old_mtime + 2))

    r4 = client.get("/jobs", params={"city": "Pune", "q": "analyst"})
    assert r4.status_code == 200
    assert r4.headers["X-Cache"] == "MISS"
    assert load_calls == 2
    assert [j["id"] for j in r4.json()] == ["5", "2", "1"]


def test_env_settings_and_api_key_auth(tmp_path, monkeypatch):
    for var in (
        "APP_TITLE",
        "APP_VERSION",
        "APP_ENV",
        "HOST",
        "PORT",
        "JOBS_DATA_PATH",
        "CORS_ORIGINS",
        "REQUIRE_API_KEY",
        "API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    data_file = tmp_path / "jobs.json"
    data_file.write_text(json.dumps(SAMPLE_JOBS), encoding="utf-8")

    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_TITLE=Custom Feed",
                "APP_VERSION=2.1.0",
                "APP_ENV=production",
                "HOST=0.0.0.0",
                "PORT=9001",
                f"JOBS_DATA_PATH={data_file}",
                "CORS_ORIGINS=https://app.example.com,https://admin.example.com",
                "REQUIRE_API_KEY=true",
                "API_KEY=env-secret-token",
            ]
        ),
        encoding="utf-8",
    )

    cfg = get_settings(env_file=env_file)
    assert cfg.app_title == "Custom Feed"
    assert cfg.port == 9001
    assert cfg.cors_origins == ("https://app.example.com", "https://admin.example.com")
    assert cfg.require_api_key is True
    assert cfg.api_key == "env-secret-token"

    client = TestClient(create_app(cfg))
    assert client.get("/jobs").status_code == 401
    assert client.get("/jobs", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/jobs", headers={"X-API-Key": "env-secret-token"}).status_code == 200
    assert client.post("/cache/refresh", headers={"X-API-Key": "env-secret-token"}).status_code == 200

    unconfigured_client = TestClient(create_app(_make_settings(data_file, api_key=None)))
    assert unconfigured_client.post("/cache/refresh").status_code == 503


def test_frontend_ui_and_api_jobs_alias(tmp_path):
    data_file = tmp_path / "jobs.json"
    data_file.write_text(json.dumps(SAMPLE_JOBS), encoding="utf-8")
    client = TestClient(create_app(_make_settings(data_file)))

    ui_res = client.get("/ui/")
    assert ui_res.status_code == 200
    assert "Fresher Job Feed" in ui_res.text

    css_res = client.get("/ui/styles.css")
    assert css_res.status_code == 200

    js_res = client.get("/ui/app.js")
    assert js_res.status_code == 200

    api_res = client.get("/api/jobs", params={"city": "Pune", "q": "analyst"})
    assert api_res.status_code == 200
    assert [j["id"] for j in api_res.json()] == ["2", "1"]
