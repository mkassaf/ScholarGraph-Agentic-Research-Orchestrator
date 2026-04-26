"""
FastAPI entry point.

POST /api/messages  — Teams Bot Framework webhook
POST /api/run       — Direct HTTP trigger (for testing without Teams)
GET  /health        — Liveness probe for Render/Railway
"""

import json
import logging
from typing import Any

from aiohttp import web
from botbuilder.core import BotFrameworkAdapterSettings
from botbuilder.integration.aiohttp import CloudAdapter, ConfigurationBotFrameworkAuthentication
from botbuilder.schema import Activity
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from src.config import settings
from src.graph.state import AgentState
from src.graph.workflow import scholar_graph
from src.teams.bot import ScholarBot

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# ── Teams adapter ──────────────────────────────────────────────────────────────

class _BotConfig:
    """Minimal config object that CloudAdapter expects."""
    MicrosoftAppId: str = settings.microsoft_app_id
    MicrosoftAppPassword: str = settings.microsoft_app_password
    MicrosoftAppType: str = ""
    MicrosoftAppTenantId: str = ""


_adapter = CloudAdapter(ConfigurationBotFrameworkAuthentication(_BotConfig()))
_bot = ScholarBot(_adapter)

# ── FastAPI app ────────────────────────────────────────────────────────────────

app = FastAPI(title="ScholarAgent")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/api/messages")
async def messages(request: Request) -> Response:
    """Teams Bot Framework webhook endpoint."""
    if "application/json" not in request.headers.get("Content-Type", ""):
        return Response(status_code=415)

    body = await request.json()
    activity = Activity().deserialize(body)
    auth_header = request.headers.get("Authorization", "")

    async def _invoke_logic(turn_context):
        await _bot.on_turn(turn_context)

    try:
        invoke_response = await _adapter.process_activity(auth_header, activity, _invoke_logic)
        if invoke_response:
            return JSONResponse(status_code=invoke_response.status, content=invoke_response.body)
        return Response(status_code=201)
    except Exception as exc:
        logger.exception("Error processing Teams activity")
        return JSONResponse(status_code=500, content={"error": str(exc)})


@app.post("/api/run")
async def run_direct(request: Request) -> JSONResponse:
    """
    Direct trigger for testing without Teams.
    Body: {"url": "https://..."}
    Returns the adaptive card JSON.
    """
    body = await request.json()
    url = body.get("url", "").strip()
    if not url:
        return JSONResponse(status_code=400, content={"error": "url is required"})

    initial_state = AgentState(
        input_url=url,
        raw_pages=[],
        papers=[],
        synthesis="",
        adaptive_card={},
        error=None,
        conversation_ref=None,
    )

    try:
        final_state = await scholar_graph.ainvoke(initial_state)
    except Exception as exc:
        logger.exception("Pipeline error")
        return JSONResponse(status_code=500, content={"error": str(exc)})

    return JSONResponse(
        content={
            "papers_found": len(final_state.get("papers", [])),
            "adaptive_card": final_state.get("adaptive_card", {}),
            "error": final_state.get("error"),
        }
    )
