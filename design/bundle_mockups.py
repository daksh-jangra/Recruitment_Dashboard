#!/usr/bin/env python3
"""Make single-file copies of the mockups (CSS copied into each page).

Some design tools import one HTML file at a time and do not pick up a linked
stylesheet. This writes design/standalone/<page>.html with hr.css inlined.
The folder is gitignored: design/mockups/ stays the one source to edit.

Usage (from the project folder):
    python3 design/bundle_mockups.py
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "mockups"
OUT = HERE / "standalone"
LINK = '<link rel="stylesheet" href="hr.css">'


def main() -> None:
    css = (SRC / "hr.css").read_text(encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    count = 0
    for page in sorted(SRC.glob("*.html")):
        html = page.read_text(encoding="utf-8")
        if LINK not in html:
            raise SystemExit(f"{page.name}: stylesheet link not found")
        (OUT / page.name).write_text(html.replace(LINK, f"<style>\n{css}</style>"), encoding="utf-8")
        count += 1
    print(f"Wrote {count} pages to {OUT.relative_to(HERE.parent)}/")


if __name__ == "__main__":
    main()
