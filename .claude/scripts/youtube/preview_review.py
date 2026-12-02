"""Serve a renewal's reviewed YouTube scenes on the loopback interface."""

import argparse
import json
import re
from collections import defaultdict
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template
from urllib.parse import parse_qs, urlencode, urlsplit

from _common import workspace


def time_label(seconds):
    if seconds is None:
        return "장면 시각 미상"
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}:{seconds:02d}"


def render_page(review, selected_id):
    rows = review["places"]
    if not rows:
        return '<!doctype html><html lang="ko"><meta charset="utf-8"><title>장소 검토</title><p>검토할 장소가 없습니다.</p></html>'
    if selected_id is None:
        selected_id = rows[0]["candidateId"]
    selected = next((row for row in rows if row["candidateId"] == selected_id), None)
    if selected is None:
        return None
    groups = defaultdict(list)
    for row in rows:
        query = urlencode({"candidate": row["candidateId"]})
        current = ' aria-current="page"' if row is selected else ""
        groups[row["videoId"]].append(
            f'<li><a href="?{escape(query)}"{current}>{escape(row["name"])}'
            f'<small>{time_label(row["sceneTimeSeconds"])}</small></a></li>'
        )
    titles = {v["videoId"]: v["title"] for v in review["videos"]}
    playlists_by_vid = defaultdict(list)
    for video in review["videos"]:
        labels = [
            p.get("title") or p.get("playlistId")
            for p in video.get("playlists", [])
            if p.get("title") or p.get("playlistId")
        ]
        if not labels and (video.get("playlistTitle") or video.get("playlistId")):
            labels = [video.get("playlistTitle") or video.get("playlistId")]
        for label in labels:
            if label not in playlists_by_vid[video["videoId"]]:
                playlists_by_vid[video["videoId"]].append(label)
    navigation = "".join(
        f'<section><h3>{escape(titles[video_id])}</h3><ul>{"".join(items)}</ul></section>'
        for video_id, items in groups.items()
    )
    video_id = selected["videoId"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValueError(f"Invalid YouTube video ID: {video_id!r}")
    seconds = selected["sceneTimeSeconds"]
    if seconds is not None and (type(seconds) is not int or seconds < 0):
        raise ValueError(f"Invalid reviewed scene time: {seconds!r}")
    watch = {"v": video_id}
    embed = {"playsinline": 1}
    if seconds is not None:
        watch["t"] = f"{seconds}s"
        embed["start"] = seconds
    place = selected.get("place")
    if place:
        maps_query = urlencode({"api": 1, "query": place["name"], "query_place_id": place["googleMapsId"]})
        map_html = (f'<a href="https://www.google.com/maps/search/?{escape(maps_query)}" target="_blank" rel="noopener">'
                    f'{escape(place["name"])}</a> · {escape(place["address"])}')
    else:
        map_html = "장소 확인 보류"
    difference = ""
    if "storedSceneTimeSeconds" in selected and selected["storedSceneTimeSeconds"] != seconds:
        difference = f'<p class="notice">승인 API의 기본 시각은 {time_label(selected["storedSceneTimeSeconds"])}입니다. 위 플레이어는 검토한 시각을 사용합니다.</p>'
    playlist_labels = playlists_by_vid.get(video_id) or []
    header_title = f'{titles[video_id]} ({", ".join(playlist_labels)})' if len(playlist_labels) > 1 else titles[video_id]
    return TEMPLATE.substitute(
        navigation=navigation, title=escape(header_title), name=escape(selected["name"]),
        description=escape(selected.get("description") or ""), scene=time_label(seconds),
        embed=f"https://www.youtube.com/embed/{video_id}?{escape(urlencode(embed))}",
        watch=f"https://www.youtube.com/watch?{escape(urlencode(watch))}", maps=map_html, difference=difference,
    )


TEMPLATE = Template(Path(__file__).with_name("preview_review.html").read_text(encoding="utf-8"))


def serve(review, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            if url.path != "/":
                self.send_error(404)
                return
            query = parse_qs(url.query, keep_blank_values=True)
            page = render_page(review, query.get("candidate", [None])[0])
            if page is None:
                self.send_error(404)
                return
            body = page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", help="Review workspace containing review-data.json")
    parser.add_argument("--port", type=int, default=0, help="Local port (default: choose a free port)")
    args = parser.parse_args()
    data = (workspace(args.workspace) / "review-data.json").read_text(encoding="utf-8")
    serve(json.loads(data), args.port)
