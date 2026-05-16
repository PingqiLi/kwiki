from pathlib import Path
from graph import (
    build_graph, neighbors, score_relevance,
    find_isolated, find_communities, suggest_unlinked,
)


def test_graph_collapses_aliases(page_factory, tmp_wiki):
    page_factory("concepts", "蒸馏", aliases=["Distillation", "KD"])
    page_factory("concepts", "GRPO", body="使用 [[KD]] 进行训练")
    g = build_graph(tmp_wiki / "wiki")
    assert "蒸馏" in g["nodes"]
    assert "KD" not in g["nodes"]
    assert {"src": "GRPO", "dst": "蒸馏"} in g["edges"]


def test_isolated_pages_have_no_links(page_factory, tmp_wiki):
    page_factory("concepts", "Lonely", body="no links here")
    page_factory("concepts", "A", body="[[B]]")
    page_factory("concepts", "B", body="[[A]]")
    g = build_graph(tmp_wiki / "wiki")
    isolated = find_isolated(g)
    assert "Lonely" in isolated
    assert "A" not in isolated


def test_score_direct_link(page_factory, tmp_wiki):
    page_factory("concepts", "A", body="[[B]]")
    page_factory("concepts", "B")
    g = build_graph(tmp_wiki / "wiki")
    assert score_relevance(g, "A", "B") >= 3.0


def test_score_shared_source(page_factory, tmp_wiki):
    page_factory("concepts", "A", sources=["paper.md"])
    page_factory("concepts", "B", sources=["paper.md"])
    g = build_graph(tmp_wiki / "wiki")
    assert score_relevance(g, "A", "B") >= 4.0


def test_score_no_relation(page_factory, tmp_wiki):
    page_factory("concepts", "A", sources=["a.md"])
    page_factory("concepts", "B", sources=["b.md"])
    g = build_graph(tmp_wiki / "wiki")
    assert score_relevance(g, "A", "B") == 0.0


def test_type_affinity_concept_to_entity(page_factory, tmp_wiki):
    page_factory("concepts", "GRPO", body="[[DeepSeek]]")
    page_factory("entities", "DeepSeek")
    g = build_graph(tmp_wiki / "wiki")
    # direct link 3.0 * type_affinity 1.5 = 4.5
    assert score_relevance(g, "GRPO", "DeepSeek") > 3.0


def test_neighbors_one_hop(page_factory, tmp_wiki):
    page_factory("concepts", "A", body="[[B]]")
    page_factory("concepts", "B", body="[[C]]")
    page_factory("concepts", "C")
    g = build_graph(tmp_wiki / "wiki")
    assert neighbors(g, "A", depth=1) == {"B"}
    assert neighbors(g, "A", depth=2) == {"B", "C"}


def test_communities_finds_clusters(page_factory, tmp_wiki):
    page_factory("concepts", "A", body="[[B]] [[C]]")
    page_factory("concepts", "B", body="[[A]] [[C]]")
    page_factory("concepts", "C", body="[[A]]")
    page_factory("concepts", "X", body="[[Y]]")
    page_factory("concepts", "Y", body="[[X]]")
    g = build_graph(tmp_wiki / "wiki")
    communities = find_communities(g)
    sets = [set(c["members"]) for c in communities]
    assert {"A", "B", "C"} in sets
    assert {"X", "Y"} in sets


def test_community_cohesion(page_factory, tmp_wiki):
    page_factory("concepts", "A", body="[[B]]")
    page_factory("concepts", "B", body="[[A]]")
    page_factory("concepts", "C")
    page_factory("concepts", "D")
    g = build_graph(tmp_wiki / "wiki")
    communities = find_communities(g)
    ab = next(c for c in communities if "A" in c["members"])
    assert ab["cohesion"] > 0
    singletons = [c for c in communities if len(c["members"]) == 1]
    for s in singletons:
        assert s["cohesion"] == 0


def test_suggest_unlinked_pairs_high_score(page_factory, tmp_wiki):
    page_factory("concepts", "A", sources=["paper.md"])
    page_factory("concepts", "B", sources=["paper.md"])
    g = build_graph(tmp_wiki / "wiki")
    pairs = suggest_unlinked(g, threshold=3.0)
    pair_slugs = [tuple(sorted([p["a"], p["b"]])) for p in pairs]
    assert ("A", "B") in pair_slugs


def test_suggest_unlinked_skips_already_linked(page_factory, tmp_wiki):
    page_factory("concepts", "A", sources=["p.md"], body="[[B]]")
    page_factory("concepts", "B", sources=["p.md"])
    g = build_graph(tmp_wiki / "wiki")
    pairs = suggest_unlinked(g, threshold=3.0)
    pair_slugs = [tuple(sorted([p["a"], p["b"]])) for p in pairs]
    assert ("A", "B") not in pair_slugs


def test_real_wiki_smoke(capsys):
    """Smoke test against actual wiki/. Reports counts. Must not crash."""
    real = Path("/Users/patrick/Documents/wiki/wiki")
    if not real.exists():
        return
    g = build_graph(real)
    assert len(g["nodes"]) >= 100
    assert len(g["edges"]) > 50
    isolated = find_isolated(g)
    print(f"\n  Real wiki: {len(g['nodes'])} nodes, {len(g['edges'])} edges, "
          f"{len(isolated)} isolated")


def test_score_neighbor_jaccard_bounded(page_factory, tmp_wiki):
    """Common neighbors contribution is bounded by W_COMMON_NEIGHBOR (Jaccard <= 1)."""
    # Build a clique: A linked to many neighbors that all also link to B
    page_factory("concepts", "A", body="[[N1]] [[N2]] [[N3]] [[N4]] [[N5]]")
    page_factory("concepts", "B", body="[[N1]] [[N2]] [[N3]] [[N4]] [[N5]]")
    for n in ("N1", "N2", "N3", "N4", "N5"):
        page_factory("concepts", n, body="[[A]] [[B]]")
    g = build_graph(tmp_wiki / "wiki")
    score = score_relevance(g, "A", "B")
    # No direct edge between A and B; no shared sources
    # Common-neighbor jaccard = 5/5 = 1.0 -> contribution 4.0
    # Type affinity (concepts,concepts) = 1.0
    assert score <= 4.5, f"score should be bounded but got {score}"
    assert score >= 3.5, f"score should reflect strong neighbor overlap but got {score}"


def test_score_disjoint_neighbors_no_contribution(page_factory, tmp_wiki):
    """If A and B have no shared neighbors and no other signal, score is 0."""
    page_factory("concepts", "A", body="[[X1]] [[X2]]")
    page_factory("concepts", "B", body="[[Y1]] [[Y2]]")
    page_factory("concepts", "X1")
    page_factory("concepts", "X2")
    page_factory("concepts", "Y1")
    page_factory("concepts", "Y2")
    g = build_graph(tmp_wiki / "wiki")
    assert score_relevance(g, "A", "B") == 0.0
