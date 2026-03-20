"""
Job Scraper — Multi-Source Remote Jobs
========================================
Pulls remote job listings from multiple sources and exports to a timestamped CSV.

Sources
-------
- RemoteOK   — public JSON API (no auth required)
- Remotive   — public JSON API (no auth required)
- We Work Remotely — Playwright browser scraper (requires a real browser; see note below)

NOTE: The Playwright source (We Work Remotely) requires a desktop/server environment
with GUI libraries. On this machine run:
    pip install playwright && playwright install chromium
then set  sources: [weworkremotely, remoteok, remotive]  in config.yaml.

SETUP:
    pip install playwright pyyaml requests
    playwright install chromium

CONFIG:
    Edit config.yaml — set keyword, output_dir, max_results, and sources.
    No need to touch this file.

USAGE:
    python scraper.py
    python scraper.py python
    python scraper.py "data analyst"
"""

import csv
import logging
import os
import sys
import yaml
import requests
from datetime import date

CONFIG_FILE = "config.yaml"


def load_config() -> dict:
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def setup_logging(log_file: str) -> logging.Logger:
    logger = logging.getLogger("job-scraper")
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-8s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    fh = logging.FileHandler(log_file, encoding="utf-8")
    fh.setFormatter(fmt)
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger


# ─────────────────────────────────────────────
# SOURCE: RemoteOK (public API)
# ─────────────────────────────────────────────

def scrape_remoteok(keyword: str, max_results: int, logger: logging.Logger) -> list[dict]:
    logger.info("[RemoteOK] Fetching listings")
    jobs = []
    try:
        response = requests.get(
            "https://remoteok.com/api",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
        )
        response.raise_for_status()
        data = [j for j in response.json() if isinstance(j, dict) and "position" in j]

        if keyword:
            kw = keyword.lower()
            data = [j for j in data if kw in j.get("position", "").lower()
                    or kw in j.get("description", "").lower()]

        for j in data[:max_results]:
            jobs.append({
                "position": j.get("position", ""),
                "company":  j.get("company", ""),
                "location": j.get("location", "Remote"),
                "url":      f"https://remoteok.com/remote-jobs/{j.get('id', '')}",
                "date":     j.get("date", "")[:10] if j.get("date") else "",
                "source":   "remoteok",
            })
        logger.info("[RemoteOK] Found %d jobs", len(jobs))
    except Exception as e:
        logger.error("[RemoteOK] Failed: %s", e)
    return jobs


# ─────────────────────────────────────────────
# SOURCE: Remotive (public API)
# ─────────────────────────────────────────────

def scrape_remotive(keyword: str, max_results: int, logger: logging.Logger) -> list[dict]:
    logger.info("[Remotive] Fetching listings")
    jobs = []
    try:
        params = {"limit": max_results}
        if keyword:
            params["search"] = keyword
        response = requests.get(
            "https://remotive.com/api/remote-jobs",
            params=params,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15,
        )
        response.raise_for_status()
        data = response.json().get("jobs", [])

        for j in data[:max_results]:
            jobs.append({
                "position": j.get("title", ""),
                "company":  j.get("company_name", ""),
                "location": j.get("candidate_required_location", "Remote"),
                "url":      j.get("url", ""),
                "date":     j.get("publication_date", "")[:10],
                "source":   "remotive",
            })
        logger.info("[Remotive] Found %d jobs", len(jobs))
    except Exception as e:
        logger.error("[Remotive] Failed: %s", e)
    return jobs


# ─────────────────────────────────────────────
# SOURCE: We Work Remotely (Playwright browser)
# ─────────────────────────────────────────────

def scrape_weworkremotely(keyword: str, max_results: int, logger: logging.Logger) -> list[dict]:
    logger.info("[WWR] Launching browser")
    jobs = []
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

        url = (
            f"https://weworkremotely.com/remote-jobs/search?term={keyword}"
            if keyword
            else "https://weworkremotely.com/remote-jobs"
        )
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ))
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_selector("section.jobs", timeout=12000)

            for item in page.query_selector_all("section.jobs ul li"):
                if len(jobs) >= max_results:
                    break
                try:
                    link_el    = item.query_selector("a")
                    title_el   = item.query_selector(".title")
                    company_el = item.query_selector(".company")
                    region_el  = item.query_selector(".region")
                    if not link_el or not title_el:
                        continue
                    href = link_el.get_attribute("href") or ""
                    jobs.append({
                        "position": title_el.inner_text().strip(),
                        "company":  company_el.inner_text().strip() if company_el else "",
                        "location": region_el.inner_text().strip() if region_el else "Remote",
                        "url":      f"https://weworkremotely.com{href}" if href.startswith("/") else href,
                        "date":     "",
                        "source":   "weworkremotely",
                    })
                except Exception as e:
                    logger.warning("[WWR] Parse error on listing: %s", e)
            browser.close()
        logger.info("[WWR] Found %d jobs", len(jobs))
    except ImportError:
        logger.warning("[WWR] playwright not installed — skipping. Run: pip install playwright && playwright install chromium")
    except Exception as e:
        logger.error("[WWR] Failed: %s", e)
    return jobs


# ─────────────────────────────────────────────
# SOURCES REGISTRY
# ─────────────────────────────────────────────

SOURCES = {
    "remoteok":       scrape_remoteok,
    "remotive":       scrape_remotive,
    "weworkremotely": scrape_weworkremotely,
}


# ─────────────────────────────────────────────
# DEDUP + CSV EXPORT
# ─────────────────────────────────────────────

def deduplicate(jobs: list[dict]) -> list[dict]:
    seen, unique = set(), []
    for j in jobs:
        key = (j["position"].lower().strip(), j["company"].lower().strip())
        if key not in seen:
            seen.add(key)
            unique.append(j)
    return unique


def save_csv(jobs: list[dict], keyword: str, output_dir: str, logger: logging.Logger) -> str:
    os.makedirs(output_dir, exist_ok=True)
    slug = keyword.replace(" ", "_") if keyword else "all"
    filename = f"{output_dir}/jobs_{slug}_{date.today()}.csv"
    fields = ["position", "company", "location", "url", "date", "source"]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(jobs)
    logger.info("Saved %d jobs to %s", len(jobs), filename)
    return filename


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    config  = load_config()
    keyword = sys.argv[1] if len(sys.argv) > 1 else config.get("keyword", "")
    logger  = setup_logging(config["log_file"])
    sources = config.get("sources", ["remoteok", "remotive"])

    logger.info("Job scraper starting — keyword: %r | sources: %s", keyword or "(all)", sources)

    all_jobs = []
    for source in sources:
        fn = SOURCES.get(source)
        if fn:
            all_jobs += fn(keyword, config["max_results"], logger)
        else:
            logger.warning("Unknown source in config: %s", source)

    all_jobs = deduplicate(all_jobs)
    logger.info("Total unique jobs after dedup: %d", len(all_jobs))

    if not all_jobs:
        logger.warning("No jobs found — check keyword or sources")
        return

    out = save_csv(all_jobs, keyword, config["output_dir"], logger)
    print(f"Done — {len(all_jobs)} jobs saved to {out}")


if __name__ == "__main__":
    main()
