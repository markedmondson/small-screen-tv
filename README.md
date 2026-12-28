# Small Screen

In Plozz on Apple TV, use [index.m3u](https://markedmondson.github.io/small-screen-tv/index.m3u) and [guide.xml](https://markedmondson.github.io/small-screen-tv/guide.xml) for the full lineup. For an existing source, refresh sources and then refresh the guide. The combined playlist contains news and adult drama. Keep it in a general profile.

For children’s channels only, use [kids.m3u](https://markedmondson.github.io/small-screen-tv/kids.m3u) with the same guide. CBeebies and CBBC appear in both the Kids and BBC playlists. Choose the combined list or the smaller ones to avoid duplicates.

Cocobi Español is in the [Kids section of the watch page](https://markedmondson.github.io/small-screen-tv/#kids). On Apple TV, search for `@cocobi_es` in YouTube and choose **Live**. The channel page opens in YouTube and stays out of the Plozz playlists.

## Music on Apple TV

[Music](https://markedmondson.github.io/small-screen-tv/music.m3u) contains **MTV Classic** from Pluto TV Canada and **J2** and **Juice TV** from New Zealand. MTV Classic groups videos by decade. The guide includes track and artist details when available. J2 focuses on older music videos. Juice TV mixes current and classic videos. Use a general profile for all three.

The build checks the [New Zealand catalogue](https://www.matthuisman.nz/2017/07/new-updated-nz-iptv-files.html) links against the two reviewed stream addresses and checks each live manifest. Only the fixed HTTPS addresses appear in the playlist. The [broadcaster’s viewing options](https://www.juicetv.live/how-to-watch) include Mood, which requires sign-in.

The four NOW feeds (That’s 70s, 80s, 90s00s and Rock) showed a fireplace on Apple TV while their stream and schedule checks continued to pass. They’re disabled in `channels.json`. Check the picture and sound before re-enabling them.

## CBC Vancouver on Apple TV

**index.m3u** and **bc.m3u** include CBC Vancouver (CBUT-DT) with the British Columbia schedule from [CBC Gem](https://gem.cbc.ca/channel/cbc-tv-british-columbia). Both playlists point to **guide.xml**. This is the full regional station, including local news and CBC Kids programming.

The Vancouver URL in iptv-org returned HTTP 404. The [community correction](https://github.com/orgs/iptv-org/discussions/1606) points to a fixed 720p address on CBC’s CDN. The build checks the station, region label and either the old or corrected catalogue address. It only publishes the corrected address. No account details or temporary playback links are stored. CBC may change or restrict this feed. In Canada, use CBC Gem with a free account if direct playback is unavailable.

## BBC playlist for Apple TV

Use **index.m3u** for everything or **bbc.m3u** for just the BBC channels. Both point to the same **guide.xml**. In Plozz, enter that guide address in **EPG URL** if needed. If you already added it, select the source under **TV Sources** and choose **Refresh guide**. See [Plozz guide settings](https://docs.plozz.app/live-tv-channels/).

Use a general profile. The BBC playlist includes UK children’s and general channels and the US ad-supported BBC Earth feed. Regional restrictions and licence requirements still apply.

The hosted build compares each public BBC address with its saved fingerprint, original host, catalogue channel and feed, and expected labels. It never contacts BBC media servers. An HTTP 403 from another location cannot suppress a channel. The player connects directly to the broadcaster. The build has no proxy, credentials or location override. BBC playback was not verified. Edit the enabled flags in channels.json for the hosted playlist.

## Publish from a personal computer

Use Python 3.11 or later with current time zones and GitHub CLI. With the personal CLI already signed in, run `python3 ~/Downloads/small-screen-tv.zip --publish` on the downloaded ZIP. The archive extracts to a temporary directory for the duration of the run. Use --verify instead to run offline tests only.

Alternatively, use the unpacked project. Unpack the project and open a terminal in the folder containing deploy.py. With your personal markedmondson account, run

```sh
gh auth login --hostname github.com --web --scopes workflow
python3 deploy.py --publish
```

Skip login if already signed in with repo and workflow permission. This publishes a **public** fork named small-screen-tv under the personal account and sets up free Pages and standard GitHub Actions. It creates a fresh tracked tree on top of the upstream commit, keeping the original history. The deployed site contains only the generated files in site/. Never add credentials, private streams, accounts or personal information. The script checks the account, runs tests, builds locally, creates the fork with gh, limits the fork to GitHub-owned actions, dispatches the workflow and checks HTTPS output. If a partially completed launch needs another attempt, inspect the new fork first, then use python3 deploy.py --resume with the identical source. Never use --resume for unrelated existing repositories. It will stop on divergent commits. Do not sync master with the original catalogue, which would reintroduce unrelated workflow files and thousands of channels.

After successful deployment, copy the HTTPS links printed at the end. In Plozz open Live TV → TV Sources, add an M3U URL ending in /index.m3u, and set the XMLTV guide to /guide.xml on the same site. Disable the old large source first. Import the combined list or the separate lists to avoid duplicates. See [Plozz Live TV](https://plozz.app/live-tv/). Local examples in site/ are a dated snapshot. MP4 replay support needs testing on the actual player.

## Selection

Plozz groups channels by what you want to watch. **Kids** contains dedicated children’s channels. **Music** contains J2, Juice TV and MTV Classic. **General** includes films, sport, Robot Wars, CBC Vancouver and BBC One to Four. **Discovery** includes Knowledge Network, Savoir média, BBC Earth and the solar replays. The separate BBC and BC playlists keep the same addresses and station IDs. Each entry links to an image through the M3U tvg-logo attribute and its XMLTV channel icon. Plozz downloads images directly from [TV Logos](https://github.com/tv-logo/tv-logos), Wikimedia, CBC Gem, Samsung TV Plus, 10, Pluto TV, Mood and NASA/SDO.

| Playlist | Contents | Viewing notes |
| --- | --- | --- |
| kids.m3u | CBeebies, CBBC, [CBC Kids](https://gem.cbc.ca/channel/cbc-kids), The LEGO Channel, [PBS Kids Pacific](https://pbskids.org/videos/watch/live), NickToons 90s, [90’s Kids](https://pluto.tv/us/watch/live-tv/30685/) and Totally Turtles | NickToons 90s is Australian and 90’s Kids is American. The UK Turtles feed includes the 1987 cartoon. |
| music.m3u | [J2 and Juice TV](https://www.juicetv.live/tv-guide) and [MTV Classic](https://pluto.tv/ca/watch/live-tv/31966/) | Videos may include mature material. The Juice TV website uses New Zealand time. |
| general.m3u | [DAZN TV](https://pluto.tv/ca/watch/live-tv/31624/), [beIN SPORTS XTRA](https://www.beinsportsxtra.com/en/beinsportsxtra/where-to-find-us), [Robot Wars by Mech+](https://www.mech-plus.com/), [80s Rewind](https://pluto.tv/us/watch/live-tv/18223/), CBC Vancouver and BBC One to Four | DAZN TV is Pluto Canada’s free channel with replays and highlights. beIN SPORTS XTRA carries several sports in English. 80s Rewind shows films. |
| bbc.m3u | CBeebies, CBBC, BBC One London, BBC Two, BBC Three, BBC Four, BBC Earth US | Regional playback test. Use only where authorised. |
| bc.m3u | [Knowledge Network](https://www.knowledge.ca/live) and [CBC Vancouver](https://gem.cbc.ca/channel/cbc-tv-british-columbia) | Knowledge Network is for BC residents. Both carry children’s blocks and general programmes. |
| together.m3u | [Savoir média](https://horaire.savoir.media/) | Québec science, society, arts and history. Preview mature subjects and choose episodes together. Listed at 360p. |
| family.m3u | [NASA/SDO](https://sdo.gsfc.nasa.gov/gallery/copyright/) | Two silent daily solar replays, sunspots and corona. These are short movies without scheduled airtimes. Courtesy of NASA/SDO and the AIA, EVE, and HMI science teams. |

## Private local playlists

The watch page links to the official players. These are independent of the Plozz streams. [TVOkids](https://www.tvokids.com/live/stream) has a signed public playback address. A private local export keeps that address out of Git, Actions logs and Pages. Run this in the unpacked folder on a computer in Canada.

```sh
python3 regional.py ca
```

Use private/ca.m3u with a player that supports local files. Keep it private. If the signed address changes the export stops for review. [Plozz on iPhone or iPad](https://docs.plozz.app/live-tv/) accepts a file, which stays on that device. Apple TV needs a hosted URL. The [free TVOkids Apple TV app](https://apps.apple.com/ca/app/tvokids-smart-tv/id1589482498) is a separate option.

The optional uk and us commands perform stricter playback checks for local copies. They have no effect on bbc.m3u. The region argument selects a list and leaves your connection unchanged. Use only where the provider permits access and third-party playback. The cloud checks returned HTTP 403 for the BBC feeds.

* **uk** selects the UK BBC channels for eligible UK viewers with a TV licence. CBeebies and CBBC are grouped under Kids. BBC One London, Two, Three and Four are general viewing and can contain news and mature content. Keep this whole list away from unsupervised profiles.
* **us** selects the free, ad-supported BBC Earth US service. This is separate from the Canadian subscription channel. See [BBC Studios](https://www.bbcstudiospressroom.com/press/bbc-studios-launches-new-bbc-earth-fast-channel-ahead-of-earth-day/).

Use python3 regional.py followed by the applicable region code. Each list requires all enabled station manifests to pass locally. A denial leaves the previous private file untouched. Disable individual stations in regional.json if needed. Exact source fingerprints prevent automated switching to a mirror. Private exports contain no location overrides or provider credentials supplied by a user. They never enter the site folder. The service may expire or withdraw URLs at any time.

## Refresh and curate

Edit channels.json on master. Toggle enabled or remove an entry. Keep at least one. Every change to that file runs the workflow, as does Actions → Refresh listings → Run workflow. The regular refresh runs daily at 10:17 UTC. After [60 days of inactivity](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows) GitHub can disable scheduled runs. Re-enable the workflow if needed.

Use python3 -m unittest and python3 build.py for local verification. For stations from [iptv-org](https://github.com/iptv-org/api) the build checks the exact channel, feed, URL and labels. CBC Vancouver has the address correction described above. For CBC Kids, DAZN TV, Robot Wars and Totally Turtles, the catalogue currently leaves both IDs blank. The build requires the exact catalogue title, pinned URL and approved labels for these entries. The build checks [blocked channel IDs](https://iptv-org.github.io/api/blocklist.json) across all feeds, then verifies stream labels. Only individually pinned regional sources can carry the Geo-blocked label. A regional access denial on the runner keeps the reviewed BC, CBC Kids and NickToons 90s links. Missing or malformed blocklist data also stops the build. A missing geo-block label does not establish Canadian viewing rights. A DMCA tag triggers a warning on a reviewed broadcaster entry. Unsuitable-content flags remain blocked. No new source is discovered or added from a removal notice. An upstream removal will still prevent the exact catalogue match. Disable withdrawn stations and rerun to remove them from the published site. The selected sources are deliberately pinned. A URL change, unexpected flag, broken required schedule or failed required playback check stops the entire publication and leaves the last successful Pages deployment up. A stale guide will eventually run out of listings. Review the broadcaster, usage terms, suitability and region yourself before editing the URL. New hosts and new family content require an explicit build.py review. The cap is 50. Never automatically import a new upstream entry.

For NickToons 90s and the Pluto TV channels, the player requests a fresh session from the public catalogue link. The build checks the redirect destination and station identifier without saving or following the session URL. NickToons 90s works in AVPlayer with its normal headers. The extra user agent in the catalogue is checked but never sent or exported.

The XMLTV guide covers about three days for most stations. Times are in UTC so the player can display them in your time zone.

* [Cascade PBS](https://www.cascadepbs.org/schedule/) supplies the Pacific schedule from KCTS Kids in Seattle. The build uses the broadcaster’s UTC timestamps, including when Vancouver and Seattle have different offsets.
* [Samsung TV Plus US](https://github.com/matthuisman/i.mjh.nz/tree/master/SamsungTVPlus) supplies a few hours of LEGO listings. The daily guide omits placeholders and expired slots. If the provider has no usable titles, the channel stays available.
* [10 in Sydney](https://i.mjh.nz/au/Sydney/) supplies NickToons 90s listings. A start rounded down to the minute can overlap the previous episode by a few seconds. The build trims the previous end to that start.
* Pluto TV supplies about a day of listings for 90’s Kids, Totally Turtles, DAZN TV, 80s Rewind and MTV Classic. Each guide must match the channel ID used for playback and the expected name. Once named programmes run out, the guide stays blank until the next refresh.
* [beIN’s TV guide](https://www.beinsports.com/en-us/tv-guide) supplies up to three days of beIN SPORTS XTRA listings, including match details.
* For Robot Wars by Mech+, the [Plex UK guide](https://github.com/matthuisman/i.mjh.nz/tree/master/Plex) supplies episode names. The Samsung TV Plus UK guide fills uncovered times on the same broadcast. Either guide can be used on its own.
* [Sky NZ](https://i.mjh.nz/SkyGo/) lists [Juice TV on 25 and J2 on 26](https://www.juicetv.live/how-to-watch). The build verifies each name and channel ID before using its listings.
* If the paused NOW feeds are enabled again, Rakuten TV supplies their programme titles and times. Each schedule must match both the station’s URL name and numeric ID. A missing, mismatched or stale schedule leaves that station’s guide blank.
* CBC Kids is a separate 24-hour stream. It has no verified episode schedule. The guide leaves its grid empty and keeps the local children’s block with CBC Vancouver.
* [BBC schedules](https://ibl.api.bbci.co.uk/ibl/v1/channels) supply start and end times, titles and available episode titles for CBeebies, CBBC, BBC One London, BBC Two England, BBC Three and BBC Four. Overnight broadcasts can appear on two adjacent days. The guide keeps each airing once and preserves the BBC’s own off-air listings.
* BBC Earth uses the US FAST listings from the [Roku XMLTV guide](https://github.com/matthuisman/i.mjh.nz/tree/master/Roku). The build checks the station ID and name and copies only the times, titles and episode numbers. These programmes can differ from BBC Earth in Canada.
* [CBC Gem](https://gem.cbc.ca/channel/cbc-tv-british-columbia) supplies the British Columbia broadcast times, titles and episode names. When a published end time overlaps the next programme, the next start time takes precedence.
* [Savoir média](https://horaire.savoir.media/) and [Knowledge Network](https://www.knowledge.ca/live) provide start times and titles. Their last slot is omitted when there is no following start time. Knowledge Kids appears as one programming block.

The checks test schedules, manifest structure and file headers. Programme listings do not establish playback availability.

Derived from [iptv-org/iptv](https://github.com/iptv-org/iptv) under the included Unlicense. [Free-TV](https://github.com/Free-TV/IPTV) inspired one stream per feed. Third-party programming remains with its rights holders.
