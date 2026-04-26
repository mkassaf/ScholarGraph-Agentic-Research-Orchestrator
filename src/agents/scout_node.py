"""
scout_node: Discovers PDF/paper links from an input URL using Firecrawl.

Strategy:
1. Scrape the input URL to collect all links on the page.
2. Classify each link as a direct PDF, an abstract/detail page, or noise.
3. For abstract pages, do a second scrape to find the embedded PDF link.
"""

import re
import logging
from firecrawl import FirecrawlApp

from src.config import settings
from src.graph.state import AgentState

logger = logging.getLogger(__name__)

# Matches URLs that are (or strongly imply) a PDF
_PDF_RE = re.compile(
    r"(\.pdf(\?.*)?$"
    r"|arxiv\.org/pdf/"
    r"|/pdf/[^/]+"
    r"|download.*\.pdf"
    r"|/e-print/)",
    re.IGNORECASE,
)

# Matches URLs that look like individual paper abstract/detail pages
_ABSTRACT_RE = re.compile(
    r"(arxiv\.org/abs/"
    r"|dl\.acm\.org/doi/"
    r"|ieeexplore\.ieee\.org/document/"
    r"|springer\.com/article/"
    r"|doi\.org/"
    r"|/paper/"
    r"|/abstract/"
    r"|/papers/\d)",
    re.IGNORECASE,
)

# URLs to always skip (author searches, format pages, etc.)
_NOISE_RE = re.compile(
    r"(searchtype=author"
    r"|/format/"
    r"|/ps/"
    r"|#"
    r"|javascript:"
    r"|mailto:)",
    re.IGNORECASE,
)


def _classify(url: str) -> str:
    """Returns 'pdf', 'abstract', or 'skip'."""
    if _NOISE_RE.search(url):
        return "skip"
    if _PDF_RE.search(url):
        return "pdf"
    if _ABSTRACT_RE.search(url):
        return "abstract"
    return "skip"


def _extract_links(doc) -> list[str]:
    """Pull URL strings from a Firecrawl Document .links field."""
    raw = doc.links or []
    return [lnk.url if hasattr(lnk, "url") else str(lnk) for lnk in raw if lnk]


async def scout_node(state: AgentState) -> dict:
    url = state["input_url"]
    app = FirecrawlApp(api_key=settings.firecrawl_api_key)

    logger.info("Scout: scraping %s", url)
    try:
        page = app.scrape(url, formats=["links"])
    except Exception as exc:
        logger.error("Firecrawl scrape failed: %s", exc)
        return {"discovered_links": [], "error": f"Scout failed: {exc}"}

    all_links = _extract_links(page)
    logger.info("Scout: found %d raw links on page", len(all_links))

    pdf_links: list[str] = []
    abstract_pages: list[str] = []

    for lnk in all_links:
        kind = _classify(lnk)
        if kind == "pdf" and lnk not in pdf_links:
            pdf_links.append(lnk)
        elif kind == "abstract" and lnk not in abstract_pages:
            abstract_pages.append(lnk)

    # For abstract pages without a paired PDF link, scrape to find the PDF URL
    extra_pdfs: list[str] = []
    known_pdf_set = set(pdf_links)
    for abs_url in abstract_pages[:20]:
        try:
            abs_page = app.scrape(abs_url, formats=["links"])
            for lnk in _extract_links(abs_page):
                if _classify(lnk) == "pdf" and lnk not in known_pdf_set:
                    extra_pdfs.append(lnk)
                    known_pdf_set.add(lnk)
        except Exception as exc:
            logger.warning("Could not scrape abstract page %s: %s", abs_url, exc)

    discovered = list(dict.fromkeys(pdf_links + extra_pdfs))

    if not discovered:
        # Last resort: return abstract pages so scholar_node can scrape text
        discovered = abstract_pages

    discovered = discovered[: settings.max_papers]
    logger.info("Scout: returning %d links (%d PDF, %d abstract fallback)",
                len(discovered), len(pdf_links + extra_pdfs), len(abstract_pages))
    return {"discovered_links": discovered, "error": None}
