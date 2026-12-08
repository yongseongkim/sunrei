"""Shared constants and common/ import bootstrap for AnimePilgrimage scripts."""

import math
import sys
from pathlib import Path

_SCRIPTS_DIR = str(Path(__file__).resolve().parents[1])
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common.admin_api import http_json  # noqa: E402,F401
from common.atomic_io import read_json, write_json_atomic  # noqa: E402,F401
from common.sops import ROOT, load_env  # noqa: E402,F401

ANIME_SITE_BASE = "https://www.animepilgrimage.com/kr/anime"
WS_ROOT = ROOT / ".claude" / "workspace" / "animepilgrimage"

VALID_PLACE_CATEGORIES = frozenset({
    "RESTAURANT",
    "CAFE",
    "BAR",
    "SHOP",
    "STAY",
    "SIGHTSEEING",
    "PARK",
    "TRANSPORT",
    "OTHER",
})

VALID_SOURCE_TYPES = frozenset({
    "YOUTUBE",
    "INSTAGRAM",
    "TV",
    "ANIME",
    "OTHER",
})

# animepilgrimage.com cityId("JP-{slug}-...")의 도도부현 키를 한국어·영어 태그/주소 표기로 통일한다.
JP_PREFECTURES: dict[str, tuple[str, str]] = {
    "hokkaido": ("홋카이도", "Hokkaido"),
    "aomori": ("아오모리현", "Aomori"),
    "iwate": ("이와테현", "Iwate"),
    "miyagi": ("미야기현", "Miyagi"),
    "akita": ("아키타현", "Akita"),
    "yamagata": ("야마가타현", "Yamagata"),
    "fukushima": ("후쿠시마현", "Fukushima"),
    "ibaraki": ("이바라키현", "Ibaraki"),
    "tochigi": ("도치기현", "Tochigi"),
    "gunma": ("군마현", "Gunma"),
    "saitama": ("사이타마현", "Saitama"),
    "chiba": ("치바현", "Chiba"),
    "tokyo": ("도쿄도", "Tokyo"),
    "kanagawa": ("가나가와현", "Kanagawa"),
    "niigata": ("니가타현", "Niigata"),
    "toyama": ("도야마현", "Toyama"),
    "ishikawa": ("이시카와현", "Ishikawa"),
    "fukui": ("후쿠이현", "Fukui"),
    "yamanashi": ("야마나시현", "Yamanashi"),
    "nagano": ("나가노현", "Nagano"),
    "gifu": ("기후현", "Gifu"),
    "shizuoka": ("시즈오카현", "Shizuoka"),
    "aichi": ("아이치현", "Aichi"),
    "mie": ("미에현", "Mie"),
    "shiga": ("시가현", "Shiga"),
    "kyoto": ("교토부", "Kyoto"),
    "osaka": ("오사카부", "Osaka"),
    "hyogo": ("효고현", "Hyogo"),
    "nara": ("나라현", "Nara"),
    "wakayama": ("와카야마현", "Wakayama"),
    "tottori": ("돗토리현", "Tottori"),
    "shimane": ("시마네현", "Shimane"),
    "okayama": ("오카야마현", "Okayama"),
    "hiroshima": ("히로시마현", "Hiroshima"),
    "yamaguchi": ("야마구치현", "Yamaguchi"),
    "tokushima": ("도쿠시마현", "Tokushima"),
    "kagawa": ("카가와현", "Kagawa"),
    "ehime": ("에히메현", "Ehime"),
    "kochi": ("고치현", "Kochi"),
    "fukuoka": ("후쿠오카현", "Fukuoka"),
    "saga": ("사가현", "Saga"),
    "nagasaki": ("나가사키현", "Nagasaki"),
    "kumamoto": ("구마모토현", "Kumamoto"),
    "oita": ("오이타현", "Oita"),
    "miyazaki": ("미야자키현", "Miyazaki"),
    "kagoshima": ("가고시마현", "Kagoshima"),
    "okinawa": ("오키나와현", "Okinawa"),
}


def is_valid_coordinates(lat, lng) -> bool:
    if isinstance(lat, bool) or isinstance(lng, bool):
        return False
    if not isinstance(lat, (int, float)) or not isinstance(lng, (int, float)):
        return False
    if not (math.isfinite(lat) and math.isfinite(lng)):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0


def truncate(value: str, max_len: int) -> str:
    return value if len(value) <= max_len else value[: max_len - 1] + "…"
