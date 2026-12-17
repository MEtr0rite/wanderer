"""Wanderer · 漫游 | Local Windows player for Age of Empires IV. See README.md."""

from __future__ import annotations

import hashlib
import io
import json
import queue
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf

from settings import AGES, CIV, LIBRARY

SR = 48000
LIB = {}
SEG = {}


def load_library():
    global CLI, GAME, LIB, SEG
    LIB = json.loads(LIBRARY.read_text("utf8"))
    GAME = Path(LIB["game"])
    CLI = Path(LIB["decoder"])
    SEG = {int(k): v for k, v in LIB["segments"].items()}
    validate()


def validate():
    if not CLI.exists():
        raise FileNotFoundError(CLI)
    bank = GAME / "audiohigh/card_structures_00.bnk"
    if hashlib.sha256(bank.read_bytes()).hexdigest() != LIB["bank"]:
        raise ValueError("游戏的 SoundBank 已变化，请重新核对索引。")


def decode(mid):
    """Obtain one original stereo source. No persistent copies of the music."""
    embedded = LIB["embedded"].get(str(mid))

    def read(path):
        result = subprocess.run(
            [CLI, "-i", "-p", path],
            check=False,
            capture_output=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=25,
        )
        if result.returncode or not result.stdout.startswith(b"RIFF"):
            raise RuntimeError(f"无法解码 {mid}.wem，检查游戏文件和 vgmstream")
        x, rate = sf.read(io.BytesIO(result.stdout), dtype="float32", always_2d=True)
        if rate != SR or x.shape[1] != 2 or not len(x):
            raise ValueError(f"音频格式不符 {mid}")
        return x

    if not embedded:
        return read(GAME / "audiohigh/Media" / f"{mid}.wem")
    with tempfile.TemporaryDirectory(prefix="wanderer-") as td:
        path = Path(td) / f"{mid}.wem"
        with (GAME / "audio/card_streaming_00.bnk").open("rb") as bank:
            bank.seek(embedded[0])
            path.write_bytes(bank.read(embedded[1]))
        return read(path)


def layer(meta, key):
    mid, clips = meta[key]
    x = decode(mid)
    y = np.zeros((meta["end"], 2), np.float32)
    for offset, trim, last in clips:
        # fPlayAt is measured from the start of the untrimmed clip.
        dst = max(0, offset + trim)
        start = dst - offset
        n = min(last - start, len(y) - dst)
        if n <= 0:
            continue
        if start + n <= len(x):
            y[dst : dst + n] += x[start : start + n]
        else:
            y[dst : dst + n] += x[np.arange(start, start + n) % len(x)]
    return y[meta["start"] :]


@dataclass
class Piece:
    label: str
    slots: str
    exp: np.ndarray
    rare: np.ndarray
    frames: int
    rest: int = 0


def sequence(civ, age, rng):
    """One draw per passage. Slots sharing recordings have a single vote."""
    choices = LIB["catalog"][civ][str(age)]
    slo, shi = LIB["tuning"][age - 1][-2:]
    while True:
        row = rng.choice(choices)
        count = rng.randint(3, 5)
        intro = row["intro"]
        yield row, intro, "序曲", 0
        prev = None
        for number in range(1, count + 1):
            pool = [s for s in row["pool"] if SEG[s]["exp"][0] != prev]
            sid = rng.choice(pool)
            prev = SEG[sid]["exp"][0]
            name = LIB["tracks"][str(prev)]
            label = re.search(r"_seg_([^_]+)", name)
            yield (
                (dict(row, closing=True) if number == count else row),
                sid,
                "乐段 " + (label[1].upper() if label else str(sid)),
                0,
            )
        for j, sid in enumerate(row["end"]):
            rest = round(rng.uniform(slo, shi) * SR) if j + 1 == len(row["end"]) else 0
            yield row, sid, "尾声", rest


def render(row, sid, label, rest):
    m = SEG[sid]
    exp = layer(m, "exp")
    if "extra" in m:
        exp += layer(m, "extra")
    rare = layer(m, "rare")
    length = m["exit"] - m["start"]
    exp_rms = np.sqrt(np.mean(exp[::8] ** 2))
    rare_rms = np.sqrt(np.mean(rare[::8] ** 2))
    # At the slider's midpoint Rare is about 15 dB below Explore.
    rare *= min(0.7, float(exp_rms / max(rare_rms, 0.0001)) * 0.18)
    # A playlist handoff to an outro has its own source-side transition rule.
    if label != "尾声":
        duration = offset = 0
        post = True
        for src, dst, dur, off, allow in row["fade"]:
            if (src in (-1, sid) and dst == -1) or (
                row.get("closing") and src == row["loop"] and dst == row["outro"]
            ):
                duration, offset, post = dur, off, allow
        if duration:
            end = min(len(exp), length + offset if post else length)
            start = max(0, end - duration)
            fade = np.linspace(1, 0, end - start, dtype="float32")[:, None]
            for x in (exp, rare):
                x[start:end] *= fade
                x[end:] = 0
    for x in (exp, rare):
        x[:96] *= np.linspace(0, 1, 96)[:, None]
        x[-240:] *= np.linspace(1, 0, 240)[:, None]
    return Piece(label, " / ".join(row["slots"]), exp, rare, length, rest)


class Round:
    def __init__(self, civ, age, rng):
        self.civ, self.age = civ, age
        self.specs = sequence(civ, age, rng)
        self.pipe = queue.Queue(maxsize=2)
        self.complete = False
        self.following = None

    def successor(self, flags, rng):
        civ, age = self.civ, self.age
        catalog = LIB["catalog"]
        if flags[0]:
            civ = rng.choice([c for c in catalog if c != civ] or [civ])
        if flags[1]:
            age = rng.choice([int(a) for a in catalog[civ] if int(a) != age] or [age])
        return Round(civ, age, rng)


@dataclass
class Playback:
    serial: int
    current: Round


class Engine:
    def __init__(self):
        self.volume = 0.56
        self.accent = 1.0
        self.rests = False
        self.shuffle = (False, False)
        self.between_rounds = False
        self.paused = True
        self.stream = None
        self.message = ""
        self.view = None
        self.serial = 0
        self.job = None
        self.current = None
        self.position = 0
        self.wait = 0
        self.rest_total = 0
        self.active_serial = None
        self.old = None
        self.old_pos = 0
        self.level = 0.0
        self.last_accent = self.accent
        self.done = threading.Event()
        self.wakeup = threading.Event()
        self.thread = threading.Thread(target=self.produce, daemon=True)
        self.thread.start()

    def choose(self, civ, age):
        self.serial += 1
        self.message = ""
        self.job = Playback(self.serial, Round(civ, age, random.Random()))
        self.wakeup.set()

    def produce(self):
        while not self.done.is_set():
            self.wakeup.wait()
            self.wakeup.clear()
            if self.done.is_set():
                return
            req = self.job
            rng = random.Random()
            try:
                validate()
                while req is self.job and not self.done.is_set():
                    active = req.current
                    if active.complete:
                        # Keep one tentative intro separate from the audible queue.
                        # Options may still change during the outro or silence.
                        flags = self.shuffle
                        if active.following is None or active.following[0] != flags:
                            upcoming = active.successor(flags, rng)
                            intro = render(*next(upcoming.specs))
                            if req.current is active and flags == self.shuffle:
                                upcoming.pipe.put_nowait(intro)
                                active.following = (flags, upcoming)
                            continue
                    elif not active.pipe.full():
                        item = render(*next(active.specs))
                        active.pipe.put_nowait(item)
                        active.complete = bool(item.rest)
                        continue
                    self.done.wait(0.04)
            except (
                OSError,
                ValueError,
                KeyError,
                RuntimeError,
                IndexError,
                subprocess.SubprocessError,
                sd.PortAudioError,
            ) as exc:
                if req is self.job:
                    self.message = str(exc)
                    traceback.print_exc()

    def start(self):
        if self.stream is None or not self.stream.active:
            if self.stream:
                self.stream.close()
            self.stream = sd.OutputStream(
                samplerate=SR,
                channels=2,
                dtype="float32",
                blocksize=1024,
                latency="high",
                callback=self.callback,
            )
            self.stream.start()
        self.paused = False

    def callback(self, out, n, t, status):
        out.fill(0)
        req = self.job
        if req is None:
            return
        serial = req.serial
        if self.active_serial != serial:
            if self.level > 0 and self.current is not None:
                # Smoothly release the old selection before switching sources.
                p = self.current
                size = min(n, len(p.exp) - self.position)
                if size > 0:
                    sl = slice(self.position, self.position + size)
                    out[:size] = (p.exp[sl] + self.accent * p.rare[sl]) * np.linspace(
                        self.level, 0, size, dtype="float32"
                    )[:, None]
                    np.clip(out, -0.99, 0.99, out=out)
            self.current = self.old = self.view = None
            self.wait = self.position = 0
            self.between_rounds = False
            self.active_serial = serial
            self.level = 0.0
            return
        if self.paused and self.level == 0:
            return
        target = 0.0 if self.paused else self.volume
        accent = self.accent
        written = 0
        while written < n:
            if self.wait and not self.rests:
                self.wait = 0
            if self.wait:
                count = min(n - written, self.wait)
                self.wait -= count
                written += count
                self.view = (
                    serial,
                    "留白",
                    "",
                    self.rest_total - self.wait,
                    self.rest_total,
                    req.current.civ,
                    req.current.age,
                )
                continue
            if self.current is None:
                if self.between_rounds:
                    following = req.current.following
                    if following is None or following[0] != self.shuffle:
                        break
                    req.current = following[1]
                    self.between_rounds = False
                try:
                    self.current = req.current.pipe.get_nowait()
                except queue.Empty:
                    break
                self.position = 0
            p = self.current
            length = len(p.exp) if p.rest else p.frames
            count = min(length - self.position, n - written)
            sl = slice(self.position, self.position + count)
            v = out[written : written + count]
            v[:] = p.exp[sl] + p.rare[sl] * self.last_accent
            if self.old is not None:
                end = min(self.old_pos + count, len(self.old.exp))
                src = slice(self.old_pos, end)
                v[: end - self.old_pos] += (
                    self.old.exp[src] + self.old.rare[src] * self.last_accent
                )
                self.old_pos = end
                if end >= len(self.old.exp):
                    self.old = None
            self.position += count
            written += count
            self.view = (
                serial,
                p.label,
                p.slots,
                self.position,
                length,
                req.current.civ,
                req.current.age,
            )
            if self.position == length:
                if p.rest:
                    self.between_rounds = True
                    if self.rests:
                        self.rest_total = self.wait = p.rest
                    self.old = None
                else:
                    self.old = p
                    self.old_pos = length
                self.current = None
        self.last_accent += 0.12 * (accent - self.last_accent)
        if self.level == target:
            out *= target
        else:
            out *= np.linspace(self.level, target, n, dtype="float32")[:, None]
        self.level = target
        # Smooth knee, stereo-linked, including overlapping tails.
        pk = np.max(np.abs(out), axis=1)
        hot = pk > 0.80
        if hot.any():
            out[hot] *= ((0.8 + 0.19 * np.tanh((pk[hot] - 0.8) / 0.19)) / pk[hot])[
                :, None
            ]

    def close(self):
        self.done.set()
        self.wakeup.set()
        if self.stream:
            self.stream.stop()
            self.stream.close()
        self.thread.join(timeout=2.5)


def launch(test=False):
    import ctypes
    import tkinter as tk
    from tkinter import messagebox, ttk

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        ctypes.windll.user32.SetProcessDPIAware()
    win = tk.Tk()
    if test:
        win.withdraw()
    win.title("Wanderer · 漫游 · 帝国时代 IV")
    win.resizable(False, False)
    bg = "#101f26"
    sand = "#f1ca87"
    white = "#f2efe7"
    muted = "#abc1bf"
    sea = "#20363e"
    win.configure(bg=bg)
    sc = max(1, win.winfo_fpixels("1i") / 96)

    def px(v):
        return round(v * sc)

    def font(n, bold=False):
        return ("Microsoft YaHei UI", -px(n), "bold" if bold else "normal")

    win.option_add("*TCombobox*Listbox.font", font(14))
    win.option_add("*TCombobox*Listbox.background", sea)
    win.option_add("*TCombobox*Listbox.foreground", white)
    style = ttk.Style(win)
    style.theme_use("clam")
    style.configure(
        "TCombobox",
        fieldbackground=sea,
        background=sea,
        arrowcolor=sand,
        bordercolor=sea,
        lightcolor=sea,
        darkcolor=sea,
        foreground=white,
        padding=px(6),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", sea)],
        selectbackground=[("readonly", sea)],
        selectforeground=[("readonly", white)],
        foreground=[("readonly", white)],
    )
    canvas = tk.Canvas(win, width=px(418), height=px(384), highlightthickness=0, bg=bg)
    canvas.pack()

    def text(x, y, s, n=13, color=white, anchor="w", bold=False):
        return canvas.create_text(
            px(x), px(y), text=s, font=font(n, bold), fill=color, anchor=anchor
        )

    def poly(points, color):
        canvas.create_polygon(*[px(x) for x in points], fill=color)

    # Dusk skyline, drawn locally without any image files.
    canvas.create_rectangle(0, 0, px(420), px(118), fill="#203842", outline="")
    for x, y in [
        (259, 22),
        (277, 40),
        (382, 35),
        (186, 63),
        (320, 17),
        (227, 48),
        (167, 23),
        (353, 24),
    ]:
        canvas.create_oval(
            px(x), px(y), px(x + 1.5), px(y + 1.5), fill=sand, outline=""
        )
    canvas.create_oval(px(308), px(30), px(353), px(75), fill=sand, outline="")
    poly(
        [
            0,
            89,
            70,
            79,
            103,
            87,
            194,
            57,
            228,
            71,
            287,
            43,
            323,
            66,
            380,
            47,
            420,
            60,
            420,
            122,
            0,
            122,
        ],
        "#3b5960",
    )
    poly(
        [0, 94, 80, 99, 152, 78, 201, 94, 291, 66, 333, 82, 420, 55, 420, 122, 0, 122],
        "#27444a",
    )
    poly(
        [
            0,
            105,
            60,
            96,
            147,
            108,
            240,
            89,
            295,
            98,
            366,
            74,
            420,
            82,
            420,
            128,
            0,
            128,
        ],
        bg,
    )
    for x, y, w in [(338, 63, 10), (350, 54, 13), (365, 66, 9)]:
        poly([x, y, x + w / 2, y - 12, x + w, y, x + w, 87, x, 87], bg)
        canvas.create_line(
            px(x + 4), px(y + 4), px(x + 4), px(y + 8), fill=sand, width=px(1)
        )
    text(23, 24, "Wanderer   /   漫 游", 12, sand, bold=True)
    title = text(22, 61, "苏格兰", 26, white, bold=True)
    text(23, 133, "文明", 12, muted)
    text(219, 133, "时代", 12, muted)
    e = Engine()

    def combo(x, values, index):
        obj = ttk.Combobox(
            win, state="readonly", values=values, font=font(14), height=15
        )
        obj.current(index)
        canvas.create_window(
            px(x), px(148), anchor="nw", width=px(176), height=px(36), window=obj
        )
        return obj

    civ = combo(23, list(CIV.values()), 0)
    age = combo(219, AGES, 3)
    primary = text(23, 211, "", 16, white, bold=True)
    detail = text(394, 211, "", 12, muted, "e")
    canvas.create_line(px(23), px(235), px(395), px(235), fill="#38515a", width=px(3))
    progress = canvas.create_line(
        px(23), px(235), px(23), px(235), fill=sand, width=px(3)
    )
    button = tk.Button(
        win,
        text="▶   播放",
        font=font(16, True),
        fg=bg,
        bg=sand,
        relief="flat",
        activebackground="#ffe0a9",
        activeforeground=bg,
        cursor="hand2",
        bd=0,
    )
    canvas.create_window(
        px(23), px(257), window=button, width=px(112), height=px(67), anchor="nw"
    )

    def slider(y, label, value, fn):
        text(155, y, label, 12, muted)
        number = text(395, y, str(value) + "%", 12, white, "e")

        def change(val):
            fn(int(val))
            canvas.itemconfigure(number, text=str(val) + "%")

        obj = tk.Scale(
            win,
            from_=0,
            to=100,
            orient="horizontal",
            showvalue=0,
            bg=bg,
            fg=white,
            troughcolor="#405962",
            activebackground=sand,
            bd=0,
            highlightthickness=0,
            sliderrelief="flat",
            sliderlength=px(14),
            width=px(12),
            command=change,
        )
        obj.configure(bg="#87b7af", borderwidth=0, sliderrelief="flat")
        obj.set(value)
        canvas.create_window(px(285), px(y), width=px(135), height=px(12), window=obj)
        return obj

    volume = slider(273, "音量", 56, lambda x: setattr(e, "volume", x / 100))
    slider(308, "Rare 点缀", 50, lambda x: setattr(e, "accent", x / 50))
    rest, shuffle_civ, shuffle_age = [tk.BooleanVar(value=False) for _ in range(3)]

    def options():
        e.shuffle = (shuffle_civ.get(), shuffle_age.get())
        e.rests = rest.get()

    toggles = []
    for x, label, var in (
        (21, "时代留白", rest),
        (121, "随机文明", shuffle_civ),
        (221, "随机时代", shuffle_age),
    ):
        toggle = tk.Checkbutton(
            win,
            text=label,
            variable=var,
            command=options,
            bg=bg,
            fg=muted,
            activebackground=bg,
            activeforeground=sand,
            selectcolor=sea,
            font=font(12),
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        canvas.create_window(px(x), px(354), window=toggle, anchor="w")
        toggles.append(toggle)
    foot = text(395, 354, "", 12, muted, "e")

    def show_selection(c, a):
        civ.current(list(CIV).index(c))
        age.current(a - 1)
        canvas.itemconfigure(title, text=CIV[c])
        canvas.itemconfigure(foot, text=f"{len(LIB['catalog'][c][str(a)])} 套配器")

    def selection(event=None):
        c = list(CIV)[civ.current()]
        a = age.current() + 1
        show_selection(c, a)
        if e.job:
            e.choose(c, a)
        return c, a

    for w in (civ, age):
        w.bind("<<ComboboxSelected>>", selection)
    selection()

    def play(event=None):
        if e.message or e.job is None:
            c = list(CIV)[civ.current()]
            e.choose(c, age.current() + 1)
            e.paused = True
        if e.paused:
            try:
                e.start()
            except (
                OSError,
                ValueError,
                KeyError,
                RuntimeError,
                IndexError,
                subprocess.SubprocessError,
                sd.PortAudioError,
            ) as exc:
                messagebox.showerror("无法启动音频设备", str(exc), parent=win)
                return "break"
        else:
            e.paused = True
        return "break"

    button.configure(command=play)
    win.bind(
        "<space>", lambda ev: play() if ev.widget not in (button, *toggles) else None
    )

    def stamp(t):
        m, s = divmod(int(t / SR), 60)
        return f"{m:02d}:{s:02d}"

    seen = ""

    def update():
        nonlocal seen
        view = e.view
        fraction = 0.0
        if e.message:
            left = "读取失败"
            right = "点击播放重试"
            if seen != e.message:
                seen = e.message
                if not test:
                    messagebox.showerror("读取失败", e.message, parent=win)
        elif e.job is None:
            left = "探索  +  Rare"
            right = "空格键播放"
        elif view is None or view[0] != e.serial:
            left = "准备就绪" if e.paused else "正在准备音乐…"
            right = ""
        else:
            _, label, slots, pos, total, c, a = view
            if civ.get() != CIV[c] or age.current() != a - 1:
                show_selection(c, a)
            fraction = pos / max(total, 1)
            left = label + ("   ·   列表 " + slots if slots else "")
            right = stamp(pos) + "  /  " + stamp(total)
        canvas.itemconfigure(primary, text=left)
        canvas.itemconfigure(detail, text=right)
        canvas.coords(progress, px(23), px(235), px(23 + 372 * fraction), px(235))
        button.configure(
            text=(
                "▶   重试"
                if e.message
                else "▶   继续"
                if e.job and e.paused
                else "▶   播放"
                if e.paused
                else "Ⅱ   暂停"
            )
        )
        win.after(150, update)

    def close():
        e.close()
        win.destroy()

    win.protocol("WM_DELETE_WINDOW", close)
    update()
    if test:
        win.update()
        assert civ.get() == "苏格兰" and age.current() == 3
        for toggle in toggles:
            toggle.invoke()
        assert e.rests and e.shuffle == (True, True)
        for toggle in toggles:
            toggle.invoke()
        assert not e.rests and e.shuffle == (False, False)
        # Exercise Windows audio at zero application gain.
        e.volume = 0
        volume.set(0)
        win.update()
        play()

        def check(cond):
            if not cond:
                raise RuntimeError(e.message or "播放测试失败")

        def wait_audio():
            deadline = time.monotonic() + 7
            while time.monotonic() < deadline:
                win.update()
                if e.view and e.view[0] == e.serial and e.view[3] > 4096:
                    return
                time.sleep(0.04)
            check(False)

        try:
            wait_audio()
            play()
            time.sleep(0.25)
            v = e.view
            time.sleep(0.2)
            check(v == e.view)
            play()
            time.sleep(0.35)
            check(e.view[3] > v[3])
            civ.current(9)
            age.current(1)
            selection()
            wait_audio()
            print("PASS: GUI, audio callback, pause/resume and change", e.view)
        finally:
            close()
    else:
        win.mainloop()


def main():
    if "--test" in sys.argv:
        load_library()
        launch(True)
        return
    if "--setup" in sys.argv or not LIBRARY.exists():
        from configure import setup

        if not setup():
            return
    try:
        load_library()
    except (OSError, ValueError, KeyError) as exc:
        from tkinter import messagebox

        if not messagebox.askyesno(
            "Wanderer · 漫游", f"无法加载曲库。\n{exc}\n\n现在重新配置吗？"
        ):
            return
        from configure import setup

        if not setup():
            return
        load_library()
    launch()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if sys.stderr is not None:
            raise
        from tkinter import messagebox

        messagebox.showerror("Wanderer · 漫游", traceback.format_exc())
