"""Exercise the real Pages template before and after the installer release."""

import io
import json
from pathlib import Path

import pytest

import site_downloads


@pytest.mark.parametrize("with_installer", [False, True])
def test_published_downloads(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    with_installer: bool,
) -> None:
    """Resolve both buttons, ignoring incomplete uploads and unrelated files."""
    tag = "v1.4.0" if with_installer else "v1.3.0"
    stem = f"glidepath-{tag[1:]}-windows-x64"
    portable = f"{stem}.exe"
    setup = f"{stem}-setup.exe"
    release = {
        "tag_name": tag,
        "assets": [
            {"name": portable, "state": "uploaded"},
            {"name": setup, "state": "uploaded" if with_installer else "new"},
            {"name": "unexpected.exe", "state": "uploaded"},
        ],
    }
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(release)))
    site_downloads.main()
    html = capsys.readouterr().out
    root = f"https://github.com/williajm/glidepath/releases/download/{tag}"
    primary = setup if with_installer else portable
    assert html.count(f'href="{root}/{primary}"') == 2
    assert f'href="{root}/{portable}"' in html
    assert ("Start menu" in html) == with_installer
    assert ("portable only" in html) != with_installer
    assert "{{" not in html
    assert "unexpected.exe" not in html


def test_missing_download_stops_deployment() -> None:
    """Keep the live website intact when the release metadata is unusable."""
    assets = {"unrelated.exe"}
    with pytest.raises(ValueError, match="Missing Windows download"):
        site_downloads.render_downloads("", "v1.4.0", assets)
    with pytest.raises(ValueError, match="Unexpected release tag"):
        site_downloads.render_downloads("", "v1.4.0/other", assets)
    with pytest.raises(ValueError, match="Unexpected release tag"):
        site_downloads.render_downloads("", "v1.4.\N{ARABIC-INDIC DIGIT ZERO}", assets)
