"""Geocode locations via Google Maps Places API (Text Search), with guards.

Two modes:
    # one-off lookup — prints the best match and a mismatch warning
    uv run python .claude/scripts/youtube/geocode.py --query "토리키조쿠" --area "시부야"

    # workspace backfill — fills missing coords in locations.json, flags mismatches
    uv run python .claude/scripts/youtube/geocode.py <ID>

Guards (from experience): never geocode a bare address — an address-only query returns
the nearest business (a wrong pin); a `name` that looks like hours/phone/an address, or
that the extractor marked as unknown ("상호 미상"), is not searched; each result is flagged
(`geocodeWarning`) when its displayName differs from the queried name, adds words other
than a branch or area to it ('옛집' -> '옛집국수'), or its Korean address is outside the
area's 시/구/군.
"""
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from _common import http_json, load_google_api_key, workspace

PLACES = "https://places.googleapis.com/v1/places:searchText"
FIELDS = (
    "places.displayName,places.formattedAddress,places.location,"
    "places.id,places.googleMapsUri,places.types,places.businessStatus"
)
BAD_NAME = re.compile(r"\d{1,2}:\d{2}|\d{2,4}[-–]\d{3,4}[-–]\d{4}|^\s*\d+\s|매일|평일|주말|영업시간|휴무")
CID_QUERY = re.compile(r"[?&]cid=(\d+)")
HEX_FTID = re.compile(r"!1s0x[0-9a-fA-F]+:0x([0-9a-fA-F]+)")
NON_VENUE_TYPES = frozenset({
    "bus_stop",
    "transit_stop",
    "transit_station",
    "subway_station",
    "train_station",
    "premise",
    "subpremise",
    "street_address",
    "route",
    "intersection",
})
CATEGORY_TYPES = {
    "lodging": {"hotel", "resort_hotel", "lodging", "extended_stay_hotel", "motel", "guest_house", "bed_and_breakfast"},
    "hotel": {"hotel", "resort_hotel", "lodging", "extended_stay_hotel"},
    "restaurant": {"restaurant", "korean_restaurant", "japanese_restaurant", "italian_restaurant", "french_restaurant",
                   "ramen_restaurant", "steak_house", "breakfast_restaurant", "food"},
    "cafe": {"cafe", "coffee_shop", "bakery", "dessert_shop", "ice_cream_shop"},
    "bakery": {"bakery", "cafe", "food_store"},
    "bar": {"bar", "wine_bar", "pub", "cocktail_bar", "izakaya"},
    "attraction": {"tourist_attraction", "castle", "historical_landmark", "museum", "park", "landmark"},
}


def looks_like_non_name(name):
    return bool(BAD_NAME.search(name or ""))


def norm(s):
    return re.sub(r"[\s\-·]", "", (s or "").lower())


def name_matches(a, b):
    x, y = norm(a), norm(b)
    return bool(x) and bool(y) and (x in y or y in x)


# 추출기가 상호를 못 찾으면 이름에 "상호 미상", "(상호 미확인)"처럼 남긴다.
UNNAMED = re.compile(r"상호\s*(?:미상|미확인|불명)|(?:미상|미확인)\s*\)")
UNNAMED_WARNING = "venue name unknown; not searched — find the venue by web research and give its place when approving"
PARENS = re.compile(r"\([^)]*\)")
# 시/구/군만 본다. 도로명 주소에는 동이 잘 들어가지 않아서 동까지 보면 대부분 걸린다.
DISTRICT = re.compile(r"[가-힣]{1,6}(?:시|구|군)(?![가-힣])")
# 건대입구, 부산항구 같은 역·항구 이름도 구로 끝난다.
NOT_DISTRICT_SUFFIXES = ("입구", "출구", "항구")


def looks_unnamed(name):
    return bool(UNNAMED.search(name or ""))


def extra_words(name, display, area=""):
    """Return what Google's name adds to the extracted name, or None when the rest is a branch, the area, or a romanization."""
    x, y = norm(PARENS.sub("", name or "")), norm(PARENS.sub("", display or ""))
    if not x or not y or x == y or not (x in y or y in x):
        return None
    shorter, longer = sorted((x, y), key=len)
    extra = longer.replace(shorter, "", 1)
    if extra.endswith("점") or re.fullmatch(r"[a-z0-9&'.]+", extra) or extra in norm(area):
        return None
    return extra


def branch_mismatch(area, address):
    """Return the area districts missing from a Korean address, or None when it agrees or cannot be judged."""
    if not area or not address or not address.startswith("대한민국"):
        return None
    districts = [d for d in DISTRICT.findall(area) if not d.endswith(NOT_DISTRICT_SUFFIXES)]
    missing = [district for district in districts if district not in address]
    return missing or None


def venue_warning(name, display, area="", address="", aliases=()):
    """Return why a Places result may not be the venue the video named, or None.

    A substring match alone let '옛집' land on '옛집국수' in another district, so a match also has to
    add nothing but a branch or area word, and a Korean address has to sit in the area's 시/구/군.
    """
    names = [n for n in (name, *aliases) if n]
    matching = [n for n in names if name_matches(n, display)]
    if not matching:
        return f"displayName '{display}' != '{name}'; verify"
    extras = [extra_words(n, display, area) for n in matching]
    if all(extras):
        return f"displayName '{display}' adds '{extras[0]}' to '{name}'; check it is the same venue"
    missing = branch_mismatch(area, address)
    if missing:
        return f"address '{address}' is not in {', '.join(missing)} from the area '{area}'; verify"
    return None


def extract_maps_cid(url):
    """Extract a decimal Google Maps CID from ?cid=... or !1s0x...:0x... URLs."""
    if not url:
        return None
    text = urllib.parse.unquote(str(url))
    match = CID_QUERY.search(text)
    if match:
        return match.group(1)
    match = HEX_FTID.search(text)
    if match:
        return str(int(match.group(1), 16))
    return None


def resolve_short_map_url(url, timeout=10):
    """Follow redirects on a Google Maps share link and return its final URL and CID."""
    if not url:
        return {"url": None, "cid": None}
    direct_cid = extract_maps_cid(url)
    if direct_cid:
        return {"url": url, "cid": direct_cid}
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_url = response.geturl()
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        return {"url": url, "cid": None, "error": str(error)}
    return {"url": final_url, "cid": extract_maps_cid(final_url)}


def is_non_venue_place(place):
    """Return True for transit stops or bare street-address/premise entries."""
    types = list(place.get("types") or [])
    if not types:
        return False
    if types[0] in NON_VENUE_TYPES:
        return True
    meaningful = [t for t in types if t not in {"point_of_interest", "establishment"}]
    return bool(meaningful) and all(t in NON_VENUE_TYPES for t in meaningful)


def normalize_place(place):
    loc = place.get("location", {})
    return {
        "displayName": (place.get("displayName") or {}).get("text"),
        "address": place.get("formattedAddress"),
        "latitude": loc.get("latitude"),
        "longitude": loc.get("longitude"),
        "googleMapsId": place.get("id"),
        "googleMapsUri": place.get("googleMapsUri"),
        "types": list(place.get("types") or []),
        "businessStatus": place.get("businessStatus"),
    }


def search_candidates(key, text, page_size=5):
    status, body = http_json(
        "POST", PLACES,
        headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": FIELDS},
        body={"textQuery": text, "languageCode": "ko", "pageSize": page_size},
    )
    if status != 200:
        return None, f"HTTP {status}: {str(body)[:200]}"
    places = (body or {}).get("places") or []
    if not places:
        return None, "no result"
    return [normalize_place(p) for p in places[:page_size]], None


def pick_best_candidate(candidates, name="", aliases=(), area="", category="", expected_cid=None):
    """Select the best venue candidate from Places results, preferring CID and clean venue matches."""
    if not candidates:
        return None
    if expected_cid:
        target_cid = str(expected_cid)
        for candidate in candidates:
            if extract_maps_cid(candidate.get("googleMapsUri")) == target_cid:
                return candidate
    venues = [c for c in candidates if not is_non_venue_place(c)]
    pool = venues or candidates
    if not name and not aliases and not category:
        return pool[0]
    expected_types = CATEGORY_TYPES.get((category or "").lower(), set())
    names = [n for n in (name, *aliases) if n]

    def rank(item):
        idx, candidate = item
        display = candidate.get("displayName") or ""
        address = candidate.get("address") or ""
        exact = any(norm(n) == norm(display) for n in names)
        clean = bool(name) and venue_warning(name, display, area, address, aliases) is None
        matched = any(name_matches(n, display) for n in names)
        cat_match = bool(expected_types and set(candidate.get("types") or ()) & expected_types)
        operational = candidate.get("businessStatus") == "OPERATIONAL"
        return (int(exact), int(clean), int(matched), int(cat_match), int(operational), -idx)

    return max(enumerate(pool), key=rank)[1]


def search(key, text, *, name=None, aliases=(), area="", category="", expected_cid=None, page_size=5):
    candidates, err = search_candidates(key, text, page_size=page_size)
    if err:
        return None, err
    chosen = pick_best_candidate(
        candidates, name=name or "", aliases=aliases, area=area,
        category=category, expected_cid=expected_cid,
    )
    return chosen, None


def run_query(key, q, area, map_url=None):
    if looks_like_non_name(q):
        print(f"WARNING: '{q}' looks like hours/phone/address, not a venue name.")
    expected_cid = resolve_short_map_url(map_url)["cid"] if map_url else None
    res, err = search(key, f"{q} {area}".strip(), name=q, area=area, expected_cid=expected_cid)
    if err:
        print(err)
        sys.exit(1)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if expected_cid and extract_maps_cid(res.get("googleMapsUri")) != expected_cid:
        print(f"WARNING: map URL CID {expected_cid} did not match returned place CID {extract_maps_cid(res.get('googleMapsUri'))}")
    warning = venue_warning(q, res["displayName"], area, res["address"])
    if warning:
        print(f"WARNING: {warning}")


def run_workspace(key, ws_id):
    ws = workspace(ws_id)
    locfile = ws / "locations.json"
    if not locfile.is_file():
        print(f"{locfile} not found.")
        sys.exit(1)
    data = json.load(open(locfile))
    filled = flagged = skipped = 0
    for v in data.get("videos", []):
        area = v.get("concept") or ""
        for loc in v.get("locations", []):
            if loc.get("latitude") and loc.get("googleMapsId"):
                continue
            name = loc.get("name") or ""
            if looks_like_non_name(name):
                loc["geocodeWarning"] = "name looks like hours/phone/address; needs a real venue name"
                skipped += 1
                continue
            if looks_unnamed(name):
                loc["geocodeWarning"] = UNNAMED_WARNING
                skipped += 1
                continue
            loc_area = loc.get("area") or area
            map_url = (loc.get("provenance") or {}).get("creatorMapUrl")
            expected_cid = resolve_short_map_url(map_url)["cid"] if map_url else None
            res, err = search(
                key,
                f"{name} {loc_area}".strip(),
                name=name,
                aliases=loc.get("aliases") or (),
                area=loc_area,
                category=loc.get("category") or "",
                expected_cid=expected_cid,
            )
            if err:
                loc["geocodeWarning"] = f"geocode failed: {err}"
                flagged += 1
                continue
            loc["address"] = res["address"]
            loc["latitude"] = res["latitude"]
            loc["longitude"] = res["longitude"]
            loc["googleMapsId"] = res["googleMapsId"]
            loc["googleMapsUri"] = res["googleMapsUri"]
            filled += 1
            warning = venue_warning(name, res["displayName"], loc_area, res["address"], loc.get("aliases") or ())
            if expected_cid and extract_maps_cid(res.get("googleMapsUri")) != expected_cid:
                cid_note = f"creator map URL CID {expected_cid} != returned CID {extract_maps_cid(res.get('googleMapsUri'))}"
                warning = f"{warning}; {cid_note}" if warning else cid_note
            if warning:
                loc["geocodeWarning"] = warning
                flagged += 1
    json.dump(data, open(locfile, "w"), ensure_ascii=False, indent=2)
    print(f"filled {filled}, flagged {flagged}, skipped {skipped} -> {locfile}")
    if flagged or skipped:
        print("Review entries carrying a `geocodeWarning` field.")


def main():
    args = sys.argv[1:]
    key = load_google_api_key()
    if not key:
        print("No Google API key found in application-local.conf.")
        sys.exit(1)
    if "--query" in args:
        q = args[args.index("--query") + 1]
        area = args[args.index("--area") + 1] if "--area" in args else ""
        map_url = args[args.index("--map-url") + 1] if "--map-url" in args else None
        run_query(key, q, area, map_url=map_url)
    elif args:
        run_workspace(key, args[0])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
