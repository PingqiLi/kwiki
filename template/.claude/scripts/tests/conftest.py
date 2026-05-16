"""Shared fixtures: temp wiki directories with realistic structure."""
import sys
from pathlib import Path
import pytest

# Make scripts importable
SCRIPTS_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(SCRIPTS_DIR))


@pytest.fixture
def tmp_wiki(tmp_path, monkeypatch):
    """Create an empty but valid wiki structure rooted at tmp_path."""
    for sub in ("wiki/entities", "wiki/concepts", "wiki/sources",
                "wiki/synthesis", "wiki/reports", "raw"):
        (tmp_path / sub).mkdir(parents=True)
    (tmp_path / "wiki/index.md").write_text("# Index\n")
    (tmp_path / "wiki/log.md").write_text("# Log\n")
    (tmp_path / "wiki/hot.md").write_text("# Hot\n")
    (tmp_path / ".manifest.json").write_text("{}")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def page_factory(tmp_wiki):
    """Write a wiki page with given frontmatter+body and return path."""
    def _make(category, slug, *, title=None, aliases=None, sources=None,
              tags=None, body="content"):
        meta = {
            "title": title or slug,
            "category": category,
            "tags": tags or [],
            "aliases": aliases or [],
            "sources": sources or [],
            "summary": "",
            "created": "2026-01-01",
            "updated": "2026-01-01",
        }
        # minimal YAML emitter (avoid PyYAML dep)
        lines = ["---"]
        for k, v in meta.items():
            if isinstance(v, list):
                lines.append(f"{k}: [{', '.join(repr(x) for x in v)}]")
            else:
                lines.append(f"{k}: {v!r}")
        lines.append("---\n")
        path = tmp_wiki / "wiki" / category / f"{slug}.md"
        path.write_text("\n".join(lines) + body)
        return path
    return _make
