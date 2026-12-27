import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import build as b

class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.rows = [dict(id=b.SAV,name="Example",group="together",url="https://example.org/live")]
        self.s = [(b.dt.datetime(2026,1,1,tzinfo=b.dt.timezone.utc)+b.dt.timedelta(hours=i),"A & B") for i in range(25)]
        b.render(self.folder,self.rows,self.s)

    def test_xml(self):
        b.validate(self.folder,self.rows)
        self.assertIn("A &amp; B",(self.folder/"guide.xml").read_text())

    def test_single_live_playlist(self):
        self.assertEqual({p.name for p in self.folder.glob("*.m3u")}, {"together.m3u","index.m3u"})
        self.assertEqual({p.get("channel") for p in b.ET.parse(self.folder/"guide.xml").findall("programme")}, {b.SAV})

    def test_web_links_stay_out_of_playlists(self):
        page = (self.folder/"index.html").read_text()
        playlist = (self.folder/"together.m3u").read_text()
        for link in ("bbc.co.uk/tv/cbeebies", "youtube.com/channel/", "premierleague.com/en/video", "fubo.tv/stream/canada"):
            self.assertIn(link, page)
            self.assertNotIn(link, playlist)

    def test_combined_guide_and_entries(self):
        combined = self.folder / "index.m3u"
        lines=combined.read_text().splitlines()
        self.assertTrue(lines[0].startswith('#EXTM3U x-tvg-url="https://'))
        self.assertTrue(lines[0].endswith('/guide.xml"'))
        self.assertEqual(lines[1:],(self.folder/"together.m3u").read_text().splitlines()[1:])
        combined.write_text(combined.read_text()+"#EXTINF:-1,Duplicate\nhttps://example.org/live\n")
        with self.assertRaises(ValueError):
            b.validate(self.folder,self.rows)

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            b.validate(self.folder,self.rows+self.rows[:1])

    def test_bad_source(self):
        for bad in ["https://invalid.example/live.m3u8","https://hls.savoir.media/live.m3u8?token=x"]:
            with self.assertRaises(ValueError):
                b.check(dict(self.rows[0],url=bad,evidence="https://example.org"),[])

    def test_blocklist_applies_across_feeds(self):
        b.check_blocklist(self.rows, [{"channel":"Other.ca", "reason":"dmca"}])
        for reason in ("dmca", "nsfw"):
            with self.assertRaisesRegex(ValueError, reason):
                b.check_blocklist(self.rows, [{"channel":b.SAV.split("@")[0],"reason":reason}])

    def test_reviewed_source_notice(self):
        row = dict(self.rows[0],id="Test.ca@SD",evidence="https://example.org/")
        entry = dict(channel="Test.ca",reason="dmca")
        b.check_blocklist([row],[entry])
        with self.assertRaises(ValueError):
            b.check_blocklist([row],[dict(entry,reason="nsfw")])

    def test_bc_schedule(self):
        shows=[dict(type="schedule",channel="prime",title="Knowledge Kids" if h==6 else "Example",
                    date=f"2026-12-27T{h:02d}:00:00-07:00") for h in [0,2,4,6,12,15,18,20,22]]
        payload=json.dumps({"schedule":shows},separators=(",",":"))
        page="self.__next_f.push([1,"+json.dumps(payload)+"])"
        result=b.knowledge(b.dt.date(2026,12,27),page)
        self.assertEqual(result[3][0].hour,13)
        self.assertEqual(result[3][1],"Knowledge Kids")
        with self.assertRaises(ValueError):
            b.knowledge(b.dt.date(2026,12,28),page)

    def test_bc_pin(self):
        row=dict(group="bc",id=b.KN,name="Knowledge Network",url=b.KN_URL,evidence="https://www.knowledge.ca/live")
        stream=dict(channel="KnowledgeNetwork.ca",feed="SD",url=b.KN_URL,labels=["Geo-blocked"])
        with patch.object(b,"hls") as probe:
            b.check(row,[stream])
            probe.assert_called_once_with(b.KN_URL,b.KN)
            with self.assertRaises(ValueError):
                b.check(dict(row,url=b.KN_URL+"2"),[stream])

    def test_blocklist_failure(self):
        for entries in (None, [], [{}]):
            with self.assertRaises(ValueError):
                b.check_blocklist(self.rows, entries)

    def test_restricted_or_missing_labels_before_probe(self):
        row = dict(self.rows[0], url="https://hls.savoir.media/live/stream.m3u8",
                   evidence="https://savoir.media/")
        channel,feed = row["id"].split("@")
        with patch.object(b,"fetch") as fetch:
            for labels in (["Geo-blocked"], ["Not 24/7"], None):
                stream = dict(channel=channel,feed=feed,url=row["url"],labels=labels)
                with self.assertRaisesRegex(ValueError, "flagged"):
                    b.check(row, [stream])
            fetch.assert_not_called()

    def test_corrupt_guide(self):
        (self.folder/"guide.xml").write_text("<tv/>")
        with self.assertRaises(ValueError):
            b.validate(self.folder,self.rows)

    def test_stale(self):
        with self.assertRaises(ValueError):
            b.listings(b.dt.date(2026,1,1),"<h4>mercredi 31 décembre</h4>")

    def test_on_failure(self):
        with patch.object(b,"fetch",side_effect=OSError), patch.object(b,"render") as render:
            with self.assertRaises(OSError):
                b.main()
            render.assert_not_called()

    def test_swapped(self):
        f = next(self.folder.glob("*.m3u"))
        f.write_text(f.read_text().replace("https://","http://"))
        with self.assertRaises(ValueError):
            b.validate(self.folder,self.rows)

class BBCTests(unittest.TestCase):
    def setUp(self):
        self.rows=[r for r in json.loads(Path("channels.json").read_text()) if r["group"]=="bbc"]
        self.catalogue=[dict(channel=r["id"].split("@")[0],feed=r["id"].split("@")[1],
                             url=r["url"], labels=["Geo-blocked"]) for r in self.rows]

    def test_regional_list_does_not_probe(self):
        if not self.rows:
            self.skipTest("All BBC entries removed")
        with patch.object(b,"fetch",side_effect=OSError("offline")) as probe:
            for row in self.rows:
                b.check(row,self.catalogue)
            probe.assert_not_called()
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp)
            b.render(folder,self.rows,[])
            b.validate(folder,self.rows)
            self.assertEqual((folder/"bbc.m3u").read_text().count("#EXTINF:"),len(self.rows))
            self.assertIn('href="bbc.m3u"',(folder/"index.html").read_text())
            self.assertNotIn("brightcove",(folder/"bbc.m3u").read_text())

    def test_bbc_policy(self):
        if not self.rows:
            self.skipTest("All BBC entries removed")
        row=self.rows[0]
        for catalogue in ([],[dict(self.catalogue[0],user_agent="special")],
                          [dict(self.catalogue[0],labels=[])], [dict(self.catalogue[0],feed="other")]):
            with self.assertRaises(ValueError):
                b.check(row,catalogue)
        for url in (row["url"]+"?token=x", "https://example.org/live.m3u8"):
            with self.assertRaises(ValueError):
                b.check(dict(row,url=url),[dict(self.catalogue[0],url=url)])
