"""Keep the standalone Workbench guide and its release files in sync."""

import hashlib
from zipfile import ZipFile

from scripts.package_workbench import PACKAGE, contents
from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
PAGE = "ai-workbench.html"
TUTORIAL = "ai-workbench-guide.html"
FILES = ROOT / "downloads" / "ai-workbench"


class Guide(HTMLParser):
    def __init__(self, page=PAGE):
        super().__init__()
        self.ids = []
        self.links = []
        self.downloads = set()
        self.screenshots = {}
        self.controls = []
        self.feed((ROOT / page).read_text(encoding="utf-8"))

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
        for name in (PAGE, TUTORIAL):
            self.assertIn("https://tim-umbach.de/" + name, [url.text for url in urls])

    def test_guide_targets(self):
        pages = {name: Guide(name) for name in (PAGE, TUTORIAL)}
        self.assertEqual(pages[PAGE].controls, ["agent", "music", "research"])
        self.assertIn(TUTORIAL, [link.path for link in pages[PAGE].links])
        for page, guide in pages.items():
            self.assertEqual(len(guide.ids), len(set(guide.ids)))
            for target in guide.controls:
                self.assertIn(target, guide.ids)
            for link in guide.links:
                if link.scheme:
                    continue
                target = link.path or page
                self.assertTrue((ROOT / target).exists(), link.path)
                if link.fragment and target in pages:
                    self.assertIn(link.fragment, pages[target].ids)

    def test_tutorial(self):
        guide = Guide(TUTORIAL)
        self.assertNotIn("modes", Guide().ids)
        for topic in ("modes", "local", "cloud", "permissions", "network", "backup", "transfer"):
            self.assertIn(topic, guide.ids)
            self.assertIn(topic, [link.fragment for link in guide.links])
        for name in ("router", "confirm"):
            self.assertTrue(guide.screenshots[f"assets/workbench/{name}.png"].strip())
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
        self.assertEqual(Guide().downloads, scripts | {PACKAGE, sums, FILES / "README.md", FILES / "QUICKSTART.md"})
        self.assertEqual(set(FILES.iterdir()), Guide().downloads - {PACKAGE})
        expected = [hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name
                    for path in sorted(scripts)]
        self.assertEqual(sums.read_text().splitlines(), expected)

    def test_offline_package(self):
        expected = {"ai-workbench/" + name: data for name, data in contents()}
        with ZipFile(PACKAGE) as archive:
            self.assertEqual(sorted(archive.namelist()), sorted(expected))
            for path, data in expected.items():
                self.assertEqual(archive.read(path), data, path)
                if path.endswith(".sh"):
                    self.assertTrue(archive.getinfo(path).external_attr >> 16 & 0o100)
