from pathlib import Path

from borderless.api.schema import schema


def test_committed_sdl_matches_code():
    """frontend codegen reads backend/schema.graphql; regenerate with `make schema` if this fails."""
    sdl = (Path(__file__).resolve().parents[1] / "schema.graphql").read_text()
    assert sdl.strip() == schema.as_str().strip()
