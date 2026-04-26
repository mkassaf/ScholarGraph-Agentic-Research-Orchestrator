"""
writer_node: One LLM call to extract structured paper data AND synthesize a brief.

All scraped page content is sent together so the model has full context.
Output is a single JSON object consumed directly by formatter_node.
"""

import json
import logging
import re

from openai import AsyncOpenAI

from src.config import settings
from src.graph.state import AgentState, PaperData

logger = logging.getLogger(__name__)

_PROMPT = """\
You are a Senior Research Scientist reviewing content scraped from a software engineering conference page.

Below are {n} page(s) of scraped content, each separated by "=== PAGE <n>: <url> ===".
Each page may contain one or more research papers (title, authors, abstract, etc.).

{pages_block}

---

Your task: produce a single JSON object with this exact structure:

{{
  "papers": [
    {{
      "url": "string — source page URL",
      "title": "string",
      "authors": "string — comma-separated",
      "hypothesis": "string — 1-2 sentences: the core research question or claim",
      "methodology": "string — 2-3 sentences: how the study was conducted",
      "findings": "string — 2-3 sentences: key results with numbers/metrics if present"
    }}
  ],
  "brief_title": "string — concise title for the overall research brief",
  "executive_summary": "string — 3-4 sentence synthesis across all papers",
  "key_themes": ["string", ...]
}}

Focus on:
1. Architectural impact and design decisions.
2. Quantifiable results (energy savings, performance gains, accuracy).
3. Limitations and open problems.

Return JSON only. No markdown fences. No extra text."""


async def writer_node(state: AgentState) -> dict:
    raw_pages: list[dict] = state.get("raw_pages", [])
    if not raw_pages:
        return {"papers": [], "synthesis": "", "error": "No content to analyze"}

    pages_block = "\n\n".join(
        f"=== PAGE {i+1}: {p['url']} ===\n{p['content'][:12000]}"
        for i, p in enumerate(raw_pages)
    )

    prompt = _PROMPT.format(n=len(raw_pages), pages_block=pages_block)

    client = AsyncOpenAI(
        api_key=settings.gemini_api_key,
        base_url=settings.gemini_base_url,
    )

    logger.info("Writer: sending %d pages to LLM (%d chars)", len(raw_pages), len(prompt))
    response = await client.chat.completions.create(
        model=settings.gemini_model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.3,
    )

    raw = response.choices[0].message.content or "{}"
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Writer: JSON parse failed, storing raw text")
        return {
            "papers": [],
            "synthesis": raw,
            "error": None,
        }

    papers: list[PaperData] = []
    for p in result.get("papers", []):
        papers.append(PaperData(
            url=p.get("url", ""),
            title=p.get("title", "Unknown"),
            authors=p.get("authors", ""),
            hypothesis=p.get("hypothesis", ""),
            methodology=p.get("methodology", ""),
            findings=p.get("findings", ""),
            error=None,
        ))

    synthesis = json.dumps({
        "brief_title": result.get("brief_title", "Research Brief"),
        "executive_summary": result.get("executive_summary", ""),
        "key_themes": result.get("key_themes", []),
        "papers": [
            {
                "title": p["title"],
                "one_liner": p["hypothesis"],
                "impact": p["findings"],
                "limitations": "",
            }
            for p in papers
        ],
    })

    logger.info("Writer: extracted %d papers", len(papers))
    return {"papers": papers, "synthesis": synthesis, "error": None}
