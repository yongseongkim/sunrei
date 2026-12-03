"""Shared Google Places matching guards for YouTube and Instagram collectors.

Guards (from experience):
- Never geocode a bare address or hours/phone string (`looks_like_non_name`).
- Never geocode an unnamed placeholder like "상호 미상" (`looks_unnamed`).
- Flag results whose displayName differs from the queried name, adds non-branch/non-area
  words ('옛집' -> '옛집국수'), or whose Korean address lacks the area's 시/구/군.
"""

import re

PLACES = "https://places.googleapis.com/v1/places:searchText"
FIELDS = "places.displayName,places.formattedAddress,places.location,places.id,places.googleMapsUri"
BAD_NAME = re.compile(r"\d{1,2}:\d{2}|\d{2,4}[-–]\d{3,4}[-–]\d{4}|^\s*\d+\s|매일|평일|주말|영업시간|휴무")

# 추출기가 상호를 못 찾으면 이름에 "상호 미상", "(상호 미확인)"처럼 남긴다.
UNNAMED = re.compile(r"상호\s*(?:미상|미확인|불명)|(?:미상|미확인)\s*\)")
UNNAMED_WARNING = "venue name unknown; not searched — find the venue by web research and give its place when approving"
PARENS = re.compile(r"\([^)]*\)")
# 시/구/군만 본다. 도로명 주소에는 동이 잘 들어가지 않아서 동까지 보면 대부분 걸린다.
DISTRICT = re.compile(r"[가-힣]{1,6}(?:시|구|군)(?![가-힣])")
# 건대입구, 부산항구 같은 역·항구 이름도 구로 끝난다.
NOT_DISTRICT_SUFFIXES = ("입구", "출구", "항구")


def looks_like_non_name(name):
    return bool(BAD_NAME.search(name or ""))


def looks_unnamed(name):
    return bool(UNNAMED.search(name or ""))


def norm(s):
    return re.sub(r"[\s\-·]", "", (s or "").lower())


def name_matches(a, b):
    x, y = norm(a), norm(b)
    return bool(x) and bool(y) and (x in y or y in x)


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
    """Return why a Places result may not be the venue the content named, or None.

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
