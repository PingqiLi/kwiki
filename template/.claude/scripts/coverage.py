"""Query classification and coverage scoring.
All decisions code-deterministic; LLM is never asked for these signals."""
from __future__ import annotations
import re

COMPARISON_PATTERNS = [
    r"\bvs\b", r"\bversus\b", r"\bcompare\b", r"\bdifference\b",
    r"对比", r"区别", r"差异", r"比较", r"\b与\b.*\b不同\b", r"\b和\b.*\b的区别\b",
]
OVERVIEW_PATTERNS = [
    r"\boverview\b", r"\blandscape\b", r"\bsummary of\b", r"\bevolution\b",
    r"综述", r"演进", r"脉络", r"全景", r"概览",
]
LOOKUP_PATTERNS = [
    r"^什么是\s*\S+[\?？]?$", r"^\S+\s*是什么[\?？]?$",
    r"^what is\s+\S+\??$", r"^define\s+\S+",
]


def _matches(patterns: list[str], q: str) -> bool:
    return any(re.search(p, q, re.IGNORECASE) for p in patterns)


def classify_query(question: str) -> str:
    q = question.strip()
    if _matches(LOOKUP_PATTERNS, q):
        return "lookup"
    if _matches(COMPARISON_PATTERNS, q):
        return "comparison"
    if _matches(OVERVIEW_PATTERNS, q):
        return "overview"
    return "exploratory"


def coverage_status(scores: list[float]) -> str:
    """Given relevance scores of top hits (descending), classify coverage."""
    if not scores:
        return "gap"
    top = scores[0]
    above_threshold = sum(1 for s in scores if s > 0.6)
    if top > 0.85 and above_threshold >= 1:
        return "full"
    if top > 0.5:
        return "partial"
    return "gap"


def should_trigger_synthesis(
    query_type: str,
    coverage: str,
    pages_consulted: int,
    web_research_done: bool,
) -> bool:
    """Code-enforced rule for when /query should propose saving to synthesis/."""
    if web_research_done:
        return True
    if query_type == "lookup":
        return False
    if query_type in ("comparison", "overview") and pages_consulted >= 2:
        return True
    if query_type == "exploratory" and pages_consulted >= 3:
        return True
    return False


def _cli():
    import argparse, json
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    cl = sub.add_parser("classify"); cl.add_argument("question")
    co = sub.add_parser("coverage"); co.add_argument("scores", help="comma-separated floats")
    st = sub.add_parser("trigger")
    st.add_argument("--type", required=True)
    st.add_argument("--coverage", required=True)
    st.add_argument("--pages", type=int, required=True)
    st.add_argument("--web", action="store_true")
    a = p.parse_args()
    if a.cmd == "classify":
        print(json.dumps({"type": classify_query(a.question)}, ensure_ascii=False))
    elif a.cmd == "coverage":
        scores = [float(x) for x in a.scores.split(",") if x]
        print(json.dumps({"status": coverage_status(scores)}))
    elif a.cmd == "trigger":
        result = should_trigger_synthesis(a.type, a.coverage, a.pages, a.web)
        print(json.dumps({"trigger": result}))


if __name__ == "__main__":
    _cli()
