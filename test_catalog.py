import json
import unittest
from unittest.mock import patch

import catalog


class Releases(unittest.TestCase):
    def setUp(self):
        self.app = catalog.LEGACY
        self.asset = "Archive-Scout-0.1.0-x86_64.flatpak"
        prefix = "https://github.com/skyarse/Archive-Scout/releases/download/v0.1.0/"
        self.release = {
            "tag_name": "v0.1.0", "prerelease": False, "draft": False,
            "assets": [{"name": name, "digest": "sha256:" + digest,
                        "browser_download_url": prefix + name}
                       for name, digest in [(self.asset, catalog.LEGACY_SHA), ("SHA256SUMS", "a" * 64)]],
        }
        self.plan = catalog.resolve(self.app, self.release)

    def test_exact_stable_asset(self):
        self.assertEqual(self.plan["bundle"], catalog.LEGACY_SHA)
        for flag in ["draft", "prerelease"]:
            with self.assertRaises(ValueError):
                catalog.resolve(self.app, {**self.release, flag: True})
        self.release["assets"][0]["browser_download_url"] = "https://example.org/other"
        with self.assertRaises(ValueError):
            catalog.resolve(self.app, self.release)

    def test_missing_release_assets(self):
        for asset in self.release["assets"]:
            with self.subTest(asset=asset["name"]):
                incomplete = [a for a in self.release["assets"] if a != asset]
                with self.assertRaisesRegex(ValueError, "Missing release asset") as error:
                    catalog.resolve(self.app, {**self.release, "assets": incomplete})
                self.assertIn(asset["name"], str(error.exception))

    def test_insecure_url_is_rejected_before_download(self):
        with patch("catalog.urllib.request.urlopen") as fetch:
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                catalog.download("http://example.org/bundle", 100)
            fetch.assert_not_called()

    def test_mismatched_checksum(self):
        bad = ("0" * 64 + "  " + self.asset).encode()
        with patch("catalog.download", return_value=bad), self.assertRaises(ValueError):
            catalog.fetch(self.app, self.plan)

    def test_corrupt_download(self):
        with patch("catalog.urllib.request.urlopen") as fetch:
            r = fetch.return_value.__enter__.return_value
            r.url = "https://example.org/bundle"
            r.read.return_value = b"corrupt"
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                catalog.download(r.url, 100, catalog.LEGACY_SHA)

    def test_preserve_previous_catalog(self):
        old = {self.app: self.plan}
        catalog.compare(old, old)
        catalog.compare(old, {self.app: dict(self.plan, tag="v0.1.1")})
        for new in [{}, {self.app: dict(self.plan, tag="v0.0.1")},
                    {self.app: dict(self.plan, bundle="b" * 64)}]:
            with self.assertRaises(ValueError):
                catalog.compare(old, new)

    def test_failed_release_lookup_is_not_an_empty_release(self):
        with patch("catalog.download", side_effect=TimeoutError), self.assertRaises(TimeoutError):
            catalog.plan()
        with patch("catalog.download", return_value=b"invalid"), self.assertRaises(json.JSONDecodeError):
            catalog.plan()

    def test_missing_app_is_not_published(self):
        with self.assertRaises(ValueError):
            catalog.prepare({})

    def test_planlet_stable_asset(self):
        prefix = "https://github.com/skyarse/Planlet/releases/download/v5.3.2/"
        bundle_sha = "c" * 64
        release = {
            "tag_name": "v5.3.2", "prerelease": False, "draft": False,
            "assets": [
                {"name": "Planlet-5.3.2-x86_64.flatpak", "digest": "sha256:" + bundle_sha,
                 "browser_download_url": prefix + "Planlet-5.3.2-x86_64.flatpak"},
                {"name": "SHA256SUMS", "digest": "sha256:" + "d" * 64,
                 "browser_download_url": prefix + "SHA256SUMS"},
            ],
        }
        resolved = catalog.resolve("io.github.skyarse.Planlet", release)
        self.assertEqual(resolved, {"tag": "v5.3.2", "bundle": bundle_sha, "checksums": "d" * 64})
