"""
LangGraph StateGraph.
Flow: crawler → writer → formatter → END
"""

from langgraph.graph import StateGraph, END

from src.graph.state import AgentState
from src.agents.crawler_node import crawler_node
from src.agents.writer_node import writer_node
from src.agents.formatter_node import formatter_node


def _after_crawler(state: AgentState) -> str:
    if not state.get("raw_pages"):
        return "end"
    return "writer"


def build_graph() -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node("crawler", crawler_node)
    graph.add_node("writer", writer_node)
    graph.add_node("formatter", formatter_node)

    graph.set_entry_point("crawler")
    graph.add_conditional_edges(
        "crawler",
        _after_crawler,
        {"writer": "writer", "end": END},
    )
    graph.add_edge("writer", "formatter")
    graph.add_edge("formatter", END)

    return graph.compile()


scholar_graph = build_graph()
