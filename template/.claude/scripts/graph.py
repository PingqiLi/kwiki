"""Wikilink graph with alias collapsing and 4-signal relevance scoring.

Nodes: canonical slugs (one per wiki page).
Edges: directed (src -> dst) where src's body contains [[dst-or-alias]].
"""
from __future__ import annotations
import json
from collections import defaultdict
from pathlib import Path

from aliases import build_index, _parse_frontmatter, WIKILINK_RE

GRAPH_CACHE = Path(".graph.json")

W_DIRECT = 3.0
W_SHARED_SOURCE = 4.0
W_COMMON_NEIGHBOR = 4.0  # was 1.5; bumped to match the new normalized [0,1] signal
TYPE_AFFINITY = {
    ("concepts", "entities"): 1.5,
    ("entities", "concepts"): 1.5,
    ("concepts", "concepts"): 1.0,
    ("entities", "entities"): 0.8,
    ("sources", "concepts"): 0.5,
    ("sources", "entities"): 0.5,
    ("concepts", "sources"): 0.5,
    ("entities", "sources"): 0.5,
}


def build_graph(wiki_root: Path | str = "wiki") -> dict:
    wiki_root = Path(wiki_root)
    idx = build_index(wiki_root)
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    for md in wiki_root.rglob("*.md"):
        if md.name in ("index.md", "log.md", "hot.md"):
            continue
        slug = md.stem
        text = md.read_text(encoding="utf-8")
        meta = _parse_frontmatter(text)
        nodes[slug] = {
            "slug": slug,
            "category": md.parent.name,
            "sources": list(meta.get("sources", [])),
            "tags": list(meta.get("tags", [])),
        }
        # Body = everything after frontmatter
        body = text[text.find("---", 3) + 3:] if text.startswith("---") else text
        seen_targets: set[str] = set()
        for m in WIKILINK_RE.finditer(body):
            inner = m.group(1)
            target = inner.split("|", 1)[0].strip()
            canonical = idx.get(target.lower())
            if canonical and canonical != slug and canonical not in seen_targets:
                edges.append({"src": slug, "dst": canonical})
                seen_targets.add(canonical)

    return {"nodes": nodes, "edges": edges}


def save_cache(g: dict, path: Path = GRAPH_CACHE) -> None:
    path.write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")


def load_cache(path: Path = GRAPH_CACHE) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _adj(g: dict) -> dict[str, set[str]]:
    a: dict[str, set[str]] = defaultdict(set)
    for e in g["edges"]:
        a[e["src"]].add(e["dst"])
        a[e["dst"]].add(e["src"])
    return a


def neighbors(g: dict, slug: str, depth: int = 1) -> set[str]:
    """Undirected neighbors within depth hops."""
    adj = _adj(g)
    seen = {slug}
    frontier = {slug}
    for _ in range(depth):
        new: set[str] = set()
        for n in frontier:
            new |= adj[n] - seen
        seen |= new
        frontier = new
    return seen - {slug}


def find_isolated(g: dict) -> list[str]:
    """Pages with degree <= 1 (counting both in and out)."""
    deg: dict[str, int] = defaultdict(int)
    for e in g["edges"]:
        deg[e["src"]] += 1
        deg[e["dst"]] += 1
    return sorted(s for s in g["nodes"] if deg[s] <= 1)


def score_relevance(g: dict, a: str, b: str) -> float:
    """Combined 4-signal relevance score between two nodes.

    Signals (all bounded):
      - direct edge: W_DIRECT (binary)
      - shared sources: W_SHARED_SOURCE * Jaccard(sources_a, sources_b)
      - common neighbors: W_COMMON_NEIGHBOR * Jaccard(neighbors_a, neighbors_b)
      - type affinity: scalar multiplier on the sum
    """
    if a == b or a not in g["nodes"] or b not in g["nodes"]:
        return 0.0
    score = 0.0
    edges = {(e["src"], e["dst"]) for e in g["edges"]}
    if (a, b) in edges or (b, a) in edges:
        score += W_DIRECT
    s_a = set(g["nodes"][a]["sources"])
    s_b = set(g["nodes"][b]["sources"])
    if s_a & s_b:
        score += W_SHARED_SOURCE * (len(s_a & s_b) / max(1, len(s_a | s_b)))
    adj = _adj(g)
    n_a = adj[a]
    n_b = adj[b]
    common = n_a & n_b
    union = n_a | n_b
    if common and union:
        # Jaccard-of-neighbors, bounded [0, 1]
        score += W_COMMON_NEIGHBOR * (len(common) / len(union))
    cat_a = g["nodes"][a]["category"]
    cat_b = g["nodes"][b]["category"]
    affinity = TYPE_AFFINITY.get((cat_a, cat_b), 1.0)
    return score * affinity


def find_communities(g: dict) -> list[dict]:
    """Connected components as a Louvain stand-in.
    For each component returns {members: [slugs], cohesion: float}.
    cohesion = (internal_edges) / (n_nodes choose 2)
    """
    adj = _adj(g)
    seen: set[str] = set()
    components = []
    for start in g["nodes"]:
        if start in seen:
            continue
        component: set[str] = set()
        frontier = {start}
        while frontier:
            n = frontier.pop()
            if n in component:
                continue
            component.add(n)
            seen.add(n)
            frontier |= adj[n] - component
        edges_set = {tuple(sorted((e["src"], e["dst"]))) for e in g["edges"]}
        internal = sum(1 for e in edges_set if e[0] in component and e[1] in component)
        n_nodes = len(component)
        max_edges = n_nodes * (n_nodes - 1) // 2
        cohesion = internal / max_edges if max_edges > 0 else 0.0
        components.append({
            "members": sorted(component),
            "cohesion": round(cohesion, 3),
        })
    return components


def suggest_unlinked(g: dict, threshold: float = 3.0, max_pairs: int = 50) -> list[dict]:
    """Return high-relevance pairs that lack a direct edge."""
    edges = {tuple(sorted((e["src"], e["dst"]))) for e in g["edges"]}
    nodes = list(g["nodes"])
    out = []
    for i, a in enumerate(nodes):
        for b in nodes[i+1:]:
            if tuple(sorted((a, b))) in edges:
                continue
            score = score_relevance(g, a, b)
            if score >= threshold:
                out.append({"a": a, "b": b, "score": round(score, 2)})
    out.sort(key=lambda x: -x["score"])
    return out[:max_pairs]


def _cli():
    import argparse
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rebuild")
    sub.add_parser("isolated")
    sub.add_parser("communities")
    su = sub.add_parser("suggest-unlinked")
    su.add_argument("--threshold", type=float, default=3.0)
    sc = sub.add_parser("score"); sc.add_argument("a"); sc.add_argument("b")
    a = p.parse_args()

    g = load_cache() or build_graph()

    if a.cmd == "rebuild":
        g = build_graph()
        save_cache(g)
        print(json.dumps({"nodes": len(g["nodes"]), "edges": len(g["edges"])}))
    elif a.cmd == "isolated":
        print(json.dumps(find_isolated(g), ensure_ascii=False))
    elif a.cmd == "communities":
        print(json.dumps(find_communities(g), ensure_ascii=False))
    elif a.cmd == "suggest-unlinked":
        print(json.dumps(suggest_unlinked(g, threshold=a.threshold), ensure_ascii=False))
    elif a.cmd == "score":
        print(json.dumps({"score": score_relevance(g, a.a, a.b)}))


if __name__ == "__main__":
    _cli()
