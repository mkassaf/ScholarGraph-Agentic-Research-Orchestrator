"""
formatter_node: Converts writer_node JSON synthesis into a Microsoft Teams
Adaptive Card payload.  Stays under Teams' ~28 KB card size limit by
truncating long strings at display time.
"""

import json
import logging
from datetime import datetime, timezone

from src.graph.state import AgentState

logger = logging.getLogger(__name__)

_MAX_SUMMARY_CHARS = 500
_MAX_ONE_LINER_CHARS = 120


def _trunc(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def _build_card(synthesis_dict: dict, papers: list[dict], input_url: str) -> dict:
    brief_title = synthesis_dict.get("brief_title", "Research Brief")
    exec_summary = synthesis_dict.get("executive_summary", "")
    themes = synthesis_dict.get("key_themes", [])
    paper_summaries: list[dict] = synthesis_dict.get("papers", [])

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    body = [
        {
            "type": "TextBlock",
            "text": f"📚 {brief_title}",
            "weight": "Bolder",
            "size": "Large",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"Generated {now} · Source: {input_url}",
            "size": "Small",
            "isSubtle": True,
            "wrap": True,
        },
        {"type": "Separator"},
        {
            "type": "TextBlock",
            "text": "Executive Summary",
            "weight": "Bolder",
            "size": "Medium",
        },
        {
            "type": "TextBlock",
            "text": _trunc(exec_summary, _MAX_SUMMARY_CHARS),
            "wrap": True,
        },
    ]

    if themes:
        body.append(
            {
                "type": "TextBlock",
                "text": f"**Key Themes:** {', '.join(themes)}",
                "wrap": True,
                "spacing": "Medium",
            }
        )

    if paper_summaries:
        body.append({"type": "Separator"})
        body.append(
            {
                "type": "TextBlock",
                "text": "Papers",
                "weight": "Bolder",
                "size": "Medium",
            }
        )

        facts = []
        for ps in paper_summaries:
            title = ps.get("title", "Untitled")
            one_liner = _trunc(ps.get("one_liner", ""), _MAX_ONE_LINER_CHARS)
            facts.append({"title": title, "value": one_liner})

        body.append({"type": "FactSet", "facts": facts})

        # Per-paper detail cards (collapsed via Container)
        for ps in paper_summaries:
            impact = ps.get("impact", "")
            limitations = ps.get("limitations", "")
            if impact or limitations:
                body.append(
                    {
                        "type": "Container",
                        "style": "emphasis",
                        "spacing": "Small",
                        "items": [
                            {
                                "type": "TextBlock",
                                "text": ps.get("title", "Untitled"),
                                "weight": "Bolder",
                                "wrap": True,
                            },
                            *(
                                [{"type": "TextBlock", "text": f"**Impact:** {_trunc(impact, 200)}", "wrap": True}]
                                if impact else []
                            ),
                            *(
                                [{"type": "TextBlock", "text": f"**Limitations:** {_trunc(limitations, 200)}", "wrap": True}]
                                if limitations else []
                            ),
                        ],
                    }
                )

    # Action buttons — one per paper that has a URL
    actions = []
    url_map = {p.get("title", ""): p.get("url", "") for p in papers if p.get("url")}
    for ps in paper_summaries:
        title = ps.get("title", "")
        url = url_map.get(title, "")
        if url:
            actions.append(
                {"type": "Action.OpenUrl", "title": _trunc(title, 40), "url": url}
            )

    card = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
    }
    if actions:
        card["actions"] = actions

    return card


async def formatter_node(state: AgentState) -> dict:
    synthesis_raw = state.get("synthesis", "")
    papers = state.get("papers", [])
    input_url = state.get("input_url", "")

    try:
        synthesis_dict = json.loads(synthesis_raw) if synthesis_raw else {}
    except json.JSONDecodeError:
        logger.warning("Formatter: synthesis is not valid JSON, using fallback card")
        synthesis_dict = {
            "brief_title": "Research Brief",
            "executive_summary": synthesis_raw[:_MAX_SUMMARY_CHARS],
            "key_themes": [],
            "papers": [],
        }

    card = _build_card(synthesis_dict, papers, input_url)
    logger.info("Formatter: card built (%d body blocks, %d actions)", len(card["body"]), len(card.get("actions", [])))
    return {"adaptive_card": card}
