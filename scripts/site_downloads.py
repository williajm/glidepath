"""Build static Windows links from the latest published GitHub release.

Pages can deploy between a merge and the matching tag. Use only recognised
assets from one release, never a draft version from pyproject.toml.
"""

import json
import re
import sys
from pathlib import Path

RELEASES = "https://github.com/williajm/glidepath/releases"


def render_downloads(template: str, tag: str, assets: set[str]) -> str:
    """Prefer the installer, keeping portable-only releases downloadable."""
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag, re.ASCII):
        msg = f"Unexpected release tag: {tag}"
        raise ValueError(msg)
    stem = f"glidepath-{tag[1:]}-windows-x64"
    portable = f"{stem}.exe"
    setup = f"{stem}-setup.exe"
    if portable not in assets:
        msg = f"Missing Windows download for {tag}"
        raise ValueError(msg)

    root = f"{RELEASES}/download/{tag}"
    primary = setup if setup in assets else portable
    # Keep the instructions for the available download next to the button.
    omit = "portable-only" if setup in assets else "installer"
    html = re.sub(rf"<!-- {omit} -->.*?<!-- /{omit} -->", "", template, flags=re.DOTALL)
    return (
        html.replace("{{windows_url}}", f"{root}/{primary}")
        .replace("{{portable_url}}", f"{root}/{portable}")
        .replace("{{release_tag}}", tag)
    )


def main() -> None:
    """Read the release from gh api on stdin and write the Pages index."""
    release = json.load(sys.stdin)
    template = Path("site/index.html").read_text(encoding="utf-8")
    assets = {item["name"] for item in release["assets"] if item["state"] == "uploaded"}
    print(render_downloads(template, release["tag_name"], assets))


if __name__ == "__main__":
    main()
