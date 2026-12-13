from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from typing import Annotated, TypedDict
import operator, time, argparse

from pipeline import fetch_hits, print_result, write_answer
from router import route, TOOL_TO_ROUTE
#State
class State(TypedDict, total=False):
    question: str
    after: int | None
    route: str              # "lore" | "timeline" | "character" | "none" (not about the MCU)
    tool: str
    args: dict
    fallback: bool
    hits: list
    answer: str
    citations: list
    invalid_citations: list
    dont_know: bool
    timings: Annotated[dict, operator.or_]   # each node adds its own key; dicts are merged, not replaced

# nodes

def route_node(state: State) -> dict:
    t0 = time.perf_counter()
    decision = route(state["question"])
    return {
        "tool": decision["tool"],
        "route": TOOL_TO_ROUTE[decision["tool"]],
        "args": decision["args"],
        "fallback": decision["fallback"],
        "timings": {"route_ms": round((time.perf_counter() - t0) * 1000)},
    }

def tool_node(state: State) -> dict:
    """Shared by the lore, timeline and character nodes. The tool call and its lore fallback
    live in pipeline.fetch_hits, so the graph and the plain version can't drift apart."""
    t0 = time.perf_counter()
    hits = fetch_hits(state["tool"], state["args"], state["question"], after=state.get("after"))
    return {
        "hits": hits,
        "timings": {"retrieve_ms": round((time.perf_counter() - t0) * 1000)},
    }

def answer_node(state: State) -> dict:
    t0 = time.perf_counter()
    result = write_answer(state["question"], state.get("hits", []), out_of_scope=state["route"] == "none")
    return {**result, "timings": {"generate_ms": round((time.perf_counter() - t0) * 1000)}}


# EDGES
def pick_tool(state: State) -> str:
    return state["route"]

def build_graph() -> CompiledStateGraph:
    g = StateGraph(State)
    g.add_node("route", route_node)
    g.add_node("lore", tool_node)
    g.add_node("timeline", tool_node)
    g.add_node("character", tool_node)
    g.add_node("answer", answer_node)

    g.add_edge(START, "route")
    g.add_conditional_edges("route", pick_tool, {"lore": "lore", "timeline": "timeline",
                                                 "character": "character", "none": "answer"})
    for name in ["lore", "timeline", "character"]:
        g.add_edge(name, "answer")
    g.add_edge("answer", END)

    return g.compile()

GRAPH = build_graph()

def ask(question: str, after: int | None = None) -> dict:
    start = time.perf_counter()
    state = GRAPH.invoke({"question": question, "after": after, "timings": {}})
    state["timings"]["total_ms"] = round((time.perf_counter() - start) * 1000)
    return state


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask Doomspedia through the LangGraph graph")
    parser.add_argument("question")
    parser.add_argument("--after", type=int, metavar="N", help="lore only: chunks with release_order >= N")
    args = parser.parse_args()
    print_result(ask(args.question, args.after))

if __name__ == "__main__":
    main()