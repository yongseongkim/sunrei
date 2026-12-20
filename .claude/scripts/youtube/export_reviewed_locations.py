"""Export verified locations from a playlist renewal's final review."""

import argparse
import json
from _common import workspace
from common.places import normalize_place_category


def _video_playlists(video):
    if video.get("playlists"):
        return list(video["playlists"])
    if video.get("playlistId") or video.get("sunreiId"):
        entry = {k: video[k] for k in ("playlistId", "sunreiId") if k in video}
        if video.get("playlistTitle"):
            entry["title"] = video["playlistTitle"]
        return [entry]
    return []


def _merge_playlists(existing, incoming):
    seen = {(p.get("playlistId"), p.get("sunreiId")) for p in existing}
    for item in incoming:
        key = (item.get("playlistId"), item.get("sunreiId"))
        if key not in seen:
            seen.add(key)
            existing.append(item)


def export_locations(review):
    videos = {}
    for video in review["videos"]:
        vid = video["videoId"]
        playlists = _video_playlists(video)
        if vid in videos:
            _merge_playlists(videos[vid]["playlists"], playlists)
            continue
        videos[vid] = {
            **{key: video[key] for key in ("videoId", "title", "playlistId", "sunreiId") if key in video},
            "playlists": playlists,
            "locations": [],
        }
    held = []
    for row in review["places"]:
        if row.get("playlists") and row["videoId"] in videos:
            _merge_playlists(videos[row["videoId"]]["playlists"], row["playlists"])
        if row["decision"] != "verified-pending-admin-review":
            held.append({
                "candidateId": row["candidateId"],
                "videoId": row["videoId"],
                "name": row["name"],
                "decision": row["decision"],
                "reason": row.get("description") or "",
            })
            continue
        place = row["place"]
        entry = {
            "candidateId": row["candidateId"],
            "videoId": row["videoId"],
            "name": row["name"],
            "address": place["address"],
            "latitude": place["latitude"],
            "longitude": place["longitude"],
            "googleMapsId": place["googleMapsId"],
            "timestamp": row["sceneTimeSeconds"],
            "videoUrlWithTimestamp": row["sourceUrl"],
            "description": row["description"],
            "provenance": {
                "googlePlaceName": place["name"],
                "lookupId": row["lookupId"],
                "sourceCandidateIds": row["sourceCandidateIds"],
                "extractionRunId": row["serverRunId"],
            },
            "roadviewProposal": row.get("viewpoint"),
        }
        place_category = normalize_place_category(
            place.get("category") or row.get("placeCategory") or row.get("category"),
            place.get("types"),
        )
        if place_category:
            entry["category"] = place_category
        videos[row["videoId"]]["locations"].append(entry)
    exported = {
        "schemaVersion": 1,
        "runId": review["runId"],
        "approvalStatus": "pending",
        "videos": list(videos.values()),
    }
    if held:
        exported["heldLocations"] = held
    return exported


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", help="Review workspace containing review-data.json")
    directory = workspace(parser.parse_args().workspace)
    review = json.loads((directory / "review-data.json").read_text(encoding="utf-8"))
    locations = export_locations(review)
    destination = directory / "locations.json"
    destination.write_text(json.dumps(locations, ensure_ascii=False, indent=2), encoding="utf-8")
    print(destination)
