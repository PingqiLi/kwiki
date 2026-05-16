"""Test that clip.py routes all source types to raw/ (flat), not subdirs."""
import importlib.util
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("clip_mod", SCRIPT_DIR / "clip.py")
clip_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clip_mod)


def test_clip_web_suggested_path_is_flat():
    """Web clipper should suggest raw/<slug>.md (flat), not a numbered subdir."""
    result = clip_mod.clip_web("https://example.com/some-post")
    assert result["status"] == "needs_webfetch"
    assert result["suggested_path"].startswith("raw/")
    # No nested numbered subdir:
    parts = Path(result["suggested_path"]).parts
    assert parts[0] == "raw"
    assert len(parts) == 2, f"Expected raw/<file>, got {result['suggested_path']}"
    # Category field reflects flat layout:
    assert result["category"] == "raw"
