from typing import Any
from typing_extensions import TypedDict


class RawPage(TypedDict):
    url: str
    content: str  # markdown text scraped from the page


class PaperData(TypedDict):
    url: str
    title: str
    authors: str
    hypothesis: str
    methodology: str
    findings: str
    error: str | None


class AgentState(TypedDict):
    input_url: str
    # crawler_node output
    raw_pages: list[RawPage]
    # writer_node output (extraction + synthesis combined)
    papers: list[PaperData]
    synthesis: str
    # formatter_node output
    adaptive_card: dict[str, Any]
    error: str | None
    conversation_ref: dict[str, Any] | None
