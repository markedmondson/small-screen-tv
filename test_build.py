import gzip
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
        b.render(self.folder,self.rows,{b.SAV: b.from_starts(self.s)})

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
            start = b.dt.datetime(2026,1,1,tzinfo=b.dt.UTC)
            times = [start + b.dt.timedelta(hours=i) for i in range(3)]
            schedules = {r["id"]: b.from_starts([(t,r["name"]) for t in times]) for r in self.rows}
            b.render(folder,self.rows,schedules)
            b.validate(folder,self.rows)
            self.assertEqual((folder/"bbc.m3u").read_text(), (folder/"index.m3u").read_text())
            self.assertIn('x-tvg-url="https://', (folder/"bbc.m3u").read_text().splitlines()[0])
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

    def test_bbc_guide_requires_every_enabled_live_station(self):
        if not self.rows:
            self.skipTest("All BBC entries removed")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            row = self.rows[0]
            b.render(folder, [row], {})
            with self.assertRaisesRegex(ValueError, row["id"]):
                b.validate(folder, [row])
            start = b.dt.datetime(2026,1,1,tzinfo=b.dt.UTC)
            show = b.Programme(start,start+b.dt.timedelta(minutes=10),"First", "A & B")
            overlap = b.Programme(start+b.dt.timedelta(minutes=5),start+b.dt.timedelta(minutes=20),"Second")
            b.render(folder, [row], {row["id"]: [show,overlap]})
            self.assertEqual(b.ET.parse(folder/"guide.xml").findtext("programme/sub-title"), "A & B")
            with self.assertRaisesRegex(ValueError, "overlapping"):
                b.validate(folder, [row])

    def test_bbc_broadcast_times_and_identity(self):
        day = b.dt.date(2026,7,8)
        service = "bbc_one_london"
        first = dict(service_id=service, scheduled_start="2026-07-08T06:00:00+01:00",
                     scheduled_end="2026-07-08T06:15:00+01:00",
                     episode=dict(title="Morning", subtitle="London"))
        last = dict(service_id=service, scheduled_start="2026-07-08T18:00:00Z",
                    scheduled_end="2026-07-09T01:00:00Z", episode=dict(title="Evening"))
        def schedule(station=service, **changes):
            return json.dumps(dict(schedule=dict(channel=dict(id=station),elements=[dict(first,**changes),last])))
        with patch.object(b, "fetch", return_value=schedule()) as fetch:
            shows = b.bbc_day(service, day)
            self.assertEqual(fetch.call_args.args[0], "https://ibl.api.bbci.co.uk/ibl/v1/channels/bbc_one_london/schedule/2026-07-08")
            self.assertEqual(b.stamp(shows[0].start), "20260708050000 +0000")
            self.assertEqual(b.stamp(shows[0].stop), "20260708051500 +0000")
            self.assertEqual(shows[0].subtitle, "London")
            self.assertEqual(b.stamp(shows[1].stop), "20260709010000 +0000")
        for bad in [schedule("bbc_one_wales"), schedule(service_id="cbbc"),
                    schedule(scheduled_start="2026-07-08T06:00:00"),
                    schedule(scheduled_end="2026-07-08T04:00:00Z"),
                    schedule(scheduled_start="2026-07-07T06:00:00Z")]:
            with patch.object(b, "fetch", return_value=bad), self.assertRaises(ValueError):
                b.bbc_day(service, day)

    def test_overnight_broadcast_repeated_across_days(self):
        now = b.dt.datetime(2026,12,28,4,tzinfo=b.dt.UTC)
        def day_schedule(service, day):
            self.assertEqual(service, "bbc_four")
            start = b.dt.datetime.combine(day, b.dt.time(5,30), b.dt.UTC)
            tomorrow = start + b.dt.timedelta(days=1)
            return [b.Programme(start, start+b.dt.timedelta(hours=13), "Off air"),
                    b.Programme(start+b.dt.timedelta(hours=13), tomorrow, "Film"),
                    b.Programme(tomorrow, tomorrow+b.dt.timedelta(hours=13), "Off air")]
        with patch.object(b, "bbc_day", side_effect=day_schedule):
            shows = b.bbc_listings("BBCFour.uk@UK", now)
        self.assertEqual(shows[0].title, "Film")
        self.assertLessEqual(shows[0].start, now)
        self.assertEqual(len(shows), 8)
        self.assertTrue(all(a.stop == c.start for a,c in zip(shows,shows[1:])))

    def test_earth_uses_only_pinned_us_channel_and_removes_duplicates(self):
        now = b.dt.datetime(2026,12,28,4,tzinfo=b.dt.UTC)
        channel = f'<channel id="{b.ROKU_EARTH}"><display-name>BBC Earth</display-name></channel>'
        def programme(start, stop):
            return (f'<programme channel="{b.ROKU_EARTH}" start="{start} -0500" stop="{stop} -0500">'
                    '<title>Wildlife</title><episode-num system="onscreen">S01E02</episode-num></programme>')
        first = programme("20261227223000", "20261227233000")
        future = programme("20261228233000", "20261229003000")
        other = '<programme channel="other"><title>Unrelated channel</title></programme>'
        data = f'<tv>{channel}{other}{first}{first}{future}</tv>'
        with patch.object(b, "fetch", return_value=gzip.compress(data.encode())):
            shows = b.bbc_listings(b.BBC_EARTH, now)
        self.assertEqual(len(shows), 2)
        self.assertEqual(b.stamp(shows[0].start), "20261228033000 +0000")
        self.assertEqual(shows[0].episode, "S01E02")
        for bad in (data.replace("BBC Earth","Other"), data.replace(b.ROKU_EARTH,"unknown"),
                    data.replace(future,""), data.replace("Wildlife","BBC Earth")):
            with patch.object(b, "fetch", return_value=gzip.compress(bad.encode())), self.assertRaises(ValueError):
                b.bbc_listings(b.BBC_EARTH, now)
