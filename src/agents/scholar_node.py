"""
scholar_node: Downloads PDFs and extracts structured paper data.

Uses pdfplumber for local, zero-cost PDF parsing.
All papers are batched into a SINGLE LLM call for field extraction,
avoiding per-paper API calls and rate-limit issues on free tiers.
"""

import asyncio
import io
import json
import logging
import re

import httpx
import pdfplumber
from openai import AsyncOpenAI

from src.config import settings
from src.graph.state import AgentState, PaperData

logger = logging.getLogger(__name__)

_BATCH_EXTRACT_PROMPT = """\
You are given the text of {n} research papers, separated by "=== PAPER <n> ===".
Extract structured fields from each paper and return a JSON array with exactly {n} objects.

Each object must have these fields:
- title
- authors       (comma-separated string)
- hypothesis    (1-2 sentences: the core research question or claim)
- methodology   (2-3 sentences: how the study was conducted)
- findings      (2-3 sentences: key results with numbers/metrics if present)

{papers_block}

Return a JSON array only. No markdown fences. No extra text."""


def _make_client() -> AsyncOpenAI:
    return AsyncOpenAI(
        api_key=settings.gemini_api_key,
        base_url=settings.gemini_base_url,
    )


def _parse_pdf_bytes(pdf_bytes: bytes, max_pages: int = 15) -> str:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages[:max_pages])


async def _fetch_bytes(url: str) -> bytes | None:
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.content
    except Exception as exc:
        logger.warning("Could not download %s: %s", url, exc)
        return None


async def _to_text(url: str) -> tuple[str, str | None]:
    """Returns (text, error). Tries PDF parse first, falls back to UTF-8 decode."""
    raw = await _fetch_bytes(url)
    if raw is None:
        return "", "Download failed"

    try:
        loop = asyncio.get_event_loop()
        text = await loop.run_in_executor(None, _parse_pdf_bytes, raw)
        if text.strip():
            return text, None
    except Exception:
        pass  # not a PDF — fall through

    text = raw.decode("utf-8", errors="ignore")
    return text[:8000], None


async def _batch_extract(client: AsyncOpenAI, texts: list[str]) -> list[dict]:
    """Single LLM call to extract fields from all papers at once."""
    papers_block = "\n\n".join(
        f"=== PAPER {i+1} ===\n{t[:3000]}" for i, t in enumerate(texts)
    )
    prompt = _BATCH_EXTRACT_PROMPT.format(n=len(texts), papers_block=papers_block)

    response = await client.chat.completions.create(
        model=settings.gemini_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    raw = response.choices[0].message.content or "[]"
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())

    try:
        result = json.loads(raw)
        if isinstance(result, list):
            return result
    except json.JSONDecodeError:
        logger.warning("Batch extract JSON parse failed: %s", raw[:300])

    return [{} for _ in texts]


async def scholar_node(state: AgentState) -> dict:
    links = state.get("discovered_links", [])
    if not links:
        return {"papers": [], "error": "No links to process"}

    # Download all papers concurrently
    logger.info("Scholar: downloading %d papers", len(links))
    fetch_results = await asyncio.gather(*[_to_text(url) for url in links])

    texts = [text for text, _ in fetch_results]
    errors = [err for _, err in fetch_results]

    # Filter out papers that failed to download before the LLM call
    valid_indices = [i for i, e in enumerate(errors) if e is None and texts[i].strip()]
    failed_indices = [i for i in range(len(links)) if i not in valid_indices]

    papers: list[PaperData] = [PaperData(url="", title="", authors="", hypothesis="", methodology="", findings="", error="")] * len(links)

    for i in failed_indices:
        papers[i] = PaperData(
            url=links[i], title="Unavailable", authors="", hypothesis="",
            methodology="", findings="", error=errors[i] or "Empty document",
        )

    if valid_indices:
        valid_texts = [texts[i] for i in valid_indices]
        logger.info("Scholar: extracting fields from %d papers in one LLM call", len(valid_texts))
        extracted = await _batch_extract(_make_client(), valid_texts)

        for rank, i in enumerate(valid_indices):
            fields = extracted[rank] if rank < len(extracted) else {}
            papers[i] = PaperData(
                url=links[i],
                title=fields.get("title", "Unknown Title"),
                authors=fields.get("authors", ""),
                hypothesis=fields.get("hypothesis", ""),
                methodology=fields.get("methodology", ""),
                findings=fields.get("findings", ""),
                error=None,
            )

    success = sum(1 for p in papers if p["error"] is None)
    logger.info("Scholar: %d/%d papers extracted successfully", success, len(papers))
    return {"papers": papers}
