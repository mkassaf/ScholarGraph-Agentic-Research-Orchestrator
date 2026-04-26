"""
crawler_node: LLM-guided web crawler — no hardcoded patterns.

Flow:
1. Scrape the input page → get markdown + raw links.
2. Ask the LLM: "which of these links lead to papers or paper listings?"
3. Scrape each URL the LLM selected.
4. If the LLM identifies a listing page (not individual papers), scrape it
   and ask the LLM again to pick the individual paper links from there.
5. Return all collected page content for writer_node.
"""

import asyncio
import json
import logging
import re
from urllib.parse import urldefrag

from firecrawl import FirecrawlApp
from openai import AsyncOpenAI

from src.config import settings
from src.graph.state import AgentState

logger = logging.getLogger(__name__)

_LINK_SELECTION_PROMPT = """\
You are helping a research assistant find academic papers on a web page.

Page URL: {url}

Page content (markdown):
{markdown}

All links found on this page:
{links}

Task: identify which links lead to:
- Individual research paper detail pages (title, abstract, authors), OR
- A listing/program/track page that itself contains multiple paper links

Return JSON with this exact structure:
{{
  "paper_links": ["url1", "url2", ...],
  "listing_links": ["url1", ...],
  "reasoning": "one sentence explanation"
}}

Rules:
- Only include URLs from the list above — do not invent URLs.
- "paper_links": direct links to individual papers (each URL = one paper).
- "listing_links": links to pages that LIST multiple papers (program page, track page, accepted papers page, etc.).
- If unsure, prefer listing_links over paper_links.
- Return at most 30 paper_links and 5 listing_links.
- Return JSON only. No markdown fences."""


def _clean_url(url: str) -> str:
    clean, _ = urldefrag(url)
    return clean


def _extract_links(doc) -> list[str]:
    raw = doc.links or []
    urls = [_clean_url(lnk.url if hasattr(lnk, "url") else str(lnk)) for lnk in raw if lnk]
    return list(dict.fromkeys(u for u in urls if u.startswith("http")))


def _scrape_sync(app: FirecrawlApp, url: str, wait_ms: int = 2000) -> tuple[str, list[str]]:
    try:
        doc = app.scrape(url, formats=["markdown", "links"], wait_for=wait_ms)
        return doc.markdown or "", _extract_links(doc)
    except Exception as exc:
        logger.warning("Scrape failed %s: %s", url, exc)
        return "", []


async def _scrape(app: FirecrawlApp, url: str) -> tuple[str, list[str]]:
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _scrape_sync, app, url)


async def _ask_llm_for_links(
    client: AsyncOpenAI,
    url: str,
    markdown: str,
    links: list[str],
) -> dict:
    """Ask the LLM which links lead to papers or paper listing pages."""
    links_block = "\n".join(f"- {lnk}" for lnk in links[:200])
    prompt = _LINK_SELECTION_PROMPT.format(
        url=url,
        markdown=markdown[:3000],
        links=links_block,
    )
    response = await client.chat.completions.create(
        model=settings.gemini_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    raw = response.choices[0].message.content or "{}"
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        result = json.loads(raw)
        logger.info(
            "LLM link selection: %d paper links, %d listing links — %s",
            len(result.get("paper_links", [])),
            len(result.get("listing_links", [])),
            result.get("reasoning", ""),
        )
        return result
    except json.JSONDecodeError:
        logger.warning("LLM link selection JSON parse failed: %s", raw[:200])
        return {"paper_links": [], "listing_links": []}


async def crawler_node(state: AgentState) -> dict:
    base_url = _clean_url(state["input_url"])
    app = FirecrawlApp(api_key=settings.firecrawl_api_key)
    client = AsyncOpenAI(api_key=settings.gemini_api_key, base_url=settings.gemini_base_url)

    # Step 1: scrape the main page
    logger.info("Crawler: scraping %s", base_url)
    main_md, main_links = await _scrape(app, base_url)

    if not main_md.strip():
        return {"raw_pages": [], "error": "Main page returned no content"}

    # Step 2: ask LLM which links to follow
    selection = await _ask_llm_for_links(client, base_url, main_md, main_links)
    paper_links: list[str] = selection.get("paper_links", [])
    listing_links: list[str] = selection.get("listing_links", [])

    # Step 3: if LLM found listing pages (not individual papers), go one level deeper
    if listing_links and len(paper_links) < 3:
        logger.info("Crawler: following %d listing pages", len(listing_links))
        listing_results = await asyncio.gather(
            *[_scrape(app, u) for u in listing_links[:5]]
        )

        deeper_selections = await asyncio.gather(*[
            _ask_llm_for_links(client, url, md, links)
            for url, (md, links) in zip(listing_links[:5], listing_results)
            if md.strip()
        ])

        for sel in deeper_selections:
            for lnk in sel.get("paper_links", []):
                if lnk not in paper_links:
                    paper_links.append(lnk)

        logger.info("Crawler: after listing crawl → %d paper links", len(paper_links))

    paper_links = list(dict.fromkeys(paper_links))[: settings.max_papers]

    # Step 4: scrape each paper page concurrently
    if paper_links:
        logger.info("Crawler: scraping %d paper pages", len(paper_links))
        results = await asyncio.gather(*[_scrape(app, u) for u in paper_links])
        raw_pages = [
            {"url": url, "content": md}
            for url, (md, _) in zip(paper_links, results)
            if md.strip()
        ]
    else:
        raw_pages = []

    # Fallback: use the main page itself
    if not raw_pages:
        logger.info("Crawler: no sub-pages found, using main page content")
        raw_pages = [{"url": base_url, "content": main_md}]

    logger.info("Crawler: returning %d pages", len(raw_pages))
    return {"raw_pages": raw_pages, "error": None}
