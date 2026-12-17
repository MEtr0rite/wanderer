"""Wanderer settings. Store the local library outside the checkout by default."""

import json
import os
import tempfile
from pathlib import Path

CIV = {
    "scots": "苏格兰",
    "english": "英格兰",
    "french": "法兰西",
    "chinese": "中国",
    "hre": "神圣罗马帝国",
    "mongols": "蒙古",
    "rus": "罗斯",
    "abbasid": "阿拔斯",
    "sultanate": "德里苏丹国",
    "ottoman": "奥斯曼",
    "malian": "马里",
    "byzantine": "拜占庭",
    "japanese": "日本",
    "jin": "金",
    "viking": "维京",
}
AGES = ["Ⅰ   黑暗时代", "Ⅱ   封建时代", "Ⅲ   城堡时代", "Ⅳ   帝王时代"]
# Windows v150 age_music_tuning: music min/max and rest min/max, seconds.
TIMES = [[75, 140, 60, 75], [75, 130, 60, 75], [95, 125, 60, 75], [90, 120, 50, 65]]
DATA_DIR = Path(
    os.environ.get(
        "WANDERER_DATA", Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Wanderer"
    )
)
LIBRARY = DATA_DIR / "library.json"


def cardinal(path):
    path = Path(path).expanduser().resolve()
    if (path / "cardinal").is_dir():
        path = path / "cardinal"
    if not (path / "audiohigh" / "SoundbanksInfo.xml").is_file():
        raise FileNotFoundError(f"找不到 Windows 高音质资源目录，请检查游戏路径 {path}")
    return path


def save_library(data):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=DATA_DIR, suffix=".tmp", delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
        )
        tmp.replace(LIBRARY)
    finally:
        tmp.unlink(missing_ok=True)
