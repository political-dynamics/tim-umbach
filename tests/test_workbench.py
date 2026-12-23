"""Keep the standalone Workbench guide and its release files in sync."""

import hashlib
from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
PAGE = "ai-workbench.html"
FILES = ROOT / "downloads" / "ai-workbench"


class Guide(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.links = []
        self.downloads = set()
        self.screenshots = {}
        self.controls = []
        self.feed((ROOT / PAGE).read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if "id" in fields:
            self.ids.append(fields["id"])
        if "aria-controls" in fields:
            self.controls.append(fields["aria-controls"])
        if tag == "img":
            self.screenshots[fields["src"]] = fields.get("alt", "")
        if "download" in fields:
            self.downloads.add(ROOT / fields["href"])
        for attr in ("href", "src"):
            if attr in fields:
                self.links.append(urlsplit(fields[attr]))


class WorkbenchTests(unittest.TestCase):
    def test_navigation(self):
        for page in ROOT.glob("*.html"):
            html = page.read_text(encoding="utf-8")
            if 'class="nav-work-menu' in html:
                self.assertIn(f'href="{PAGE}"', html, page.name)
        urls = ElementTree.parse(ROOT / "sitemap.xml").findall(".//{*}loc")
        self.assertIn("https://tim-umbach.de/" + PAGE, [url.text for url in urls])

    def test_guide_targets(self):
        guide = Guide()
        self.assertEqual(len(guide.ids), len(set(guide.ids)))
        self.assertEqual(guide.controls, ["agent", "music", "research"])
        for target in guide.controls:
            self.assertIn(target, guide.ids)
        for link in guide.links:
            if link.scheme:
                continue
            if link.path:
                self.assertTrue((ROOT / link.path).exists(), link.path)
            elif link.fragment:
                self.assertIn(link.fragment, guide.ids)

    def test_tutorial(self):
        guide = Guide()
        self.assertIn("tutorial", guide.ids)
        self.assertIn("tutorial", [link.fragment for link in guide.links])
        for step in ("launch", "models", "download", "processor", "workspace", "access"):
            with self.subTest(step=step):
                self.assertIn(step, guide.ids)
                self.assertIn(step, [link.fragment for link in guide.links])
                path = f"assets/workbench/{step}.png"
                self.assertTrue(guide.screenshots[path].strip())
                self.assertIn(path, [link.path for link in guide.links])

    def test_downloads(self):
        scripts = {FILES / f"{action}-ai-workbench.sh" for action in ("install", "test", "uninstall")}
        sums = FILES / "SHA256SUMS.txt"
        self.assertEqual(Guide().downloads, scripts | {sums, FILES / "README.md", FILES / "QUICKSTART.md"})
        self.assertEqual(set(FILES.iterdir()), Guide().downloads)
        expected = [hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name
                    for path in sorted(scripts)]
        self.assertEqual(sums.read_text().splitlines(), expected)
