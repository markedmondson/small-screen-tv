"""Create private, region-specific M3Us on a viewer's own computer."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

from build import check_blocklist, fetch, hls, require

ROOT = Path(__file__).resolve().parent
API = "https://iptv-org.github.io/api/"

def resolve(row, streams, blocked):
    check_blocklist([row], blocked)
    key = row["id"]
    channel, feed = key.split("@")
    labels = [] if row["region"] == "ca" else ["Geo-blocked"]
    require(re.fullmatch(r"[\w.@-]+",key) and row["group"] in ("Kids","General","Nature")
            and row["name"].isprintable() and '"' not in row["name"], "Invalid station")
    for source in streams:
        if (source.get("channel"),source.get("feed")) != (channel,feed):
            continue
        url = source["url"]
        if hashlib.sha256(url.encode()).hexdigest() != row["pin"]:
            continue
        parts = urlsplit(url)
        require(source.get("labels")==labels and not source.get("user_agent") and not source.get("referrer")
                and parts.scheme=="https" and parts.netloc==row["host"] and parts.path.endswith(".m3u8")
                and url.isprintable() and not parts.query and not parts.fragment, "Changed source policy")
        hls(url,key)
        return url
    raise ValueError("No exact catalogue match")

def export(region,rows,streams,blocked,directory):
    items = [r for r in rows if r["region"]==region and r.get("enabled",True)]
    require(items and len(items)<=12 and len({r["id"] for r in items})==len(items),"Invalid selection")
    lines=["#EXTM3U"]
    refused=False
    for row in items:
        try:
            url=resolve(row,streams,blocked)
            require(url not in lines,"Duplicate URL")
        except Exception as exc:
            # Errors may contain signed URLs. Never echo the exception or URL.
            status = f"HTTP {exc.code}" if isinstance(exc,HTTPError) else "source check failed"
            print(row["name"],status)
            refused=True
            continue
        print(row["name"],"HLS manifest verified")
        lines.extend([f'#EXTINF:-1 tvg-id="{row["id"]}" group-title="{row["group"]} • {region.upper()}",{row["name"]}',url])
    if refused:
        print("No file changed. Review unavailable entries in regional.json.")
        return False
    require(len(lines)==1+2*len(items),"Incomplete playlist")
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not directory.is_symlink(),"Unexpected output directory")
    dest=directory/(region+".m3u")
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        stage=Path(tmp)/dest.name
        with stage.open("x",encoding="utf-8") as out:
            os.chmod(stage,0o600)
            out.write("\n".join(lines)+"\n")
        require(stage.read_text(encoding="utf-8").splitlines()==lines,"Invalid playlist")
        stage.replace(dest)
    print("Created",dest.name,"under private/. Keep this file private.")
    return True

def main():
    parser=argparse.ArgumentParser(description="Use only for services you may access locally. No proxy or access override.")
    parser.add_argument("region",choices=["ca","uk","us"],help="Choose a local list. This does not change your location.")
    region=parser.parse_args().region
    rows=json.loads((ROOT/"regional.json").read_text())
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        a=pool.submit(fetch,API+"streams.json",12000000)
        b=pool.submit(fetch,API+"blocklist.json",1500000)
        return export(region,rows,json.loads(a.result()),json.loads(b.result()),ROOT/"private")

if __name__=="__main__":
    raise SystemExit(0 if main() else 1)
