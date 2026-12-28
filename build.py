"""Python 3.11+, no third party packages. Publish only after every check passes."""
import concurrent.futures as futures
import datetime as dt
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import tempfile
import urllib.parse
import urllib.request as http
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Toronto")
VANCOUVER = ZoneInfo("America/Vancouver")
SAV = "Savoirmedia.ca@CFTUDT"
KN = "KnowledgeNetwork.ca@SD"
KN_URL = "https://d1wal6k3d7ssin.cloudfront.net/out/v1/ea91db0906c847a4931b46a9ec36e77b/index.m3u8"
CBC = "CBCTelevision.ca@CBUTDT"
CBC_PAGE = "https://gem.cbc.ca/channel/cbc-tv-british-columbia"
CBC_URL = "https://cbcrclinear-tor2.akamaized.net/hls/live/20000041/CBCRCLINEAR_TOR_PTV/master_3000.m3u8"
CBC_OLD_URL = "https://cbcrclinear-tor.akamaized.net/hls/live/2042768/CBCRCLINEAR_TOR_14/master5.m3u8"
BC_STREAMS = {KN: KN_URL, CBC: CBC_URL}
CBC_KIDS = "CBCKids.ca@SD"
LEGO = "LegoChannel.us@SD"
PBS_KIDS = "PBSKidsPacific.us@SD"
NICKTOONS = "NickToons90s.au@AU"
# Catalogue metadata only. AVPlayer plays the public URL with its own headers.
NICKTOONS_AGENT = ("otg/1.5.1 (AppleTv Apple TV 4; tvOS16.0; appletv.client) "
                   "libcurl/7.58.0 OpenSSL/1.0.2o zlib/1.2.11 clib/1.8.56")
NINETIES_KIDS = "90sKids.us@SD"
TURTLES = "TotallyTurtles.us@UK"
DAZN = "DAZNTV.ca@Pluto"
REWIND = "80sRewind.us@SD"
MTV_CLASSIC = "MTVClassic.us@CA"
BEIN = "beINSPORTSXTRA.us@SD"
ROBOT_WARS = "RobotWarsbyMechPlus.uk@Samsung"

class PlutoChannel(NamedTuple):
    name: str
    group: str
    channel_id: str

PLUTO_FEEDS = {
    NINETIES_KIDS: PlutoChannel("90's Kids", "kids", "6452c814939a590008567a3b"),
    TURTLES: PlutoChannel("Totally Turtles", "kids", "656ef4af4261ca00083c8f37"),
    DAZN: PlutoChannel("DAZN TV", "general", "647f07e74cfc2c0008a2e557"),
    REWIND: PlutoChannel("80s Rewind", "general", "5ca525b650be2571e3943c63"),
    MTV_CLASSIC: PlutoChannel("MTV Classic", "music", "654100b4bdf3cf0008aa49c7"),
}
GENERAL_STREAMS = {
    BEIN: "https://bein-xtra-bein.amagi.tv/playlist.m3u8",
    ROBOT_WARS: "https://mechtvltd-mechplus-1-gb.samsung.wurl.tv/playlist.m3u8",
}
# For these pinned URLs iptv-org currently leaves both channel and feed blank.
UNASSIGNED_TITLES = {
    CBC_KIDS: "CBC Kids Channel",
    TURTLES: PLUTO_FEEDS[TURTLES].name,
    DAZN: PLUTO_FEEDS[DAZN].name,
    ROBOT_WARS: "Robot Wars by Mech+",
}
KIDS_STREAMS = {
    CBC_KIDS: "https://amagi-streams.akamaized.net/hls/live/2120483/cbckids/master.m3u8",
    LEGO: "https://dh18i7whff86v.cloudfront.net/index.m3u8",
    PBS_KIDS: "https://livestream.pbskids.org/out/v1/11f2e6b73eaa4887b3746cb863960e79/pst.m3u8",
    NICKTOONS: "https://i.mjh.nz/.r/10-nicktoons-90s.m3u8",
}

class NZChannel(NamedTuple):
    name: str
    source: str
    url: str
    guide_id: str

NZ_MUSIC = {
    "J2.nz@Mood": NZChannel("J2", "https://i.mjh.nz/.r/mood-1289.m3u8",
                            "https://gizmo2.cloudserver.nz/hls/J2.m3u8", "sky.26"),
    "JuiceTV.nz@Mood": NZChannel("Juice TV", "https://i.mjh.nz/.r/mood-1290.m3u8",
                                 "https://gizmo2.cloudserver.nz/hls/Juice.m3u8", "sky.25"),
}

class MusicFeed(NamedTuple):
    url: str
    slug: str
    channel_id: int

# The catalogues retain the NOW IDs, including the old 90s address for Rock.
RAKUTEN_FEEDS = {
    "Now70s.uk@SD": MusicFeed("https://lightning-now70s-rakuten.amagi.tv/playlist.m3u8", "that-s-70s", 5245),
    "Now80s.uk@SD": MusicFeed("https://lightning-now80s-rakuten.amagi.tv/playlist.m3u8", "that-s-80s", 5281),
    "Now90s00s.uk@Poland": MusicFeed(
        "https://amg01076-amg01076c19-rakuten-gb-8653.playouts.now.amagi.tv/"
        "playlist/amg01076-lightning-now90s00s-rakutengb/playlist.m3u8", "that-s-90s00s", 6988),
    "NOWRock.uk@SD": MusicFeed("https://lightning-now90s-rakuten.amagi.tv/playlist.m3u8", "that-s-rock", 5282),
}
GROUPS = ("bbc", "kids", "bc", "together", "family", "music", "general")
LOGO_HOSTS = {"raw.githubusercontent.com", "upload.wikimedia.org", "images.gem.cbc.ca",
              "10.com.au", "images.pluto.tv", "gizmeon-vod.lg.mncdn.com",
              "tvpnlogopus.samsungcloud.tv", "tvpnlogopeu.samsungcloud.tv", "sdo.gsfc.nasa.gov"}
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def fetch(url, cap=500000, preview=False):
    with http.build_opener(NoRedirect).open(url, timeout=35) as res:
        data = res.read(cap if preview else cap+1)
        require(0 < len(data) <= cap, "unexpected size")
        return data

def check_blocklist(rows, entries):
    require(isinstance(entries, list) and entries and all(
        isinstance(entry, dict) and isinstance(entry.get("channel"), str)
        and entry["channel"] and entry.get("reason") for entry in entries),
        "Missing or malformed iptv-org blocklist")
    blocked = {entry["channel"].casefold(): entry["reason"] for entry in entries}
    for row in rows:
        channel = row["id"].split("@", 1)[0]
        reason = blocked.get(channel.casefold())
        if reason=="dmca" and row.get("evidence","").startswith("https://"):
            print(f"{channel} has a removal notice. Only the reviewed provider source can match.")
            continue
        require(not reason, f"{channel} is on the iptv-org blocklist ({reason})")

BBC_PINS = {r["id"]:r for r in json.loads(Path(__file__).with_name("regional.json").read_text())
            if r["region"] in ("uk","us")}
LONDON = ZoneInfo("Europe/London")
BBC_SERVICES = {
    "CBeebies.uk@SD": "cbeebies",
    "CBBC.uk@SD": "cbbc",
    "BBCOne.uk@London": "bbc_one_london",
    "BBCTwo.uk@HD": "bbc_two_england",
    "BBCThree.uk@SD": "bbc_three",
    "BBCFour.uk@UK": "bbc_four",
}
BBC_EARTH = "BBCEarth.uk@US"
ROKU_EARTH = "41a03e0853d45c06bdfdedc5d26b78d8"
ROKU_GUIDE = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/Roku/all.xml.gz"
SAMSUNG_GUIDE = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/SamsungTVPlus/us.xml.gz"
SYDNEY_GUIDE = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/au/Sydney/epg.xml.gz"
SKY_NZ_GUIDE = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/SkyGo/epg.xml.gz"
BEIN_CHANNEL_ID = "1ACADCF1-DFAC-480B-872C-53D51FE1B45D"
ROBOT_GUIDES = (
    ("https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/Plex/gb.xml.gz",
     "64305451fc3be5947773c339-6470477fe536e0faaf10be9d"),
    ("https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master/SamsungTVPlus/gb.xml.gz",
     "GBBD500005ZG"),
)
KCTS_KIDS = "cd649b6f-1df9-4498-8023-07eb2362e9a2"
SEATTLE = ZoneInfo("America/Los_Angeles")

def group_label(row):
    if row["group"] in ("kids", "music", "general"):
        return row["group"].capitalize()
    if row["group"] == "bbc":
        label = BBC_PINS[row["id"]]["group"]
        return "Discovery" if label == "Nature" else label
    return "General" if row["id"] == CBC else "Discovery"

def check_bbc(row, catalogue):
    # These are URLs for the viewer's player. A remote runner cannot establish local availability.
    key, url = row["id"], row["url"]
    pin=BBC_PINS.get(key)
    require(pin and pin["evidence"]==row["evidence"] and pin["name"]==row["name"]
            and url.startswith("https://"+pin["host"]+"/")
            and re.fullmatch(r"https://[a-z0-9.-]+/[a-zA-Z0-9_./:=-]+\.m3u8",url)
            and ".." not in url and hashlib.sha256(url.encode()).hexdigest()==pin["pin"],
            "Unexpected BBC source: "+key)
    channel,feed=key.split("@")
    require(any(s.get("channel")==channel and s.get("feed")==feed and s.get("url")==url
                and s.get("labels")==["Geo-blocked"] and not s.get("referrer")
                and not s.get("user_agent") for s in catalogue),
            "BBC catalogue changed: "+key)

def check(row, catalogue):
    url, key = row["url"], row["id"]
    require(row["group"] in GROUPS and row.get("evidence","").startswith("https://")
            and re.fullmatch(r'[\w.@-]+',key) and row["name"].isprintable()
            and '"' not in row["name"], key)
    if row["group"]=="bbc":
        return check_bbc(row,catalogue)
    require(re.fullmatch(r'https://[a-z0-9.-]+/[a-zA-Z0-9_./-]+', url) and ".." not in url, key)
    if key in NZ_MUSIC:
        station = NZ_MUSIC[key]
        require(row["group"] == "music" and row["name"] == station.name and url == station.url
                and row["evidence"] == "https://www.juicetv.live/how-to-watch"
                and redirect_target(station.source) == url, "Unexpected New Zealand feed: " + key)
        return hls(url, key)
    if row["group"] == "family":
        require(re.fullmatch(r'https://sdo\.gsfc\.nasa\.gov/assets/img/latest/mpeg/latest_1024_(HMII|0171)\.mp4',url),key)
        require(fetch(url,64,True)[4:8] == b"ftyp",key)
    else:
        if key in BC_STREAMS:
            require(row["group"]=="bc" and url==BC_STREAMS[key],key)
        elif key in PLUTO_FEEDS:
            station = PLUTO_FEEDS[key]
            require(row["group"] == station.group and row["name"] == station.name
                    and url == f"https://jmp2.uk/plu-{station.channel_id}.m3u8", key)
        elif key in GENERAL_STREAMS:
            require(row["group"] == "general" and url == GENERAL_STREAMS[key], key)
        elif key in KIDS_STREAMS:
            require(row["group"] == "kids" and url == KIDS_STREAMS[key], key)
        elif key in RAKUTEN_FEEDS:
            source = RAKUTEN_FEEDS[key]
            require(row["group"] == "music" and url == source.url
                    and row["evidence"] == f"https://www.rakuten.tv/uk/live_channels/{source.slug}", key)
        else:
            require(row["group"]=="together" and key==SAV and url.startswith("https://hls.savoir.media/"),key)
        catalogue_urls = {url}
        if key == CBC:
            require(row["evidence"] == CBC_PAGE, key)
            # The catalogue still identifies CBUT with its retired address. Never play that URL.
            catalogue_urls.add(CBC_OLD_URL)
        regional = key in BC_STREAMS or key in (CBC_KIDS, NICKTOONS)
        approved_labels = ["Geo-blocked"] if regional else []
        channel, feed = key.split("@")
        def matches_station(s):
            if key in UNASSIGNED_TITLES and s["channel"] is None and s["feed"] is None:
                return s.get("title") == UNASSIGNED_TITLES[key]
            return s["channel"] == channel and s["feed"] == feed
        require(any(matches_station(s)
                    and s["url"] in catalogue_urls and s.get("labels") == approved_labels
                    and not s.get("referrer")
                    and (not s.get("user_agent") or (key == NICKTOONS and s["user_agent"] == NICKTOONS_AGENT))
                    for s in catalogue), "Pinned stream changed or flagged: "+key)
        try:
            hls(url, key)
        except http.HTTPError as exc:
            if not regional or exc.code not in (403,451):
                raise
            print(f"{key} requires a regional playback check. Retaining the approved link.")

def redirect_target(url):
    try:
        fetch(url)
    except http.HTTPError as exc:
        if exc.code not in (301, 302, 307, 308):
            raise
        return exc.headers.get("Location", "")
    raise ValueError("Expected a channel redirect")

def hls(url,key):
    if key == NICKTOONS or key in PLUTO_FEEDS:
        # The player receives a session URL. Never log it or put it in the public M3U.
        target = urllib.parse.urlsplit(redirect_target(url))
        if key == NICKTOONS:
            approved = target.netloc == "dai.google.com" and re.fullmatch(
                r"/linear/hls/pb/event/WZDgqUlxRRyUAa96o_L1Sg/stream/[\w:-]+/master\.m3u8", target.path)
        else:
            channel_id = PLUTO_FEEDS[key].channel_id
            approved = (target.netloc == "ipv4.pluto.tv" and
                        target.path == f"/api/tn/video/playout/v2/stitch/hls/channel/{channel_id}/master.m3u8")
        require(target.scheme == "https" and approved, "Unexpected playback destination: " + key)
        return
    manifest = fetch(url).decode("utf-8-sig")
    require(manifest.startswith("#EXTM3U") and "#EXT-X-KEY" not in manifest
            and "#EXT-X-ENDLIST" not in manifest and "#EXT-X-SESSION-KEY" not in manifest
            and ("#EXTINF:" in manifest or "#EXT-X-STREAM-INF:" in manifest)
            and any(s and not s.startswith("#") for s in manifest.splitlines()),key)

def knowledge(day, page):
    # Read only start times and show names from the public full-day schedule.
    chunks = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)',page)
    payload = "".join(json.loads(item) for item in chunks)
    require('"schedule":' in payload, "Missing BC schedule")
    entries = json.JSONDecoder().raw_decode(payload.split('"schedule":',1)[1])[0]
    result = []
    for item in entries:
        if item["type"]!="schedule" or item["channel"]!="prime":
            continue
        local = dt.datetime.fromisoformat(item["date"])
        title = item["title"].strip()
        require(local.tzinfo and local.date()==day and title, "Invalid BC schedule")
        utc = local.astimezone(dt.timezone.utc)
        require(not result or result[-1][0]<utc, "Non-sequential BC times")
        result.append((utc,title))
    require(5<=len(result)<=240, "Incomplete BC schedule")
    return result

def listings(day, page):
    header = re.search(r"<h4>\S+ (\d+) (\S+)</h4>",page)
    require(header and int(header[1]) == day.day and header[2] == MONTHS[day.month-1], "schedule date mismatch")
    chunks = page.split('class="heure">')[1:]
    require(12 <= len(chunks) <= 240, "schedule incomplete")
    slots = []
    for chunk in chunks:
        time = dt.time.fromisoformat(chunk.split("<",1)[0])
        title = re.search(r"<h5>(.*?)</h5>",chunk,re.S)
        require(title, "missing listing")
        title = html.unescape(re.sub("<[^>]+>", "", title[1])).strip()
        start = dt.datetime.combine(day,time,ZONE).astimezone(dt.timezone.utc)
        require(title and (not slots or slots[-1][0] < start), "invalid schedule")
        slots.append((start,title))
    return slots

class Programme(NamedTuple):
    start: dt.datetime
    stop: dt.datetime
    title: str
    subtitle: str = ""
    episode: str = ""

def from_starts(slots):
    return [Programme(start,stop,title) for (start,title),(stop,_) in zip(slots,slots[1:])]

def cbc_day(day):
    page = fetch(f"{CBC_PAGE}?date={day}", 1500000).decode()
    script = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page, re.S)
    require(script, "Missing CBC schedule")
    data = json.loads(script[1])["props"]["pageProps"]["data"]
    schedule = data["schedule"]
    require(data["liveId"] == 22 and data["channelName"] == "CBC British Columbia"
            and schedule["date"] == day.isoformat() and schedule["feedType"] == "LiveLinear",
            f"Wrong CBC Vancouver schedule for {day}")
    shows = []
    for item in schedule["items"]:
        start = dt.datetime.fromisoformat(item["airDateBegin"])
        stop = dt.datetime.fromisoformat(item["airDateEnd"])
        title = item["showTitle"].strip()
        subtitle = (item.get("episodeTitle") or "").strip()
        require(start.tzinfo and stop.tzinfo and start < stop and title
                and (not shows or shows[-1].start < start), "Invalid CBC broadcast")
        shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title,
                               subtitle if subtitle.casefold() != title.casefold() else ""))
    require(2 <= len(shows) <= 240 and shows[0].start.astimezone(VANCOUVER).date() == day,
            f"Incomplete CBC Vancouver schedule for {day}")
    return shows

def broadcast_days(now, zone, load_day):
    day = now.astimezone(zone).date()
    shows = load_day(day)
    # An early refresh can fall before the start of the local broadcast day.
    if shows[0].start > now:
        shows.extend(p for p in load_day(day - dt.timedelta(days=1)) if p.stop > now)
    for offset in (1, 2):
        shows.extend(load_day(day + dt.timedelta(days=offset)))
    return sorted(set(shows))

def cbc_listings(now):
    shows = broadcast_days(now, VANCOUVER, cbc_day)
    # Gem sometimes reports a duration that runs into the next scheduled programme.
    for i, following in enumerate(shows[1:]):
        if shows[i].stop > following.start:
            shows[i] = shows[i]._replace(stop=following.start)
    require(any(p.start <= now < p.stop for p in shows) and shows[-1].stop >= now + dt.timedelta(days=1),
            "Missing or stale CBC Vancouver listings")
    return shows

def bbc_day(service, day):
    url = f"https://ibl.api.bbci.co.uk/ibl/v1/channels/{service}/schedule/{day}"
    schedule = json.loads(fetch(url, 1500000))["schedule"]
    require(schedule["channel"]["id"] == service, f"Wrong BBC schedule for {service}")
    shows = []
    for item in schedule["elements"]:
        start = dt.datetime.fromisoformat(item["scheduled_start"])
        stop = dt.datetime.fromisoformat(item["scheduled_end"])
        episode = item["episode"]
        title = episode["title"].strip()
        subtitle = (episode.get("subtitle") or "").strip()
        require(item["service_id"] == service and start.tzinfo and stop.tzinfo and title and start < stop,
                f"Invalid broadcast on {service}")
        shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title,
                               subtitle if subtitle != title else ""))
    require(2 <= len(shows) <= 240 and shows[0].start.astimezone(LONDON).date() == day,
            f"Missing or stale BBC schedule for {service} on {day}")
    return shows

def pbs_day(day):
    body = json.dumps({"date": day.isoformat(), "timezone": SEATTLE.key, "id": KCTS_KIDS})
    request = http.Request("https://pbsapi.outpost.pub/station/schedule", data=body.encode(),
                           headers={"Content-Type": "application/json"})
    schedule = json.loads(fetch(request, 1500000))["schedule"]
    require(schedule["id"] == KCTS_KIDS and schedule["shortName"] == "KCTSDT2"
            and schedule["date"] == day.isoformat(), f"Wrong PBS Kids Pacific schedule for {day}")
    shows = []
    for item in schedule["items"]:
        start = dt.datetime.fromisoformat(item["startAt"])
        stop = dt.datetime.fromisoformat(item["endAt"])
        title = item["showTitle"].strip()
        subtitle = (item.get("title") or "").strip()
        require(title and start.tzinfo and stop.tzinfo and start < stop
                and (not shows or shows[-1].stop == start), "Invalid PBS Kids broadcast")
        shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title,
                               subtitle if subtitle != title else ""))
    require(shows and shows[0].start == dt.datetime.combine(day, dt.time(), SEATTLE)
            and shows[-1].stop == dt.datetime.combine(day + dt.timedelta(days=1), dt.time(), SEATTLE),
            f"Incomplete PBS Kids Pacific schedule for {day}")
    return shows

def platform_schedules(data, channels, limit=64000000):
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as archive:
        xml = archive.read(limit + 1)
    require(len(xml) <= limit and b"<!ENTITY" not in xml, "Invalid XMLTV source")
    names = {key: [] for key in channels}
    shows = {key: [] for key in channels}
    for _, item in ET.iterparse(io.BytesIO(xml)):
        if item.tag == "channel" and item.get("id") in channels:
            names[item.get("id")].append(item.findtext("display-name"))
        if item.tag == "programme" and item.get("channel") in channels:
            key = item.get("channel")
            start = dt.datetime.strptime(item.get("start"), "%Y%m%d%H%M%S %z")
            stop = dt.datetime.strptime(item.get("stop"), "%Y%m%d%H%M%S %z")
            title = item.findtext("title", "").strip()
            number = item.findtext("episode-num[@system='onscreen']", "").strip()
            require(title and start < stop, f"Invalid {channels[key]} programme")
            shows[key].append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title, episode=number))
        if item.tag in ("channel", "programme"):
            item.clear()
    return {key: sorted(set(shows[key])) for key, name in channels.items() if names[key] == [name]}

def platform_listings(data, channel, name):
    schedules = platform_schedules(data, {channel: name})
    require(channel in schedules, f"Missing or unexpected {name} feed")
    return schedules[channel]

def upcoming(shows, now, station):
    end = now + dt.timedelta(days=3)
    result = []
    for show in shows:
        if show.stop <= now or show.start >= end:
            continue
        if result and result[-1].stop > show.start:
            # 10 sometimes rounds the next start down to the minute.
            overlap = result[-1].stop - show.start
            require(station == NICKTOONS and overlap < dt.timedelta(minutes=1)
                    and show.start.second == 0 and result[-1].start < show.start,
                    "Overlapping schedule for " + station)
            if show.start <= now:
                result.pop()
            else:
                result[-1] = result[-1]._replace(stop=show.start)
        result.append(show)
    return result

def pluto_listings(station, now):
    feed = PLUTO_FEEDS[station]
    start = now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)
    stop = start + dt.timedelta(days=2)
    url = (f"https://api.pluto.tv/v2/channels/{feed.channel_id}"
           f"?start={start:%Y-%m-%dT%H:00:00.000Z}&stop={stop:%Y-%m-%dT%H:00:00.000Z}")
    data = json.loads(fetch(url, 1500000))
    require(data["_id"] == feed.channel_id and data["name"] == feed.name, "Wrong Pluto channel")
    shows = []
    for item in data["timelines"]:
        title = item["title"].strip()
        if title in (data["name"], "TBA", "To Be Announced"):
            continue
        start = dt.datetime.fromisoformat(item["start"])
        stop = dt.datetime.fromisoformat(item["stop"])
        require(title and start.tzinfo and stop.tzinfo and start < stop, "Invalid Pluto programme")
        episode = item.get("episode") or {}
        subtitle = (episode.get("name") or "").strip()
        if station == MTV_CLASSIC:
            subtitle = (episode.get("description") or "").strip() or subtitle
        shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title,
                               subtitle if subtitle not in title else ""))
    return shows

def bein_listings(now):
    hour = now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)
    query = urllib.parse.urlencode({
        "channelIds": BEIN_CHANNEL_ID,
        "endAfter": hour.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "startBefore": (hour + dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
    })
    request = http.Request("https://www.beinsports.com/api/opta/tv-event?" + query,
                           headers={"User-Agent": "SmallScreenTV/1.0 (guide lookup)"})
    shows = []
    for item in json.loads(fetch(request, 1500000))["rows"]:
        require(item["channelId"] == BEIN_CHANNEL_ID and item["channel"]["name"] == "beIN SPORTS XTRA",
                "Wrong beIN channel")
        start = dt.datetime.fromisoformat(item["startDate"])
        stop = dt.datetime.fromisoformat(item["endDate"])
        title = item["title"].strip()
        subtitle = (item.get("description") or "").strip()
        require(start.tzinfo and stop.tzinfo and start < stop and title, "Invalid beIN programme")
        shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title,
                               subtitle if subtitle != title else ""))
    return sorted(shows)

GUIDE_ERRORS = (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError)

def robot_wars_listings(now):
    shows = []
    for url, channel in ROBOT_GUIDES:
        try:
            schedule = platform_listings(fetch(url, 4000000), channel, "Robot Wars by Mech+")
            slots = upcoming(schedule, now, ROBOT_WARS)
        except GUIDE_ERRORS as exc:
            print(f"Robot Wars listings unavailable for {channel} ({type(exc).__name__}).")
            continue
        # Plex names the episodes. Samsung covers gaps in the same UK broadcast.
        for slot in slots:
            if not any(p.start < slot.stop and slot.start < p.stop for p in shows):
                shows.append(slot)
    return sorted(shows)

EXTRA_GUIDES = (*PLUTO_FEEDS, NICKTOONS, BEIN, ROBOT_WARS)

def extra_listings(station, now):
    require(station in EXTRA_GUIDES, "Unknown station")
    try:
        if station == ROBOT_WARS:
            return robot_wars_listings(now)
        if station == BEIN:
            shows = bein_listings(now)
        elif station == NICKTOONS:
            shows = platform_listings(fetch(SYDNEY_GUIDE, 4000000), "mjh-10-nicktoons-90s", "NickToons 90s")
        else:
            shows = pluto_listings(station, now)
        return upcoming(shows, now, station)
    except GUIDE_ERRORS as exc:
        print(f"{station} listings unavailable ({type(exc).__name__}). Keeping the channel without listings.")
        return []

def nz_listings(stations, now):
    channels = {NZ_MUSIC[key].guide_id: NZ_MUSIC[key].name for key in stations}
    try:
        schedules = platform_schedules(fetch(SKY_NZ_GUIDE, 12000000), channels, limit=96000000)
    except (OSError, EOFError, ValueError, TypeError, ET.ParseError) as exc:
        print(f"Sky NZ listings unavailable ({type(exc).__name__}).")
        return {}
    results = {}
    for key in stations:
        try:
            results[key] = upcoming(schedules[NZ_MUSIC[key].guide_id], now, key)
        except (KeyError, ValueError):
            print(f"Missing or invalid {key} schedule. Keeping the channel without listings.")
    return results

def lego_listings(now):
    # Samsung provides only a short rolling window and sometimes fills it with station names.
    try:
        shows = platform_listings(fetch(SAMSUNG_GUIDE, 4000000), "USBA2300001S8", "The LEGO Channel")
        shows = [p for p in shows if p.stop > now and p.title not in
                 {"LEGO Channel", "The LEGO Channel", "To Be Announced", "TBA"}]
        require(all(a.stop <= b.start for a, b in zip(shows, shows[1:])), "Overlapping LEGO schedule")
        return shows
    except (OSError, EOFError, ValueError, ET.ParseError) as exc:
        print(f"LEGO listings unavailable ({type(exc).__name__}). Keeping the channel without listings.")
        return []

def music_listings(station, now):
    feed = RAKUTEN_FEEDS[station]
    hour = now.astimezone(dt.UTC).replace(minute=0, second=0, microsecond=0)
    query = urllib.parse.urlencode({
        "market_code": "uk", "locale": "en", "device_identifier": "web", "classification_id": 18,
        "epg_starts_at": (hour - dt.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "epg_ends_at": (hour + dt.timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
    })
    try:
        data = json.loads(fetch(f"https://gizmo.rakuten.tv/v3/live_channels/{feed.slug}?{query}"))["data"]
        require(data["id"] == feed.slug and data["numerical_id"] == feed.channel_id, "Wrong music station")
        shows = []
        for item in data["live_programs"]:
            start = dt.datetime.fromisoformat(item["starts_at"])
            stop = dt.datetime.fromisoformat(item["ends_at"])
            title = item["title"].strip()
            require(start.tzinfo and stop.tzinfo and start < stop and title
                    and (not shows or shows[-1].stop <= start), "Invalid music broadcast")
            # Rakuten ends each slot one second before the next. XMLTV uses exclusive stops.
            if shows and start - shows[-1].stop == dt.timedelta(seconds=1):
                shows[-1] = shows[-1]._replace(stop=start.astimezone(dt.UTC))
            shows.append(Programme(start.astimezone(dt.UTC), stop.astimezone(dt.UTC), title))
        require(any(p.start <= now < p.stop for p in shows), "Stale music schedule")
        return shows
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"{station} listings unavailable ({type(exc).__name__}). Keeping the channel without listings.")
        return []

def bbc_listings(station, now):
    if station == BBC_EARTH:
        shows = platform_listings(fetch(ROKU_GUIDE, 8000000), ROKU_EARTH, "BBC Earth")
        require(all(p.title != "BBC Earth" for p in shows), "Invalid BBC Earth programme")
    else:
        service = BBC_SERVICES[station]
        shows = broadcast_days(now, LONDON, lambda day: bbc_day(service, day))
    require(any(p.start <= now < p.stop for p in shows) and shows[-1].stop >= now + dt.timedelta(days=1),
            f"Missing or stale listings for {station}")
    return shows

def stamp(t):
    return t.astimezone(dt.UTC).strftime("%Y%m%d%H%M%S +0000")

def guide_header():
    base = os.getenv("PUBLIC_BASE_URL","https://markedmondson.github.io/small-screen-tv").rstrip("/")
    require(re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9_-]+)*",base), "Invalid Pages URL")
    return f'#EXTM3U x-tvg-url="{base}/guide.xml"'

def playlists(rows):
    combined = [r for group in GROUPS for r in rows if r["group"] == group]
    outputs = {"index": combined}
    for group in GROUPS:
        if group in ("kids", "general"):
            members = [r for r in combined if group_label(r) == group.capitalize()]
        else:
            members = [r for r in combined if r["group"] == group]
        if members:
            outputs[group] = members
    return outputs

def playlist_text(name, rows):
    lines = [guide_header() if name in ("index", "bbc", "bc", "kids", "music", "general") else "#EXTM3U"]
    for row in rows:
        logo = row.get("logo")
        if logo:
            require(re.fullmatch(r"https://[a-z0-9.-]+/[a-zA-Z0-9_./%()-]+\.(?:png|jpg)", logo)
                    and logo.split("/")[2] in LOGO_HOSTS and ".." not in logo,
                    "Unexpected logo for " + row["id"])
        icon = f' tvg-logo="{logo}"' if logo else ""
        lines.extend([f'#EXTINF:-1 tvg-id="{row["id"]}"{icon} group-title="{group_label(row)}",{row["name"]}',
                      row["url"]])
    return "\n".join(lines) + "\n"

def render(folder, rows, schedules):
    root = ET.Element("tv")
    for row in rows:
        channel = ET.SubElement(root, "channel", id=row["id"])
        ET.SubElement(channel, "display-name").text = row["name"]
        if row.get("logo"):
            ET.SubElement(channel, "icon", src=row["logo"])
    for station, shows in schedules.items():
        lang = "fr" if station == SAV else "en"
        for show in shows:
            p = ET.SubElement(root, "programme", channel=station, start=stamp(show.start), stop=stamp(show.stop))
            ET.SubElement(p, "title", lang=lang).text = show.title
            if show.subtitle:
                ET.SubElement(p, "sub-title", lang=lang).text = show.subtitle
            if show.episode:
                ET.SubElement(p, "episode-num", system="onscreen").text = show.episode
    ET.indent(root)
    ET.ElementTree(root).write(folder/"guide.xml", encoding="utf-8",xml_declaration=True)
    for name, members in playlists(rows).items():
        (folder / (name + ".m3u")).write_text(playlist_text(name, members), encoding="utf-8")
    page = Path("index.html").read_text()
    for group in GROUPS:
        if not (folder/(group+".m3u")).exists():
            page = re.sub('<a href="'+group+r'\.m3u">[^<]+</a>',"",page)
    guide_note = "The solar replays have no scheduled airtimes."
    if any(schedules.values()):
        guide_note = "Use the same guide for all playlists. Listings vary by channel."
    page = page.replace("{{GUIDE}}", guide_note)
    (folder/"index.html").write_text(page)

def validate(folder,rows):
    ids = {r["id"] for r in rows}
    require(0 < len(ids) == len(rows) <= 50 and len(set(r["url"] for r in rows)) == len(rows),"duplicate or size")
    expected = playlists(rows)
    require(len(expected["index"]) == len(rows)
            and {p.stem for p in folder.glob("*.m3u")} == set(expected), "playlist set mismatch")
    for name, members in expected.items():
        path = folder / (name + ".m3u")
        require(path.stat().st_size < 32768 and path.read_text(encoding="utf-8") == playlist_text(name, members),
                f"Incorrect {name} playlist")
    xml = ET.parse(folder/"guide.xml").getroot()
    require(ids == {c.get("id") for c in xml.findall("channel")}
            and len(xml.findall("channel"))==len(ids) and xml.tag=="tv" and (folder/"guide.xml").stat().st_size<500000,"guide mismatch")
    for row in rows:
        icon = xml.find(f'channel[@id="{row["id"]}"]/icon')
        require((icon.get("src") if icon is not None else None) == row.get("logo"), "guide icon mismatch")
    programmes = xml.findall("programme")
    live = {r["id"] for r in rows if r["group"] != "family" and r["id"] != CBC_KIDS}
    for station in live:
        blocks = [p for p in programmes if p.get("channel")==station]
        minimum = 0 if station in RAKUTEN_FEEDS or station in NZ_MUSIC or station in EXTRA_GUIDES else {
            SAV: 23, KN: 14, LEGO: 0}.get(station, 2)
        require(len(blocks) >= minimum and all(a.get("stop")<=b.get("start") for a,b in zip(blocks,blocks[1:])),
                f"Missing or overlapping schedule for {station}")
    for p in programmes:
        require(p.get("channel") in live and p.findtext("title") and p.get("start")<p.get("stop"),"bad programme")
    print(len(ids),"entries,", len(programmes),"guide listings")

def main():
    rows = [r for r in json.loads(Path("channels.json").read_text()) if r.get("enabled",True)]
    now = dt.datetime.now(dt.UTC)
    day = now.astimezone(ZONE).date()
    with futures.ThreadPoolExecutor(6) as pool:
        pages = [pool.submit(fetch,"https://horaire.savoir.media/"+suffix,1500000)
                 for suffix in ("","1","2")] if any(r["id"]==SAV for r in rows) else []
        # Use the local date in BC. Parse the published UTC offsets for each slot.
        bcday = now.astimezone(VANCOUVER).date()
        dates = [bcday+dt.timedelta(days=n) for n in range(3)]
        local_pages = [(d,pool.submit(fetch,f"https://www.knowledge.ca/live?date={d}&full=1",2000000))
                       for d in dates] if any(r["id"]==KN for r in rows) else []
        catalogue = []
        if any(r["group"] != "family" for r in rows):
            blocked = pool.submit(fetch, "https://iptv-org.github.io/api/blocklist.json", 1500000)
            catalogue = json.loads(fetch("https://iptv-org.github.io/api/streams.json",12000000))
            check_blocklist(rows, json.loads(blocked.result()))
        list(pool.map(lambda r:check(r,catalogue), rows))
        guides = {r["id"]: pool.submit(bbc_listings, r["id"], now) for r in rows if r["group"] == "bbc"}
        enabled = {row["id"] for row in rows}
        nz = [station for station in NZ_MUSIC if station in enabled]
        nz_guide = pool.submit(nz_listings, nz, now) if nz else None
        for station in RAKUTEN_FEEDS:
            if station in enabled:
                guides[station] = pool.submit(music_listings, station, now)
        for station in EXTRA_GUIDES:
            if station in enabled:
                guides[station] = pool.submit(extra_listings, station, now)
        if CBC in enabled:
            guides[CBC] = pool.submit(cbc_listings, now)
        if PBS_KIDS in enabled:
            guides[PBS_KIDS] = pool.submit(broadcast_days, now, SEATTLE, pbs_day)
        if LEGO in enabled:
            guides[LEGO] = pool.submit(lego_listings, now)
        slots = [s for i,f in enumerate(pages) for s in listings(day+dt.timedelta(days=i),f.result().decode())]
        bc = [slot for d,f in local_pages for slot in knowledge(d,f.result().decode())]
        schedules = {SAV: from_starts(slots), KN: from_starts(bc)}
        schedules.update({station: task.result() for station, task in guides.items()})
        if nz_guide:
            schedules.update(nz_guide.result())
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        stage = Path(tmp)
        render(stage,rows,schedules)
        validate(stage,rows)
        if Path("site").exists():
            require(not Path("site").is_symlink() and all(p.is_file() and p.name in {"index.html","index.m3u","guide.xml",*(g+".m3u" for g in GROUPS)} for p in Path("site").iterdir()), "site contains other files")
            Path("site").rename(stage.parent/(".old-"+stage.name))
        stage.rename("site")
        old = stage.parent/(".old-"+stage.name)
        if old.exists():
            shutil.rmtree(old)

if __name__=="__main__":
    main()
