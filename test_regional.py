import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import regional as r

class RegionalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.url="https://example.org/live.m3u8"
        self.station=dict(region="uk",id="Test.uk@SD",name="Test",group="Kids",
                          host="example.org",pin=hashlib.sha256(self.url.encode()).hexdigest())
        self.stream=dict(channel="Test.uk",feed="SD",url=self.url,labels=["Geo-blocked"])
        self.blocks=[dict(channel="Other.uk",reason="dmca")]

    def run_export(self):
        return r.export("uk",[self.station],[self.stream],self.blocks,self.folder)

    def test_region_and_pin(self):
        with patch.object(r,"hls") as hls:
            self.assertTrue(self.run_export())
            hls.assert_called_once_with(self.url,self.station["id"])
            self.assertEqual((self.folder/"uk.m3u").stat().st_mode & 0o777,0o600)

    def test_no_substitution(self):
        self.stream["url"]="https://example.org/new.m3u8"
        with patch.object(r,"hls") as hls:
            self.assertFalse(self.run_export())
            hls.assert_not_called()
            self.assertFalse((self.folder/"uk.m3u").exists())

    def test_protected_output(self):
        prior=self.folder/"uk.m3u"
        prior.write_text("prior")
        with patch.object(r,"hls",side_effect=HTTPError(self.url,403,"Denied",None,None)):
            self.assertFalse(self.run_export())
            self.assertEqual(prior.read_text(),"prior")

    def test_regions(self):
        rows=json.loads(Path("regional.json").read_text())
        self.assertEqual(len(rows),len({row["id"] for row in rows}))
        for row in rows:
            self.assertNotIn("url",row)
            self.assertRegex(row["pin"],r"^[0-9a-f]{64}$")
