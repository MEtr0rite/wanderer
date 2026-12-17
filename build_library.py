"""Build the Wanderer exploration index from local Windows SoundBanks."""

import argparse
import collections
import hashlib
import mmap
import re
import struct
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

from settings import CIV, LIBRARY, TIMES, cardinal, save_library


def dump(tool, source, folder, tag):
    """wwiser is an external user-provided tool. Keep all dumps temporary."""
    subprocess.run(
        [sys.executable, "-B", tool, "-d", "xml", "-dn", tag, source],
        check=True,
        cwd=folder,
    )
    return folder / (tag + ".xml")


def field_reader(stack, path):
    """Index wwiser objects without retaining an entire XML object tree in RAM."""
    file = stack.enter_context(path.open("rb"))
    mm = stack.enter_context(mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ))
    idx = {
        int(m[1]): m.start()
        for m in re.finditer(rb'type="sid" name="ulID" value="(\d+)"', mm)
    }
    if not idx:
        raise ValueError("无法读取 wwiser 输出的对象 ID")

    @lru_cache(maxsize=8192)
    def fields(i):
        start = idx[int(i)]
        end = mm.find(b"\n\t\t\t</object>", start)
        if end <= start or end - start > 500000:
            raise ValueError(f"无法读取对象 {i}，请核对 wwiser 版本")
        z = collections.defaultdict(list)
        for k, v in re.findall(rb'name="([^"]+)" value="([^"]*)"', mm[start:end]):
            z[k.decode()].append(v.decode())
        return z

    return fields


def branches(q, group):
    if q["ulGroup"] != [group] or q["uTreeDepth"] != ["1"]:
        raise ValueError(f"不支持的 Switch 结构 {group}")
    return dict(zip(q["key"][1:], q["audioNodeId"], strict=True))


def playlists(xml, events, fields):
    ids = {
        t: {x.get("Name"): x.get("Id") for x in xml.iter(t)}
        for t in ("Event", "StateGroup", "State", "SwitchGroup", "Switch")
    }
    switches = {
        v: k.rsplit("_", 1)[-1]
        for k, v in ids["Switch"].items()
        if k and re.fullmatch("mus_playlist_[0-9]+", k)
    }
    for c in CIV:
        event = events(ids["Event"]["mus_core_event_play_" + c])
        actions = [events(i) for i in event["ulActionID"]]
        (root,) = [q["idExt"][0] for q in actions if q["ulActionType"] == ["1027"]]
        ages = branches(fields(root), ids["StateGroup"]["age_state"])
        for age in "1234":
            key = ids["State"]["age_" + age]
            rows = branches(
                fields(ages[key]), ids["SwitchGroup"]["mus_playlist_switch"]
            )
            for slot, node in rows.items():
                mapping = branches(
                    fields(node), ids["StateGroup"]["mus_loop_end_state"]
                )
                loop = mapping[ids["State"]["mus_loop_state"]]
                end = mapping[ids["State"]["mus_end_state"]]
                yield c, age, switches[slot], int(loop), int(end), int(node)


def build(game, fields, events):
    d = game / "audiohigh"
    xml = ET.parse(d / "SoundbanksInfo.xml")
    if xml.getroot().get("SoundBankVersion") != "150":
        raise ValueError("仅支持 Windows SoundBank v150")
    names = {int(x.get("Id")): x.findtext("ShortName") for x in xml.iter("File")}

    def ms(v):
        return round(float(v) * 48)

    tracks = {}
    segments = {}
    catalog = {}
    aliases = {}

    def segment(s):
        if s in segments:
            return segments[s]
        q = fields(s)
        entry, exit_ = map(ms, (q["fPosition"][0], q["fPosition"][-1]))
        if not (exit_ > entry):
            raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
        item = {"start": entry, "exit": exit_, "end": ms(q["fDuration"][0]), "id": s}
        for t in map(int, q["ulChildID"]):
            v = fields(t)
            m = int(v["sourceID"][0])
            if not (len(set(v["sourceID"])) == 1):
                raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
            name = names[m].lower().split(chr(92))[-1]
            if name.endswith("_exp.wav"):
                role = "exp"
            elif name.endswith(("_rar.wav", "_rare.wav")):
                role = "rare"
            else:
                continue
            if role == "exp" and role in item:
                role = "extra"
            if not (role not in item):
                raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
            tracks[m] = name
            clips = []
            for play, left, right, dur in zip(
                *(
                    v[k]
                    for k in [
                        "fPlayAt",
                        "fBeginTrimOffset",
                        "fEndTrimOffset",
                        "fSrcDuration",
                    ]
                )
            ):
                clips.append([ms(play), ms(left), ms(float(dur) + float(right))])
            item[role] = [m, clips]
        if not ("exp" in item and "rare" in item):
            raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
        segments[s] = item
        return item

    def getids(p):
        return [int(i) for i in fields(p)["SegmentID"] if int(i)]

    for c, a, n, p, e, node in sorted(playlists(xml, events, fields)):
        z = fields(p)
        ids = getids(p)
        ends = getids(e)
        if not (
            z["eRSType"][:3] == ["0", "-1", "2"]
            and z["Loop"][2] == "0"
            and set(z["Weight"]) == {"50000"}
            and z["wAvoidRepeatCount"][2] == "1"
            and z["bIsShuffle"][2] == "0"
        ):
            raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
        if not (z["eSyncType"][0] == "7" and len(ids) > 2):
            raise ValueError("不支持的媒体或播放列表结构，请确认游戏版本及完整性")
        for i in ids + ends:
            segment(i)

        # Group aliases by the actual sequence/pool of Explore and Rare recordings.
        def signature(i):
            return tuple(
                sorted(
                    segments[i][r][0]
                    for r in ("exp", "extra", "rare")
                    if r in segments[i]
                )
            )

        key = (
            c,
            a,
            signature(ids[0]),
            tuple(sorted(signature(i) for i in ids[1:])),
            tuple(map(signature, ends)),
        )
        if key in aliases:
            aliases[key]["slots"].append(n)
            continue
        fade = []
        for j, source in enumerate(z["srcID"]):
            fade.append(
                [
                    int(source),
                    int(z["dstID"][j]),
                    ms(z["transitionTime"][j * 2]),
                    ms(z["iFadeOffset"][j * 2]),
                    int(z["bPlayPostExit"][j]),
                ]
            )
        nx = fields(node)
        for j, dest in enumerate(nx["dstID"]):
            if int(dest) == e and int(nx["srcID"][j]) == p:
                fade.append(
                    [
                        p,
                        e,
                        ms(nx["transitionTime"][j * 2]),
                        ms(nx["iFadeOffset"][j * 2]),
                        int(nx["bPlayPostExit"][j]),
                    ]
                )
        row = {
            "slots": [n],
            "loop": p,
            "outro": e,
            "intro": ids[0],
            "pool": ids[1:],
            "end": ends,
            "fade": fade,
        }
        aliases[key] = row
        catalog.setdefault(c, {}).setdefault(a, []).append(row)
    stream = game / "audio/card_streaming_00.bnk"
    with stream.open("rb") as bank:
        while head := bank.read(8):
            tag, l = struct.unpack("<4sI", head)
            if tag == b"DIDX":
                index = {
                    m: (x, y) for m, x, y in struct.iter_unpack("<III", bank.read(l))
                }
            else:
                if tag == b"DATA":
                    data = bank.tell()
                bank.seek(l, 1)
        embedded = {}
        for m in tracks:
            if not (d / "Media" / f"{m}.wem").is_file():
                x, y = index[m]
                bank.seek(data + x)
                if bank.read(4) != b"RIFF":
                    raise ValueError(f"无效的内嵌音频 {m}")
                embedded[m] = [data + x, y]

    if set(catalog) != set(CIV) or any(set(v) != set("1234") for v in catalog.values()):
        raise ValueError("文明或时代索引不完整")
    return {
        "catalog": catalog,
        "tuning": TIMES,
        "segments": segments,
        "tracks": tracks,
        "embedded": embedded,
        "bank": hashlib.sha256((d / "card_structures_00.bnk").read_bytes()).hexdigest(),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--game", required=True, type=cardinal)
    ap.add_argument("--vgmstream", type=Path, required=True)
    ap.add_argument("--wwiser", type=Path, required=True)
    args = ap.parse_args()
    cli = args.vgmstream.resolve(strict=True)
    tool = args.wwiser.resolve(strict=True)
    if not cli.is_file() or not tool.is_file():
        ap.error("工具路径请指向文件")
    with tempfile.TemporaryDirectory(prefix="wanderer-") as td, ExitStack() as stack:
        high = args.game / "audiohigh"

        def load(tag):
            return field_reader(
                stack, dump(tool, high / f"card_{tag}_00.bnk", Path(td), tag)
            )

        data = build(args.game, load("structures"), load("events"))
    data.update(game=str(args.game), decoder=str(cli))
    save_library(data)
    print(f"曲库就绪 · {len(data['catalog'])} 个文明 · {len(data['tracks'])} 份媒体")
    print(LIBRARY)


if __name__ == "__main__":
    main()
