"""Python 3.11+, no third party packages. Publish only after every check passes."""
import concurrent.futures as futures
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import tempfile
import urllib.request as http
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Toronto")
SAV = "Savoirmedia.ca@CFTUDT"
KN = "KnowledgeNetwork.ca@SD"
KN_URL = "https://d1wal6k3d7ssin.cloudfront.net/out/v1/ea91db0906c847a4931b46a9ec36e77b/index.m3u8"
GROUPS = {"bbc":"BBC", "bc":"British Columbia • Watch together", "family":"Science • replay", "together":"Watch together"}
HOSTS = {"sdo.gsfc.nasa.gov", "hls.savoir.media", "d1wal6k3d7ssin.cloudfront.net"}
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

def group_label(row):
    if row["group"]!="bbc":
        return GROUPS[row["group"]]
    pin=BBC_PINS[row["id"]]
    return "BBC • "+pin["group"]+" • "+pin["region"].upper()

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
    require(re.fullmatch(r'https://[a-z0-9.-]+/[a-zA-Z0-9_./-]+', url)
            and url.split("/")[2] in HOSTS and ".." not in url, key)
    if row["group"] == "family":
        require(re.fullmatch(r'https://sdo\.gsfc\.nasa\.gov/assets/img/latest/mpeg/latest_1024_(HMII|0171)\.mp4',url),key)
        require(fetch(url,64,True)[4:8] == b"ftyp",key)
    else:
        if key == KN:
            require(row["group"]=="bc" and url==KN_URL,key)
        else:
            require(row["group"]=="together" and key==SAV and url.startswith("https://hls.savoir.media/"),key)
        approved_labels = ["Geo-blocked"] if key == KN else []
        require(any(s["channel"] == key.split("@")[0] and s["feed"] == key.split("@")[1]
                    and s["url"] == url and s.get("labels") == approved_labels
                    and not any(s.get(k) for k in ("referrer","user_agent"))
                    for s in catalogue), "Pinned stream changed or flagged: "+key)
        try:
            hls(url, key)
        except http.HTTPError as exc:
            if key != KN or exc.code not in (403,451):
                raise
            print("Knowledge Network requires a BC playback check. Retaining the exact approved BC link.")

def hls(url,key):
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

def stamp(t):
    return t.strftime("%Y%m%d%H%M%S +0000")

def index_text(folder):
    # Assemble the same validated entries in the order presented in the combined playlist.
    base = os.getenv("PUBLIC_BASE_URL","https://markedmondson.github.io/small-screen-tv").rstrip("/")
    require(re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9_-]+)*",base), "Invalid Pages URL")
    parts = [f'#EXTM3U x-tvg-url="{base}/guide.xml"\n']
    for group in ("bbc","bc","together","family"):
        file=folder/(group+".m3u")
        if file.is_file():
            parts.append(file.read_text(encoding="utf-8").split("\n",1)[1])
    return "".join(parts)

def render(folder, rows, slots, bc=()):
    root = ET.Element("tv")
    for row in rows:
        ET.SubElement(ET.SubElement(root,"channel",id=row["id"]),"display-name").text = row["name"]
    for (start,title),(stop,_) in zip(slots,slots[1:]):
        p = ET.SubElement(root,"programme",channel=SAV,start=stamp(start),stop=stamp(stop))
        ET.SubElement(p,"title",lang="fr").text = title
    for (start,title),(stop,_) in zip(bc,bc[1:]):
        p = ET.SubElement(root,"programme",channel=KN,start=stamp(start),stop=stamp(stop))
        ET.SubElement(p,"title",lang="en").text = title
    ET.indent(root)
    ET.ElementTree(root).write(folder/"guide.xml", encoding="utf-8",xml_declaration=True)
    for group in GROUPS:
        lines = ["#EXTM3U"]
        for row in rows:
            if row["group"] == group:
                lines.extend([f'#EXTINF:-1 tvg-id="{row["id"]}" group-title="{group_label(row)}",{row["name"]}',row["url"]])
        if len(lines)>1:
            (folder/(group+".m3u")).write_text("\n".join(lines)+"\n", encoding="utf-8")
    (folder/"index.m3u").write_text(index_text(folder),encoding="utf-8")
    page = Path("index.html").read_text()
    for group in GROUPS:
        if not (folder/(group+".m3u")).exists():
            page = re.sub('<a href="'+group+r'\.m3u">[^<]+</a>',"",page)
    sources = [r["name"] for r in rows if r["id"] in (SAV,KN)]
    page = page.replace("{{GUIDE}}",
        "Programme times • "+html.escape(" and ".join(sources)) if sources else "Programme times unavailable.")
    (folder/"index.html").write_text(page)

def validate(folder,rows):
    ids = {r["id"] for r in rows}
    require(0 < len(ids) == len(rows) <= 50 and len(set(r["url"] for r in rows)) == len(rows),"duplicate or size")
    seen = set()
    combined=folder/"index.m3u"
    require(combined.is_file() and combined.stat().st_size<32768 and
            combined.read_text(encoding="utf-8")==index_text(folder) and
            combined.read_text(encoding="utf-8").count("\n#EXTINF:")==len(rows),"combined playlist mismatch")
    for file in folder.glob("*.m3u"):
        if file==combined:
            continue
        lines = file.read_text(encoding="utf-8").splitlines()
        require(lines[0]=="#EXTM3U" and len(lines)%2 and len(lines)>1 and file.stat().st_size<32768,file)
        for info,url in zip(lines[1::2],lines[2::2]):
            match = re.fullmatch(r'#EXTINF:-1 tvg-id="([^"]+)" group-title="([^"]+)",(.+)',info)
            require(match and match[1] not in seen and any(
                (match[1],url,file.stem,match[2],match[3]) ==
                (r["id"],r["url"],r["group"],group_label(r),r["name"]) for r in rows), file)
            seen.add(match[1])
    xml = ET.parse(folder/"guide.xml").getroot()
    require(ids == seen == {c.get("id") for c in xml.findall("channel")}
            and len(xml.findall("channel"))==len(ids) and xml.tag=="tv" and (folder/"guide.xml").stat().st_size<250000,"guide mismatch")
    programmes = xml.findall("programme")
    for station in ids.intersection({SAV,KN}):
        blocks = [p for p in programmes if p.get("channel")==station]
        require(len(blocks)>=(14 if station==KN else 23) and all(a.get("stop")<=b.get("start") for a,b in zip(blocks,blocks[1:])), "missing or overlapping schedule")
    for p in programmes:
        require(p.get("channel") in ids and p.findtext("title") and p.get("start")<p.get("stop"),"bad programme")
    print(len(ids),"entries,", len(programmes),"guide listings")

def main():
    rows = [r for r in json.loads(Path("channels.json").read_text()) if r.get("enabled",True)]
    day = dt.datetime.now(ZONE).date()
    with futures.ThreadPoolExecutor(6) as pool:
        pages = [pool.submit(fetch,"https://horaire.savoir.media/"+suffix,1500000)
                 for suffix in ("","1","2")] if any(r["id"]==SAV for r in rows) else []
        # Use the local date in BC. Parse the published UTC offsets for each slot.
        bcday = dt.datetime.now(ZoneInfo("America/Vancouver")).date()
        dates = [bcday+dt.timedelta(days=n) for n in range(3)]
        local_pages = [(d,pool.submit(fetch,f"https://www.knowledge.ca/live?date={d}&full=1",2000000))
                       for d in dates] if any(r["id"]==KN for r in rows) else []
        catalogue = []
        if any(r["group"] != "family" for r in rows):
            blocked = pool.submit(fetch, "https://iptv-org.github.io/api/blocklist.json", 1500000)
            catalogue = json.loads(fetch("https://iptv-org.github.io/api/streams.json",12000000))
            check_blocklist(rows, json.loads(blocked.result()))
        list(pool.map(lambda r:check(r,catalogue), rows))
        slots = [s for i,f in enumerate(pages) for s in listings(day+dt.timedelta(days=i),f.result().decode())]
        bc = [slot for d,f in local_pages for slot in knowledge(d,f.result().decode())]
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        stage = Path(tmp)
        render(stage,rows,slots,bc)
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
