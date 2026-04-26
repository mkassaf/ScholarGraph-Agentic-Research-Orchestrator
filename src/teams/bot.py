"""
Teams bot: receives Activities, sends immediate ACK, then proactively
posts the Adaptive Card once the LangGraph pipeline finishes.
"""

import asyncio
import json
import logging
from typing import Callable, Awaitable

from botbuilder.core import ActivityHandler, TurnContext, CardFactory
from botbuilder.schema import Activity, ActivityTypes, ConversationReference

from src.graph.workflow import scholar_graph
from src.graph.state import AgentState

logger = logging.getLogger(__name__)


class ScholarBot(ActivityHandler):
    def __init__(self, adapter):
        self._adapter = adapter

    async def on_message_activity(self, turn_context: TurnContext) -> None:
        url = (turn_context.activity.text or "").strip()

        if not url.startswith("http"):
            await turn_context.send_activity(
                "Please send a URL to a conference or paper listing page."
            )
            return

        # Save conversation reference for proactive reply
        conv_ref = TurnContext.get_conversation_reference(turn_context.activity)

        await turn_context.send_activity(
            "🔍 Analyzing papers… I'll post the brief here when it's ready."
        )

        asyncio.create_task(self._run_pipeline(url, conv_ref))

    async def _run_pipeline(
        self, url: str, conv_ref: ConversationReference
    ) -> None:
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
            logger.exception("Pipeline error for %s", url)
            await self._send_proactive(conv_ref, f"❌ Pipeline failed: {exc}")
            return

        card = final_state.get("adaptive_card")
        if not card:
            await self._send_proactive(conv_ref, "⚠️ No results could be generated.")
            return

        card_attachment = CardFactory.adaptive_card(card)

        async def _callback(ctx: TurnContext) -> None:
            await ctx.send_activity(Activity(attachments=[card_attachment]))

        await self._adapter.continue_conversation(
            conv_ref,
            _callback,
            self._adapter.settings.app_id if hasattr(self._adapter, "settings") else "",
        )

    async def _send_proactive(self, conv_ref: ConversationReference, text: str) -> None:
        async def _callback(ctx: TurnContext) -> None:
            await ctx.send_activity(text)

        try:
            await self._adapter.continue_conversation(
                conv_ref,
                _callback,
                self._adapter.settings.app_id if hasattr(self._adapter, "settings") else "",
            )
        except Exception as exc:
            logger.error("Proactive send failed: %s", exc)
