"""Update spots on an existing Sunrei from workspace locations while preserving matching spot IDs.

Preserves the Sunrei ID, source, published status, and existing spot IDs whose
(googleMapsId, sourceLink) or (rounded coords, sourceLink) match. Unmatched old
spots are soft-deleted by the server and new ones are added. Dry-run by default.

Usage:
    uv run python update_sunrei_spots.py <ID> <SUNREI_ID> [--prod] [--commit]
        [--summary "..."] [--description "..."] [--tag-ids a,b]
"""
import copy
import json
import sys

from _common import admin_api, admin_token, workspace
from create_sunrei import build_spots


def arg(args, flag, default=None):
    return args[args.index(flag) + 1] if flag in args else default


def _spot_keys(spot):
    place = spot.get("place") or {}
    source_link = (spot.get("sourceLink") or "").strip()
    keys = []
    if place.get("googleMapsId"):
        keys.append(("gmid", place["googleMapsId"], source_link))
    lat, lng = place.get("latitude"), place.get("longitude")
    if lat is not None and lng is not None:
        keys.append(("coord", round(float(lat), 5), round(float(lng), 5), source_link))
    return keys


def attach_existing_spot_ids(existing_spots, new_spots):
    """Attach existing spot IDs to matching new spots so PUT updates in-place instead of churning IDs."""
    by_key = {}
    for spot in existing_spots:
        spot_id = spot.get("id")
        if not spot_id:
            continue
        for key in _spot_keys(spot):
            by_key.setdefault(key, []).append(spot_id)

    used_ids = set()
    merged = []
    for spot in new_spots:
        entry = copy.deepcopy(spot)
        matched_id = None
        for key in _spot_keys(entry):
            for candidate_id in by_key.get(key, ()):
                if candidate_id not in used_ids:
                    matched_id = candidate_id
                    break
            if matched_id:
                break
        if matched_id:
            entry["id"] = matched_id
            used_ids.add(matched_id)
        merged.append(entry)
    return merged


def main():
    args = sys.argv[1:]
    ws_id, sunrei_id = args[0], args[1]
    prod = "--prod" in args
    commit = "--commit" in args
    tag_ids = [t for t in arg(args, "--tag-ids", "").split(",") if t]
    ws = workspace(ws_id)
    token = admin_token()
    if not token:
        print("no admin token")
        sys.exit(1)

    st, body = admin_api("GET", f"/admin/sunreis/{sunrei_id}", token, prod=prod)
    if st != 200:
        print(f"GET failed {st}: {str(body)[:300]}")
        sys.exit(1)
    old = body.get("spots", [])
    published = body.get("publishedAt") is not None

    with (ws / "locations.json").open(encoding="utf-8") as file:
        locs = json.load(file)
    built_spots, skipped = build_spots(locs, tag_ids)
    merged_spots = attach_existing_spot_ids(old, built_spots)
    reused = sum(1 for spot in merged_spots if "id" in spot)

    payload = {"spots": merged_spots}
    if arg(args, "--summary"):
        payload["summary"] = arg(args, "--summary")
    if arg(args, "--description"):
        payload["description"] = arg(args, "--description")

    print(f"--- {'PROD' if prod else 'LOCAL'} {'COMMIT' if commit else 'DRY-RUN'} ---")
    print(f"sunrei:  {sunrei_id} ({'published' if published else 'draft'})")
    print(f"keep:    {reused} existing spots (delete {len(old) - reused}, add {len(merged_spots) - reused})")
    if skipped:
        print(f"skipped: {skipped} without coords")

    if not commit:
        print("\nDry-run only. Re-run with --commit to update.")
        return

    st, resp = admin_api("PUT", f"/admin/sunreis/{sunrei_id}", token, payload, prod=prod)
    if st == 200:
        kept = resp or body
        nspots = len((resp or {}).get("spots", old))
        print(f"\n✓ updated {sunrei_id}: now {nspots} spots ({'published' if (kept.get('publishedAt') or published) else 'draft'})")
    else:
        print(f"\n✗ update failed {st}: {str(resp)[:400]}")
        sys.exit(1)


if __name__ == "__main__":
    main()
