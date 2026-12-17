"""First-run setup with managed tools and an optional offline mode."""

import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from settings import LIBRARY, cardinal
from tool_setup import ensure_tools


def build(game, manual, report):
    LIBRARY.parent.mkdir(parents=True, exist_ok=True)
    with (LIBRARY.parent / "build.log").open("w", encoding="utf8") as log:
        try:
            decoder, tool = manual if manual else ensure_tools(report)
            report("正在解析游戏音乐，建库完成后将自动打开播放器…")
            subprocess.run(
                [
                    str(Path(sys.executable).with_name("python.exe")),
                    "-B",
                    "-X",
                    "utf8",
                    Path(__file__).with_name("build_library.py"),
                    "--game",
                    game,
                    "--wwiser",
                    tool,
                    "--vgmstream",
                    decoder,
                ],
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError("解析失败，请检查游戏版本和工具。") from exc
        except Exception:
            traceback.print_exc(file=log)
            raise


def setup():
    window = tk.Tk()
    window.title("Wanderer · 漫游 · 建立本地曲库")
    window.resizable(False, False)
    pane = ttk.Frame(window, padding=18)
    pane.grid()
    ttk.Label(
        pane,
        text="选择《帝国时代 IV》安装目录",
        font=("Microsoft YaHei UI", 12, "bold"),
    ).grid(row=0, columnspan=3, sticky="w", pady=(0, 12))
    values = []
    buttons = []
    manual = tk.BooleanVar(value=False)
    fields = []
    events = queue.SimpleQueue()

    def browse(index):
        if index == 0:
            p = filedialog.askdirectory(
                parent=window, title="选择 Age of Empires IV 或 cardinal 目录"
            )
        else:
            pattern = "vgmstream-cli.exe" if index == 1 else "wwiser.py wwiser.pyz"
            p = filedialog.askopenfilename(
                parent=window, title="选择本机信任的工具", filetypes=[("Tool", pattern)]
            )
        if p:
            values[index].set(p)

    for i, label in enumerate(["游戏目录", "vgmstream-cli.exe", "wwiser.py / .pyz"]):
        values.append(tk.StringVar())
        row = 1 if i == 0 else i + 2
        caption = ttk.Label(pane, text=label)
        caption.grid(row=row, column=0, sticky="w")
        entry = ttk.Entry(pane, textvariable=values[i], width=44)
        entry.grid(row=row, column=1, padx=9, pady=6)
        b = ttk.Button(pane, text="浏览", command=lambda n=i: browse(n))
        b.grid(row=row, column=2)
        buttons.extend([entry, b])
        if i:
            fields.extend([caption, entry, b])

    status = tk.StringVar()

    def mode():
        for widget in fields:
            if manual.get():
                widget.grid()
            else:
                widget.grid_remove()
        status.set(
            "手动模式不会下载工具。请选择可信的解码器和 wwiser 脚本。"
            if manual.get()
            else "首次建库将从 GitHub 下载并校验 vgmstream 和 wwiser（约 5 MB）。"
        )

    switch = ttk.Checkbutton(
        pane, text="手动指定工具（离线）", variable=manual, command=mode
    )
    switch.grid(row=2, columnspan=3, sticky="w", pady=(4, 0))
    buttons.append(switch)
    mode()
    ttk.Label(pane, textvariable=status).grid(row=5, columnspan=3, sticky="w", pady=10)
    success = False
    busy = False

    def run(game, paths):
        try:
            build(game, paths, lambda msg: events.put(("progress", msg)))
        # Every worker failure must re-enable the Tk controls on the main thread.
        except Exception as exc:  # noqa: BLE001
            events.put(("error", str(exc)))
        else:
            events.put(("done", ""))

    def wait():
        nonlocal success, busy
        while True:
            try:
                kind, msg = events.get_nowait()
            except queue.Empty:
                window.after(100, wait)
                return
            if kind != "progress":
                break
            status.set(msg)
        bar.stop()
        busy = False
        if kind == "done":
            success = True
            window.destroy()
            return
        for widget in buttons:
            widget.configure(state="normal")
        status.set("建库未完成。可以重试，或手动指定工具。")
        messagebox.showerror(
            "建库未完成",
            f"{msg}\n\n可重试或手动指定工具。\n日志位置 {LIBRARY.parent / 'build.log'}",
            parent=window,
        )

    def start():
        nonlocal busy
        try:
            path = values[0].get().strip().strip('"')
            if not path:
                raise ValueError("请选择游戏安装目录或其下的 cardinal 文件夹。")
            game = cardinal(path)
            paths = None
            if manual.get():
                paths = tuple(
                    Path(v.get().strip().strip('"')).resolve() for v in values[1:]
                )
                if not all(p.is_file() for p in paths):
                    raise ValueError("请选择解码器和 wwiser 脚本。")
        except (OSError, ValueError) as exc:
            messagebox.showerror("配置失败", str(exc), parent=window)
            return
        for widget in buttons:
            widget.configure(state="disabled")
        busy = True
        status.set("正在准备本地曲库…")
        bar.start()
        threading.Thread(target=run, args=(game, paths), daemon=True).start()
        wait()

    bar = ttk.Progressbar(pane, mode="indeterminate")
    bar.grid(row=6, column=0, columnspan=2, sticky="we", padx=(0, 10))
    b = ttk.Button(pane, text="建立曲库", command=start)
    b.grid(row=6, column=2)
    buttons.append(b)
    window.protocol(
        "WM_DELETE_WINDOW", lambda: window.bell() if busy else window.destroy()
    )
    window.mainloop()
    return success
