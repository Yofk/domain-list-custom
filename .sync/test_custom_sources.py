"""Regression tests for required custom domain-set sources (no network)."""
import importlib.util
import pathlib
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    "custom_sources", pathlib.Path(__file__).with_name("custom-sources.py")
)
custom = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(custom)


class CustomSourcesTests(unittest.TestCase):
    def test_domainset_preserves_exact_and_suffix(self):
        self.assertCountEqual(
            custom.parse_domainset("# comment\r\n+.Example.com\r\nvideo.example.net\n\n"),
            ["DOMAIN-SUFFIX,example.com", "DOMAIN,video.example.net"],
        )

    def test_rejects_empty_and_invalid_sources(self):
        for text in ("", "# comments only\n", "<html>error</html>", "DOMAIN,example.com", "+.com", "127.0.0.1", "+.bad_domain.com"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                custom.parse_domainset(text)

    def test_download_failure_is_fatal(self):
        with mock.patch.object(custom.urllib.request, "urlopen", side_effect=OSError("DNS unavailable")), mock.patch.object(custom.time, "sleep"):
            with self.assertRaises(RuntimeError):
                custom.download("https://unavailable.invalid/direct.txt")

    def test_invalid_http_success_is_fatal(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = b"<html>not a domain set</html>"
        with mock.patch.object(custom.urllib.request, "urlopen", return_value=response), mock.patch.object(custom.time, "sleep"):
            with self.assertRaises(RuntimeError):
                custom.download("https://example.org/direct.txt")

    def test_final_merge_restores_direct_even_if_removed_by_proxy(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "cn.list").write_text("DOMAIN-SUFFIX,cn\n")
            (root / "media.list").write_text("DOMAIN-SUFFIX,media.example\n")
            (root / "proxy.list").write_text("DOMAIN-SUFFIX,microsoftpersonalcontent.com\nDOMAIN,cdn.microsoftpersonalcontent.com\nDOMAIN-SUFFIX,other.example\n")
            # This direct suffix is in upstream proxy; final CN must still include it.
            sources = {
                "cn": ["DOMAIN-SUFFIX,microsoftpersonalcontent.com"],
                "media": ["DOMAIN-SUFFIX,download.example", "DOMAIN,video.example.net"],
            }
            custom.merge(sources, root)
            for name, rules in sources.items():
                self.assertLessEqual(set(rules), set((root / f"{name}.list").read_text().splitlines()))
            self.assertEqual((root / "proxy.list").read_text(), "DOMAIN-SUFFIX,other.example\n")
            once = [(root / f"{name}.list").read_bytes() for name in sources]
            custom.merge(sources, root)
            self.assertEqual(once, [(root / f"{name}.list").read_bytes() for name in sources])

    def test_missing_generated_output_is_fatal(self):
        with tempfile.TemporaryDirectory() as td, self.assertRaises(FileNotFoundError):
            custom.merge({"cn": ["DOMAIN-SUFFIX,example.com"]}, pathlib.Path(td))


if __name__ == "__main__":
    unittest.main()
