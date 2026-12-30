"""Bundle the reviewed Workbench release and offline guide from this checkout."""

from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "downloads/ai-workbench.zip"
PAGES = ("ai-workbench.html", "ai-workbench-guide.html")
DOWNLOADS = ("install-ai-workbench.sh", "test-ai-workbench.sh", "uninstall-ai-workbench.sh",
             "README.md", "QUICKSTART.md", "SHA256SUMS.txt")


def offline_html(page):
    # Keep both Workbench pages local. Route the rest of the portfolio online.
    def rewrite(match):
        href = match[1]
        if href.startswith("downloads/ai-workbench/"):
            href = href.split("/")[-1]
        elif not href.startswith(("#", "assets/", "https:", *PAGES)):
            href = "https://tim-umbach.de/" + href.removeprefix("./")
        return f'href="{href}"'

    html = (ROOT / page).read_text(encoding="utf-8")
    # Keep analytics and its consent prompt out of the offline guide.
    html = "".join(line for line in html.splitlines(keepends=True) if "assets/analytics." not in line)
    return re.sub(r'href="([^"]+)"', rewrite, html).encode()


def contents():
    for name in DOWNLOADS:
        yield name, (ROOT / "downloads/ai-workbench" / name).read_bytes()
    for page in PAGES:
        yield page, offline_html(page)
    for name in ("styles.css", "workbench.css", "workbench.js", "workbench-night.svg",
                 "density-ridges-icon.svg", "density-ridges.webp"):
        yield "assets/" + name, (ROOT / "assets" / name).read_bytes()
    for path in sorted((ROOT / "assets/workbench").glob("*.png")):
        yield path.relative_to(ROOT).as_posix(), path.read_bytes()


if __name__ == "__main__":
    with ZipFile(PACKAGE, "w") as archive:
        for name, data in contents():
            entry = ZipInfo("ai-workbench/" + name)
            entry.create_system = 3
            entry.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            archive.writestr(entry, data, compress_type=ZIP_DEFLATED)
