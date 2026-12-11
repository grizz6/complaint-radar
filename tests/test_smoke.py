from complaint_radar import __version__
from complaint_radar.cli import SOURCES


def test_package_imports() -> None:
    assert __version__
    assert list(SOURCES) == ["cfpb_complaints", "fdic", "hmda", "census", "cfpb_narratives"]
