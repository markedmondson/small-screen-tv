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
        self.assertNotIn('href="music.m3u"', (self.folder/"index.html").read_text())
        self.assertEqual({p.get("channel") for p in b.ET.parse(self.folder/"guide.xml").findall("programme")}, {b.SAV})

    def test_web_links_stay_out_of_playlists(self):
        page = (self.folder/"index.html").read_text()
        rows = [r for r in json.loads(Path("channels.json").read_text()) if r.get("enabled", True)]
        playlists = b.playlists(rows)
        for link in ("bbc.co.uk/tv/cbeebies", "youtube.com/channel/", "youtube.com/@cocobi_es/live",
                     "premierleague.com/en/video", "fubo.tv/stream/canada"):
            self.assertIn(link, page)
            for name, members in playlists.items():
                self.assertNotIn(link, b.playlist_text(name, members), name)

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

    def test_display_categories_are_independent_of_playlist_files(self):
        rows = json.loads(Path("channels.json").read_text())
        labels = {r["id"]: b.group_label(r) for r in rows}
        for key, expected in {
            "CBeebies.uk@SD": "Kids", "CBBC.uk@SD": "Kids",
            "BBCOne.uk@London": "General", "BBCFour.uk@UK": "General",
            b.CBC: "General", b.KN: "Discovery", b.SAV: "Discovery",
            b.BBC_EARTH: "Discovery", "SDO.sunspots": "Discovery",
            b.DAZN: "General", b.BEIN: "General", b.ROBOT_WARS: "General", b.REWIND: "General",
            b.MTV_CLASSIC: "Music", b.TURTLES: "Kids",
        }.items():
            if key in labels:
                self.assertEqual(labels[key], expected, key)
        self.assertLessEqual(set(labels.values()), {"Kids", "General", "Discovery", "Music"})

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


class CBCTests(unittest.TestCase):
    station = "CBCTelevision.ca@CBUTDT"
    url = "https://cbcrclinear-tor2.akamaized.net/hls/live/20000041/CBCRCLINEAR_TOR_PTV/master_3000.m3u8"
    row = dict(id=station, name="CBC Vancouver", group="bc", url=url,
               evidence="https://gem.cbc.ca/channel/cbc-tv-british-columbia")
    listed = dict(channel="CBCTelevision.ca", feed="CBUTDT", labels=["Geo-blocked"],
                  url="https://cbcrclinear-tor.akamaized.net/hls/live/2042768/CBCRCLINEAR_TOR_14/master5.m3u8")

    def test_only_reviewed_vancouver_address_and_station(self):
        with patch.object(b, "hls") as probe:
            b.check(self.row, [self.listed])
            probe.assert_called_once_with(self.url, self.station)
            b.check(self.row, [dict(self.listed, url=self.url)])
            probe.reset_mock()
            for changes in (dict(feed="CBLTDT"), dict(url="https://example.com/other.m3u8"),
                            dict(user_agent="special"), dict(referrer="https://example.com/"), dict(labels=[])):
                with self.assertRaises(ValueError):
                    b.check(self.row, [dict(self.listed, **changes)])
            for changes in (dict(url=self.listed["url"]), dict(url=self.url+"?token=x"),
                            dict(group="together"), dict(evidence="https://example.com/")):
                with self.assertRaises(ValueError):
                    b.check(dict(self.row, **changes), [self.listed])
            probe.assert_not_called()

    def test_regional_denial_does_not_allow_broken_manifest(self):
        for code in (403, 451, 404):
            error = b.http.HTTPError(self.url, code, "", {}, None)
            with patch.object(b, "fetch", side_effect=error):
                if code == 404:
                    with self.assertRaises(b.http.HTTPError):
                        b.check(self.row, [self.listed])
                else:
                    b.check(self.row, [self.listed])
        with patch.object(b, "fetch", return_value=b"#EXTM3U\n#EXT-X-ENDLIST\n"):
            with self.assertRaises(ValueError):
                b.check(self.row, [self.listed])

    def page(self, day, **changes):
        start = b.dt.datetime.combine(day, b.dt.time(12), b.dt.UTC)
        items = []
        for hour in range(0, 24, 2):
            time = start + b.dt.timedelta(hours=hour)
            end = time + b.dt.timedelta(hours=2, seconds=34 if hour==0 else 0)
            items.append(dict(airDateBegin=time.isoformat(), airDateEnd=end.isoformat(),
                              showTitle=" CBC News " if hour==0 else "Local",
                              episodeTitle="A & B" if hour==0 else None))
        data = dict(channelName="CBC British Columbia", liveId=22,
                    schedule=dict(date=day.isoformat(),feedType="LiveLinear",items=items))
        data.update(changes)
        payload = json.dumps({"props":{"pageProps":{"data":data}}})
        return f'<script id="__NEXT_DATA__" type="application/json">{payload}</script>'.encode()

    def test_cbc_day_identity_and_timestamps(self):
        day = b.dt.date(2026,12,28)
        for page in (b"", self.page(day, liveId=1), self.page(day, channelName="CBC Toronto"),
                     self.page(day-b.dt.timedelta(days=1)), self.page(day).replace(b"+00:00", b""),
                     self.page(day).replace(b" CBC News ", b""), self.page(day).replace(b"T12:", b"T16:")):
            with patch.object(b, "fetch", return_value=page), self.assertRaises(ValueError):
                b.cbc_day(day)

    def test_cbc_early_refresh_overlaps_and_guide_link(self):
        now = b.dt.datetime(2026,12,28,10,17,tzinfo=b.dt.UTC)
        def gem(url, cap):
            self.assertTrue(url.startswith(self.row["evidence"]+"?date="))
            return self.page(b.dt.date.fromisoformat(url.split("=")[1]))
        with patch.object(b, "fetch", side_effect=gem):
            shows = b.cbc_listings(now)
        self.assertEqual(b.stamp(shows[0].start), "20261228100000 +0000")
        self.assertEqual(b.stamp(shows[1].stop), "20261228140000 +0000")
        self.assertEqual(shows[1].title, "CBC News")
        self.assertEqual(shows[1].subtitle, "A & B")
        self.assertTrue(all(a.stop == c.start for a,c in zip(shows,shows[1:])))
        self.assertGreater(shows[-1].stop, now+b.dt.timedelta(days=2))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            b.render(folder, [self.row], {self.station:shows})
            b.validate(folder, [self.row])
            self.assertEqual((folder/"bc.m3u").read_text(), (folder/"index.m3u").read_text())
            root = b.ET.parse(folder/"guide.xml")
            self.assertEqual(root.find("programme").get("channel"), self.station)
            self.assertEqual(root.findtext("programme/sub-title"), "A & B")


class KidsTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(Path("channels.json").read_text())
        self.kids = [r for r in self.rows if r["group"] == "kids"]

    def test_only_approved_kids_streams_pass(self):
        for row in self.kids:
            key = row["id"]
            channel, feed = key.split("@")
            stream = dict(channel=channel, feed=feed, url=row["url"], labels=[])
            if key == b.CBC_KIDS:
                stream.update(channel=None, feed=None, title="CBC Kids Channel", labels=["Geo-blocked"])
            if key == b.NICKTOONS:
                stream.update(labels=["Geo-blocked"], user_agent=b.NICKTOONS_AGENT)
                self.assertNotIn(b.NICKTOONS_AGENT, b.playlist_text("kids", self.kids))
            with self.subTest(key=key), patch.object(b, "hls") as probe:
                b.check(row, [stream])
                probe.assert_called_once_with(row["url"], key)
                probe.reset_mock()
                for changes in (dict(feed="other"), dict(labels=["Not 24/7"]), dict(user_agent="custom"),
                                dict(referrer="https://example.org"), dict(url=row["url"]+"?key=test")):
                    with self.assertRaises(ValueError):
                        b.check(row, [dict(stream, **changes)])
                if key == b.CBC_KIDS:
                    with self.assertRaises(ValueError):
                        b.check(row, [dict(stream, title="CBC News BC")])
                other = row["url"].rsplit("/", 1)[0] + "/alt.m3u8"
                with self.assertRaises(ValueError):
                    b.check(dict(row, url=other), [dict(stream, url=other)])
                probe.assert_not_called()

    def test_redirects_are_station_specific_and_never_published(self):
        destinations = {
            b.NICKTOONS: "https://dai.google.com/linear/hls/pb/event/WZDgqUlxRRyUAa96o_L1Sg/stream/abc:1/master.m3u8",
            **{key: f"https://ipv4.pluto.tv/api/tn/video/playout/v2/stitch/hls/channel/{feed.channel_id}/master.m3u8"
               for key, feed in b.PLUTO_FEEDS.items()},
        }
        rows = {row["id"]: row for row in self.rows}
        for key, dest in destinations.items():
            url = rows[key]["url"]
            redirect = b.http.HTTPError(url, 302, "", {"Location": dest + "?session=temporary"}, None)
            with self.subTest(key=key), patch.object(b, "fetch", side_effect=redirect) as get:
                b.hls(url, key)
                get.assert_called_once_with(url)
                self.assertNotIn("session", b.playlist_text("index", [rows[key]]))
            for bad in (dest.replace("https:", "http:"), dest.replace("/master", "/other/master"),
                        dest.replace("https://", "https://example.org/")):
                with patch.object(b, "redirect_target", return_value=bad), self.assertRaises(ValueError):
                    b.hls(url, key)

    def test_pluto_uses_the_right_feed_and_omits_filler(self):
        now = b.dt.datetime(2026,12,28,6,30,tzinfo=b.dt.UTC)
        slot = dict(start="2026-12-28T06:24:00Z", stop="2026-12-28T06:53:00Z",
                    title="Hey Arnold!", episode={"name": "Dangerous Lumber"})
        data = dict(_id="6452c814939a590008567a3b", name="90's Kids", timelines=[slot, dict(slot, title="90's Kids")])
        with patch.object(b, "fetch", return_value=json.dumps(data)) as get:
            shows = b.extra_listings(b.NINETIES_KIDS, now)
            self.assertIn("/channels/6452c814939a590008567a3b?", get.call_args.args[0])
            self.assertEqual([(p.title,p.subtitle) for p in shows], [("Hey Arnold!", "Dangerous Lumber")])
            self.assertEqual(b.extra_listings(b.NINETIES_KIDS, now + b.dt.timedelta(hours=1)), [])
        for change in (dict(_id="other"), dict(name="90s Kids TV 2"), dict(timelines=[slot, slot])):
            with patch.object(b, "fetch", return_value=json.dumps(dict(data, **change))):
                self.assertEqual(b.extra_listings(b.NINETIES_KIDS, now), [])

    def test_nicktoons_trims_only_subminute_rounding_at_a_programme_boundary(self):
        now = b.dt.datetime(2026,12,28,13,tzinfo=b.dt.UTC)
        xml = """<tv><channel id="mjh-10-nicktoons-90s"><display-name>NickToons 90s</display-name></channel>
          <programme channel="mjh-10-nicktoons-90s" start="20261228124927 +0000" stop="20261228131727 +0000">
            <title>The Fairly Odd Parents</title></programme>
          <programme channel="mjh-10-nicktoons-90s" start="20261228131700 +0000" stop="20261228134500 +0000">
            <title>Hey Arnold!</title></programme></tv>"""
        with patch.object(b, "fetch", return_value=gzip.compress(xml.encode())):
            shows = b.extra_listings(b.NICKTOONS, now)
            self.assertEqual(shows[0].stop, shows[1].start)
            self.assertEqual(b.stamp(shows[1].start), "20261228131700 +0000")
            self.assertEqual(b.extra_listings(b.NICKTOONS, shows[1].start), shows[1:])
        for bad in (xml.replace("131727", "131900"), xml.replace("NickToons 90s", "NickToons")):
            with patch.object(b, "fetch", return_value=gzip.compress(bad.encode())):
                self.assertEqual(b.extra_listings(b.NICKTOONS, now), [])

    def test_kids_and_bbc_can_share_entries_without_duplicates_or_guide_mixups(self):
        rows = [r for r in self.rows if r["group"] in ("kids","bbc")]
        start = b.dt.datetime(2026,12,27,12,tzinfo=b.dt.UTC)
        shows = b.from_starts([(start + b.dt.timedelta(hours=i), "Show") for i in range(4)])
        scheduled = {r["id"]: shows for r in rows if r["id"] not in (b.CBC_KIDS, b.LEGO)}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            b.render(folder, rows, scheduled)
            b.validate(folder, rows)
            kids = (folder/"kids.m3u").read_text()
            bbc = (folder/"bbc.m3u").read_text()
            combined = (folder/"index.m3u").read_text()
            self.assertEqual(kids.splitlines()[0], b.guide_header())
            self.assertEqual(kids.count("#EXTINF:"), kids.count('group-title="Kids"'))
            for r in rows:
                marker = f'tvg-id="{r["id"]}"'
                self.assertEqual(kids.count(marker), int(r["group"]=="kids" or r["id"] in {"CBBC.uk@SD","CBeebies.uk@SD"}))
                self.assertEqual(bbc.count(marker), int(r["group"]=="bbc"))
                self.assertEqual(combined.count(marker), 1)
            if b.PBS_KIDS in scheduled:
                b.render(folder, rows, {k:v for k,v in scheduled.items() if k != b.PBS_KIDS})
                with self.assertRaisesRegex(ValueError, "Missing.*PBSKidsPacific"):
                    b.validate(folder, rows)

    def test_icons_match_in_both_file_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            b.render(folder, self.rows, {})
            playlist = (folder/"index.m3u").read_text().splitlines()
            guide = b.ET.parse(folder/"guide.xml")
            for row in self.rows:
                line = next(line for line in playlist if f'tvg-id="{row["id"]}"' in line)
                self.assertIn(f'tvg-logo="{row["logo"]}"', line)
                self.assertEqual(guide.find(f'channel[@id="{row["id"]}"]/icon').get("src"), row["logo"])
            for bad in ["https://example.com/logo.png", "https://sdo.gsfc.nasa.gov/logo.png?token=test",
                        "https://sdo.gsfc.nasa.gov/a.png\n#EXTINF:bad"]:
                with self.assertRaises(ValueError):
                    b.playlist_text("index", [dict(self.rows[0], logo=bad)])

    def test_pbs_uses_seattle_station_and_absolute_airtimes(self):
        day = b.dt.date(2026,12,27)
        items = [dict(startAt="2026-12-27T08:00:00Z", endAt="2026-12-27T08:30:00Z",
                      showTitle="Arthur", title="A & B"),
                 dict(startAt="2026-12-27T08:30:00Z", endAt="2026-12-28T08:00:00Z",
                      showTitle="Nature Cat", title=None)]
        data = dict(id=b.KCTS_KIDS, shortName="KCTSDT2", date=str(day), items=items)
        def load(**changes):
            return json.dumps({"schedule":dict(data,**changes)}).encode()
        with patch.object(b,"fetch",return_value=load()) as get:
            shows = b.pbs_day(day)
            request = get.call_args.args[0]
            self.assertEqual(json.loads(request.data), dict(date=str(day), timezone="America/Los_Angeles", id=b.KCTS_KIDS))
            self.assertEqual(b.stamp(shows[0].start), "20261227080000 +0000")
            self.assertEqual(shows[0].subtitle, "A & B")
        for bad in (load(id="other"), load(shortName="KCTSDT1"), load(date="2026-12-26"),
                    load(items=items[:1]), load(items=[items[0],dict(items[1],startAt="2026-12-27T08:20:00Z")])):
            with patch.object(b, "fetch", return_value=bad), self.assertRaises(ValueError):
                b.pbs_day(day)

    def test_lego_window_omits_placeholders_and_can_be_unavailable(self):
        now = b.dt.datetime(2026,12,28,4,tzinfo=b.dt.UTC)
        data = ('<tv><channel id="USBA2300001S8"><display-name>The LEGO Channel</display-name></channel>'
                '<programme channel="USBA2300001S8" start="20261228034500 +0000" stop="20261228041500 +0000">'
                '<title>LEGO Channel</title></programme>'
                '<programme channel="USBA2300001S8" start="20261228041500 +0000" stop="20261228044500 +0000">'
                '<title>Join the Club</title></programme></tv>')
        with patch.object(b, "fetch", return_value=gzip.compress(data.encode())):
            self.assertEqual([p.title for p in b.lego_listings(now)], ["Join the Club"])
            self.assertEqual(b.lego_listings(now + b.dt.timedelta(hours=2)), [])
        with patch.object(b, "fetch", side_effect=OSError):
            self.assertEqual(b.lego_listings(now), [])
        with patch.object(b, "fetch", return_value=gzip.compress(data.replace("The LEGO Channel","Other").encode())):
            self.assertEqual(b.lego_listings(now), [])

class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.rows = {r["id"]: r for r in json.loads(Path("channels.json").read_text()) if r.get("enabled", True)}
        self.now = b.dt.datetime(2026, 12, 28, 17, 30, tzinfo=b.dt.UTC)

    def test_general_playlist_matches_the_display_category(self):
        lists = b.playlists(list(self.rows.values()))
        general = b.playlist_text("general", lists["general"])
        self.assertEqual(general.splitlines()[0], b.guide_header())
        self.assertEqual(lists["general"], [r for r in lists["index"] if b.group_label(r) == "General"])
        for key in (b.CBC, "BBCOne.uk@London", b.DAZN, b.BEIN, b.ROBOT_WARS, b.REWIND):
            self.assertIn(self.rows[key], lists["general"])
            self.assertNotIn(self.rows[key], lists["kids"])
        self.assertIn(self.rows[b.TURTLES], lists["kids"])
        self.assertIn(self.rows[b.MTV_CLASSIC], lists["music"])
        self.assertNotIn(self.rows[b.REWIND], lists["music"])

    def test_reviewed_streams_cannot_swap_channels_or_add_headers(self):
        for key in (b.DAZN, b.BEIN, b.ROBOT_WARS, b.REWIND, b.TURTLES):
            row = self.rows[key]
            channel, feed = key.split("@")
            if key in (b.DAZN, b.ROBOT_WARS, b.TURTLES):
                channel = feed = None
            stream = dict(channel=channel, feed=feed, title=row["name"], url=row["url"], labels=[])
            with self.subTest(station=key), patch.object(b, "hls") as probe:
                b.check(row, [stream])
                probe.assert_called_once_with(row["url"], key)
                probe.reset_mock()
                wrong = dict(title="Other") if channel is None else dict(channel="Other")
                for change in (wrong, dict(feed="Other"), dict(labels=["Geo-blocked"]),
                               dict(referrer="https://example.org"), dict(user_agent="custom")):
                    with self.assertRaises(ValueError):
                        b.check(row, [dict(stream, **change)])
                other = "https://example.org/alternate.m3u8"
                with self.assertRaises(ValueError):
                    b.check(dict(row, url=other), [dict(stream, url=other)])
                probe.assert_not_called()

    def test_mtv_requires_canadian_programmes_and_playback(self):
        slot = dict(start="2026-12-28T17:00:00Z", stop="2026-12-28T18:00:00Z", title="90s Hits",
                    episode=dict(name="Episode 4", description="Artist A / Artist B"))
        data = dict(_id="654100b4bdf3cf0008aa49c7", name="MTV Classic", timelines=[slot])
        with patch.object(b, "fetch", return_value=json.dumps(data)) as get:
            shows = b.extra_listings(b.MTV_CLASSIC, self.now)
            self.assertIn(data["_id"], get.call_args.args[0])
            self.assertEqual([(s.title, s.subtitle) for s in shows], [("90s Hits", "Artist A / Artist B")])
        latam = "66a11a21a79dea0008aa90ca"
        with patch.object(b, "fetch", return_value=json.dumps(dict(data, _id=latam))):
            self.assertEqual(b.extra_listings(b.MTV_CLASSIC, self.now), [])
        other = f"https://ipv4.pluto.tv/api/tn/video/playout/v2/stitch/hls/channel/{latam}/master.m3u8"
        with patch.object(b, "redirect_target", return_value=other), self.assertRaises(ValueError):
            b.hls(self.rows[b.MTV_CLASSIC]["url"], b.MTV_CLASSIC)

    def test_bein_preserves_match_details_and_checks_the_english_channel(self):
        slot = dict(channelId=b.BEIN_CHANNEL_ID, channel={"name": "beIN SPORTS XTRA"},
                    title="Cup final", description="Home v Away",
                    startDate="2026-12-28T09:00:00-08:00", endDate="2026-12-28T11:00:00-08:00")
        with patch.object(b, "fetch", return_value=json.dumps({"rows": [slot]})) as get:
            shows = b.extra_listings(b.BEIN, self.now)
            self.assertIn(b.BEIN_CHANNEL_ID, get.call_args.args[0].full_url)
            self.assertEqual(b.stamp(shows[0].start), "20261228170000 +0000")
            self.assertEqual((shows[0].title, shows[0].subtitle), ("Cup final", "Home v Away"))
        for change in (dict(channelId="other"), dict(channel={"name":"beIN Sports XTRA en Español"}),
                       dict(endDate=slot["startDate"])):
            with patch.object(b, "fetch", return_value=json.dumps({"rows": [dict(slot, **change)]})):
                self.assertEqual(b.extra_listings(b.BEIN, self.now), [])

    def test_robot_wars_fills_only_uncovered_times_and_survives_provider_outages(self):
        def guide(number, slots):
            channel = b.ROBOT_GUIDES[number][1]
            xml = f'<tv><channel id="{channel}"><display-name>Robot Wars by Mech+</display-name></channel>'
            for start, end, title in slots:
                xml += (f'<programme channel="{channel}" start="20261228{start}0000 +0000" '
                        f'stop="20261228{end}0000 +0000"><title>{title}</title></programme>')
            return gzip.compress((xml + "</tv>").encode())
        plex = guide(0, [(18, 19, "Grand Final"), (19, 20, "House Robots")])
        samsung = guide(1, [(17, 18, "Robot Wars"), (18, 20, "Robot Wars")])
        for inputs, expected in (
            ([plex, samsung], ["Robot Wars", "Grand Final", "House Robots"]),
            ([OSError(), samsung], ["Robot Wars", "Robot Wars"]),
            ([plex, b"bad"], ["Grand Final", "House Robots"]),
            ([samsung, plex], []),
        ):
            with patch.object(b, "fetch", side_effect=inputs):
                self.assertEqual([s.title for s in b.extra_listings(b.ROBOT_WARS, self.now)], expected)

class MusicTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(Path("channels.json").read_text())
        self.music = [r for r in self.rows if r["group"] == "music"]

    def test_music_is_separate_and_uses_only_reviewed_feeds(self):
        lists = b.playlists(self.rows)
        self.assertEqual(lists.get("music", []), self.music)
        self.assertEqual([r for r in lists["index"] if b.group_label(r) == "Music"], self.music)
        for row in self.music:
            self.assertNotIn(row, lists.get("kids", []))
            self.assertNotIn(row, lists.get("bbc", []))
            if row["id"] in b.NZ_MUSIC:
                continue
            channel, feed = row["id"].split("@")
            stream = dict(channel=channel, feed=feed, url=row["url"], labels=[])
            with self.subTest(channel=channel), patch.object(b, "hls") as probe:
                b.check(row, [stream])
                probe.assert_called_once_with(row["url"], row["id"])
                probe.reset_mock()
                for change in (dict(labels=["Geo-blocked"]), dict(feed="other"), dict(referrer="custom")):
                    with self.assertRaises(ValueError):
                        b.check(row, [dict(stream, **change)])
                other = "https://example.org/playlist.m3u8"
                with self.assertRaises(ValueError):
                    b.check(dict(row, url=other), [dict(stream, url=other)])
                with self.assertRaises(ValueError):
                    b.check(dict(row, group="kids"), [stream])
                probe.assert_not_called()

    def test_new_zealand_pins_must_match_the_public_channel_redirect(self):
        for row in self.music:
            if row["id"] not in b.NZ_MUSIC:
                continue
            with self.subTest(key=row["id"]), patch.object(b, "hls") as probe:
                with patch.object(b, "redirect_target", return_value=row["url"]):
                    b.check(row, [])
                    probe.assert_called_once_with(row["url"], row["id"])
                    probe.reset_mock()
                    for change in (dict(group="kids"), dict(name="Other"), dict(url=row["url"]+"?token=fake")):
                        with self.assertRaises(ValueError):
                            b.check(dict(row, **change), [])
                with patch.object(b, "redirect_target", return_value="https://example.org/other.m3u8"):
                    with self.assertRaises(ValueError):
                        b.check(row, [])
                probe.assert_not_called()

    def test_nz_guide_matches_both_sky_numbers_and_names_in_one_download(self):
        now = b.dt.datetime(2026,12,28,6,30,tzinfo=b.dt.UTC)
        xml = """<tv>
          <channel id="sky.25"><display-name>Juice TV</display-name><display-name>25</display-name></channel>
          <channel id="sky.26"><display-name>J2</display-name></channel>
          <programme channel="sky.26" start="20261228190000 +1300" stop="20261229000000 +1300">
            <title>The Night Shift</title></programme>
          <programme channel="sky.25" start="20261228060000 +0000" stop="20261228070000 +0000">
            <title>Mood = Rockin'</title></programme></tv>"""
        with patch.object(b, "fetch", return_value=gzip.compress(xml.encode())) as get:
            schedules = b.nz_listings(b.NZ_MUSIC, now)
            get.assert_called_once()
            self.assertEqual(schedules["J2.nz@Mood"][0].title, "The Night Shift")
            self.assertEqual(schedules["JuiceTV.nz@Mood"][0].title, "Mood = Rockin'")
            self.assertEqual(b.stamp(schedules["J2.nz@Mood"][0].start), "20261228060000 +0000")
        with patch.object(b, "fetch", return_value=gzip.compress(xml.replace("J2", "Other").encode())):
            self.assertEqual(set(b.nz_listings(b.NZ_MUSIC, now)), {"JuiceTV.nz@Mood"})
        with patch.object(b, "fetch", side_effect=OSError):
            self.assertEqual(b.nz_listings(b.NZ_MUSIC, now), {})

    def test_music_playlists_and_icons_survive_a_guide_outage(self):
        if not self.music:
            self.skipTest("No music channels configured")
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            b.render(folder, self.music, {})
            b.validate(folder, self.music)
            music = (folder/"music.m3u").read_text()
            self.assertEqual(music, (folder/"index.m3u").read_text())
            self.assertEqual(music.splitlines()[0], b.guide_header())
            self.assertEqual(music.count('group-title="Music"'), len(self.music))
            self.assertIn('href="music.m3u"', (folder/"index.html").read_text())
            self.assertNotIn('href="kids.m3u"', (folder/"index.html").read_text())
            self.assertFalse(b.ET.parse(folder/"guide.xml").findall("programme"))

    def test_rakuten_matches_station_and_uses_local_offsets(self):
        now = b.dt.datetime(2026,12,28,5,tzinfo=b.dt.UTC)
        items = [
            dict(title="Rock Party", starts_at="2026-12-28T05:00:01+01:00", ends_at="2026-12-28T07:00:00+01:00"),
            dict(title="Faves", starts_at="2026-12-28T07:00:01+01:00", ends_at="2026-12-28T09:00:00+01:00"),
        ]
        data = dict(id="that-s-70s", numerical_id=5245, live_programs=items)
        station = "Now70s.uk@SD"
        with patch.object(b, "fetch", return_value=json.dumps({"data": data})) as get:
            shows = b.music_listings(station, now)
            self.assertIn("/live_channels/that-s-70s?", get.call_args.args[0])
            self.assertEqual([p.title for p in shows], ["Rock Party", "Faves"])
            self.assertEqual(b.stamp(shows[0].start), "20261228040001 +0000")
            self.assertEqual(shows[0].stop, shows[1].start)
            self.assertEqual(b.music_listings("NOWRock.uk@SD", now), [])
            self.assertEqual(b.music_listings(station, now + b.dt.timedelta(days=1)), [])
        for change in (dict(numerical_id=5281), dict(id="that-s-rock"), dict(live_programs=items * 2)):
            with patch.object(b, "fetch", return_value=json.dumps({"data": dict(data, **change)})):
                self.assertEqual(b.music_listings(station, now), [])
        with patch.object(b, "fetch", side_effect=OSError):
            self.assertEqual(b.music_listings(station, now), [])
