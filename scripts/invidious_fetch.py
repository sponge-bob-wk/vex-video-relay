#!/usr/bin/env python3
"""Download a single YouTube video via a public Invidious instance.

Used as a fallback when yt-dlp is met with "Sign in to confirm you're not a bot".
Only supports single-video URLs. Video + audio are downloaded separately and
merged with ffmpeg when the instance returns adaptive formats only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

INSTANCES = [
    "https://yt.chocolatemoo53.com",
    "https://invidious.nerdvpn.de",
    "https://invidious.tiekoetter.com",
    "https://inv.nadeko.net",
]


def log(*args):
    print(*args, flush=True)


def get_json(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def video_id(value):
    value = value.strip()
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", value):
        return value
    m = re.search(r'(?:[?&]v=|youtu\.be/|/live/|/shorts/|/embed/)([0-9A-Za-z_-]{11})', value)
    return m.group(1) if m else None


def height_of(fmt):
    q = (fmt.get("qualityLabel") or fmt.get("quality") or "").lower()
    m = re.search(r"(\d+)p", q)
    if m:
        return int(m.group(1))
    res = fmt.get("resolution") or ""
    m = re.search(r"x(\d+)", res)
    return int(m.group(1)) if m else 0


def bitrate(fmt):
    try:
        return int(fmt.get("bitrate") or 0)
    except (TypeError, ValueError):
        return 0


def pick_formats(data, height):
    muxed = data.get("formatStreams") or []
    if muxed:
        fitting = [f for f in muxed if height_of(f) and height_of(f) <= height]
        pool = fitting or muxed
        return max(pool, key=lambda f: (height_of(f), bitrate(f))), None

    adaptive = data.get("adaptiveFormats") or []
    videos = [f for f in adaptive if str(f.get("type", "")).startswith("video/mp4")]
    audios = [f for f in adaptive if str(f.get("type", "")).startswith("audio/mp4")]
    if not videos or not audios:
        return None, None

    fitting = [f for f in videos if height_of(f) and height_of(f) <= height]
    pool = fitting or videos
    v = max(pool, key=lambda f: (height_of(f), bitrate(f)))
    a = max(audios, key=bitrate)
    return v, a


def absolute(url, base):
    if not url:
        return url
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return base.rstrip("/") + "/" + url.lstrip("/")


def is_instance_hosted(url, base):
    """local=false gives googlevideo URLs signed with the instance's IP,
    which are always 403 when fetched from our runner. Only accept URLs that
    go through the instance itself or are relative."""
    if not url:
        return False
    if url.startswith("/"):
        return True
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
        bhost = urllib.parse.urlparse(base).netloc.lower()
        return host == bhost
    except Exception:
        return False


def parse_time(value):
    value = value.strip()
    parts = value.split(":")
    try:
        total = 0.0
        for p in parts:
            total = total * 60 + float(p)
        return total
    except ValueError:
        return None


def parse_section(value):
    if not value:
        return None
    value = value.strip()
    if "," in value:
        value = value.split(",")[0]
    if value.startswith("*"):
        value = value[1:]
    m = re.match(r"^([0-9:.]+)-([0-9:.]+)$", value)
    if not m:
        return None
    start = parse_time(m.group(1))
    end = parse_time(m.group(2))
    if start is None or end is None or end <= start:
        return None
    return start, end


def run(cmd):
    log("+ " + " ".join(cmd[:10]) + (" ..." if len(cmd) > 10 else ""))
    return subprocess.run(cmd).returncode == 0


def download_part(url, dest, section):
    if section:
        start, end = section
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
            "-user_agent", UA,
            "-ss", str(start), "-t", str(end - start),
            "-i", url, "-c", "copy", dest,
        ]
        return run(cmd)

    req = urllib.request.Request(url, headers={"User-Agent": UA})
    total = 0
    with urllib.request.urlopen(req, timeout=90) as r, open(dest, "wb") as f:
        while True:
            chunk = r.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    log(f"downloaded {total / 1048576:.1f} MB -> {os.path.basename(dest)}")
    return total > 100000


def safe_title(title, vid):
    title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", title)
    title = re.sub(r"\s+", " ", title).strip()
    return (title[:90] or vid)


def save_video(base, v, a, section, out_dir, title, vid):
    suffix = ""
    if section:
        suffix = f" [{int(section[0])}s-{int(section[1])}s]"
    out = os.path.join(out_dir, f"{vid} - {safe_title(title, vid)}{suffix}.mp4")
    if section is None:
        out = os.path.join(out_dir, f"{vid} - {safe_title(title, vid)}.mp4")

    vurl = absolute(v.get("url"), base)
    log("video url host:", urllib.parse.urlparse(vurl).netloc, "height:", height_of(v))

    if a is None:
        ok = download_part(vurl, out, section)
        return out if ok and os.path.exists(out) and os.path.getsize(out) > 100000 else None

    aurl = absolute(a.get("url"), base)
    log("audio url host:", urllib.parse.urlparse(aurl).netloc, "bitrate:", bitrate(a))
    tv = out + ".video.mp4"
    ta = out + ".audio.m4a"
    ok = download_part(vurl, tv, section) and download_part(aurl, ta, section)
    if ok:
        ok = run([
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-y",
            "-i", tv, "-i", ta,
            "-c", "copy", "-map", "0:v:0", "-map", "1:a:0", out,
        ])
    for f in (tv, ta):
        try:
            os.remove(f)
        except OSError:
            pass
    return out if ok and os.path.exists(out) and os.path.getsize(out) > 100000 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--height", type=int, default=480)
    ap.add_argument("--sections", default="")
    ap.add_argument("--out-dir", default="downloads")
    ap.add_argument("--instances", default="")
    args = ap.parse_args()

    vid = video_id(args.url)
    if not vid:
        log("not a single-video URL, cannot use Invidious fallback:", args.url)
        return 2

    section = parse_section(args.sections)
    if args.sections and section is None:
        log("could not parse --sections:", args.sections)
        return 2

    instances = [x.strip() for x in args.instances.split(",") if x.strip()] or INSTANCES
    os.makedirs(args.out_dir, exist_ok=True)

    for base in instances:
        data = None
        chosen_local = None
        for local in ("true", "false"):
            attempts = 3 if local == "true" else 1
            for attempt in range(attempts):
                api = f"{base}/api/v1/videos/{vid}?local={local}"
                try:
                    d = get_json(api)
                except Exception as e:
                    log("instance failed:", base, local,
                        f"{type(e).__name__}: {e}")
                    d = None
                if d and not d.get("error"):
                    v, a = pick_formats(d, args.height)
                    if v and is_instance_hosted(v.get("url"), base) and (
                            a is None or is_instance_hosted(a.get("url"), base)):
                        data = d
                        chosen_local = local
                        break
                    log("formats unusable:", base, "local:", local,
                        "formatStreams:", len(d.get("formatStreams") or []),
                        "adaptive:", len(d.get("adaptiveFormats") or []),
                        "videoURLhost:",
                        urllib.parse.urlparse(v.get("url") or "").netloc
                        if v else "-")
                elif d and d.get("error"):
                    log("instance error:", base, str(d.get("error"))[:160])
                if attempt + 1 < attempts:
                    time.sleep(5)
            if data:
                break
            if local == "false":
                continue
        if not data:
            continue

        local = chosen_local
        v, a = pick_formats(data, args.height)
        title = data.get("title") or vid
        log("instance:", base, "local:", local, "title:", title,
            "length:", data.get("lengthSeconds"))

        out = save_video(base, v, a, section, args.out_dir, title, vid)
        if out:
            log("OKFILE", out)
            log("META", json.dumps({
                "id": vid, "title": title,
                "lengthSeconds": data.get("lengthSeconds"),
                "instance": base, "local": local,
                "file": out,
            }, ensure_ascii=False))
            return 0
        log("download failed via", base, "local:", local)

    log("all Invidious fallbacks failed")
    return 1


if __name__ == "__main__":
    sys.exit(main())
