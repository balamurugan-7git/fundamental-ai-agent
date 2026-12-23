"""Compiles the ClaimPilot LangGraph state machine."""

from langgraph.graph import END, START, StateGraph

from app.agent.nodes import (
    check_citations_node,
    decide_node,
    extract_node,
    hard_needs_info_node,
    plan_retrieval_node,
    retrieve_node,
    route_after_citation_check,
    route_after_validate,
    validate_node,
)
from app.agent.state import ClaimState


def build_claim_review_graph():
    """Construct and compile the ClaimPilot LangGraph workflow."""
    graph = StateGraph(ClaimState)

    graph.add_node("extract", extract_node)
    graph.add_node("validate", validate_node)
    graph.add_node("hard_needs_info", hard_needs_info_node)
    graph.add_node("plan_retrieval", plan_retrieval_node)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("decide", decide_node)
    graph.add_node("check_citations", check_citations_node)

    graph.add_edge(START, "extract")
    graph.add_edge("extract", "validate")
    graph.add_conditional_edges(
        "validate",
        route_after_validate,
        {
            "hard_needs_info": "hard_needs_info",
            "plan_retrieval": "plan_retrieval",
        },
    )
    graph.add_edge("hard_needs_info", END)
    graph.add_edge("plan_retrieval", "retrieve")
    graph.add_edge("retrieve", "decide")
    graph.add_edge("decide", "check_citations")
    graph.add_conditional_edges(
        "check_citations",
        route_after_citation_check,
        {
            "retry_decide": "decide",
            "done": END,
        },
    )

    return graph.compile()


claim_review_graph = build_claim_review_graph()
