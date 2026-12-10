"""Tiny job feed for freshers. Read data/jobs.json, clean it, and filter it."""
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CITY_ALIASES = {"bangalore": "Bengaluru", "gurgaon": "Gurugram", "delhi": "New Delhi", "navi mumbai": "Mumbai"}
TRACKING_PARAMS = {"ref", "source", "trk", "fbclid", "gclid", "mc_cid", "mc_eid"}
_DEFAULT_DATA_PATH = str(Path(__file__).resolve().parent.parent / "data" / "jobs.json")


def load(path=None):
    target = path or os.getenv("JOBS_DATA_PATH") or _DEFAULT_DATA_PATH
    with open(target, encoding="utf-8") as f:
        return json.load(f)


def normalize_city(city):
    c = " ".join((city or "").split())
    return CITY_ALIASES.get(c.lower(), c.title())


def min_years(experience):
    """Smallest number of years a post accepts. 'Fresher'/'Internship' = 0."""
    e = (experience or "").lower()
    if "fresher" in e or "intern" in e:
        return 0
    nums = re.findall(r"\d+", e)
    return min(int(n) for n in nums) if nums else None


def is_fresher(job):
    """A post is for freshers if it accepts 0 or 1 years."""
    y = min_years(job.get("experience", ""))
    return y is not None and y <= 1


def _clean_url(url):
    """Strip common tracking query parameters and fragments from a job URL."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    kept = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(kept), ""))


def dedupe(jobs):
    """Remove the same post listed twice (same company + title + city)."""
    seen_keys, seen_urls, out = set(), set(), []
    for j in jobs:
        company = " ".join(j.get("company", "").split()).lower()
        title = " ".join(j.get("title", "").split()).lower()
        city = normalize_city(j.get("city", "")).lower()
        k = (company, title, city)
        u = _clean_url(j.get("url", ""))
        if k in seen_keys or (u and u in seen_urls):
            continue
        seen_keys.add(k)
        if u:
            seen_urls.add(u)
        out.append(j)
    return out


def fresher_feed(jobs):
    return [dict(j, city=normalize_city(j["city"])) for j in dedupe(jobs) if is_fresher(j)]


def search(jobs, city=None, role_contains=None, fresher_only=True):
    """Filter deduped jobs by normalized city, role substring, and fresher status, newest first."""
    results = (
        fresher_feed(jobs)
        if fresher_only
        else [dict(j, city=normalize_city(j.get("city", ""))) for j in dedupe(jobs)]
    )

    if city and city.strip():
        target_city = normalize_city(city).lower()
        results = [j for j in results if j.get("city", "").lower() == target_city]

    if role_contains and role_contains.strip():
        needle = " ".join(role_contains.split()).lower()
        results = [j for j in results if needle in j.get("title", "").lower()]

    return sorted(results, key=lambda j: j.get("posted_on") or "", reverse=True)
