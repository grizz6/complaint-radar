import sys
import zipfile
from pathlib import Path

import pytest

shapefile = pytest.importorskip("shapefile")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboards"))
from us_map import area, outlines  # noqa: E402


def write(folder: Path, *rings: list[tuple[float, float]]) -> Path:
    """A shapefile with one state, made the way the Census Bureau's file is."""
    with shapefile.Writer(str(folder / "states")) as out:
        out.field("STUSPS", "C", 2)
        out.poly([list(ring) for ring in rings])
        out.record("CO")
    packed = folder / "states.zip"
    with zipfile.ZipFile(packed, "w") as bundle:
        for part in folder.glob("states.[sd]*"):
            if part != packed:
                bundle.write(part, part.name)
    return packed


COLORADO = [(-109.05, 37), (-109.05, 41), (-102.05, 41), (-102.05, 37), (-109.05, 37)]
ISLAND = [(-100, 37), (-100, 37.1), (-99.9, 37.1), (-99.9, 37), (-100, 37)]


def test_a_state_keeps_its_real_size_and_its_name_fits_inside(tmp_path: Path) -> None:
    state = next(outlines(write(tmp_path, ISLAND, COLORADO)))
    assert state.code == "CO"
    # Colorado covers about 269,600 square kilometers.
    assert abs(area(state.pieces[0])) == pytest.approx(269_600, rel=0.01)
    xs, ys = zip(*state.pieces[0], strict=True)
    assert min(xs) < state.label[0] < max(xs)
    assert min(ys) < state.label[1] < max(ys)
    assert state.room > 150


def test_a_hole_is_refused_rather_than_drawn_over(tmp_path: Path) -> None:
    lake = [(-106, 39), (-105, 39), (-105, 40), (-106, 40), (-106, 39)]
    with pytest.raises(ValueError, match="hole"):
        next(outlines(write(tmp_path, COLORADO, lake)))
