"""Install pinned upstream tools in Wanderer's per-user data directory."""

import hashlib
import io
import tempfile
import zipfile
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path, PurePosixPath
from urllib.request import Request, urlopen

from settings import DATA_DIR


@dataclass(frozen=True)
class Package:
    name: str
    url: str
    sha256: str
    entry: str
    prefix: str = ""


VGMSTREAM = Package(
    "vgmstream-r2168",
    "https://github.com/vgmstream/vgmstream/releases/download/r2168/vgmstream-win64.zip",
    "692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229",
    "vgmstream-cli.exe",
)
WWISER_COMMIT = "9412b38be555cc16c37e455f8393539de4013548"
WWISER = Package(
    "wwiser-9412b38",
    f"https://codeload.github.com/bnnm/wwiser/zip/{WWISER_COMMIT}",
    "85f8ac37c3bf93f90ebcbc20cb715c646235005983c19e24e84cc4682af92518",
    "wwiser.py",
    f"wwiser-{WWISER_COMMIT}/",
)
LIMIT = 16 * 1024 * 1024


def download(package, report):
    report(f"正在下载 {package.name}…")
    request = Request(package.url, headers={"User-Agent": "Wanderer/1"})
    try:
        with urlopen(request, timeout=30) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("下载地址必须使用 HTTPS。")
            data = response.read(LIMIT + 1)
    except (OSError, HTTPException) as exc:
        raise RuntimeError(
            f"无法下载 {package.name}，请检查与 GitHub 的连接。"
        ) from exc
    if hashlib.sha256(data).hexdigest() != package.sha256:
        raise ValueError(f"{package.name} 的 SHA-256 校验失败，已停止安装。")
    return data


def unpack(data, package, folder):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename
            rel = PurePosixPath(name.removeprefix(package.prefix))
            if (
                not name.startswith(package.prefix)
                or rel.is_absolute()
                or ".." in rel.parts
                or "\\" in name
                or ":" in name
            ):
                raise ValueError("压缩包路径无效。")
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(archive.read(info))
    if not (folder / package.entry).is_file():
        raise ValueError(f"{package.name} 缺少入口文件。")


def matches(folder, expected):
    if not folder.is_dir() or folder.is_symlink():
        return False
    files = {p.relative_to(expected) for p in expected.rglob("*") if p.is_file()}
    installed = set()
    for path in folder.rglob("*"):
        if path.is_symlink():
            return False
        if path.is_file():
            installed.add(path.relative_to(folder))
    return installed == files and all(
        (folder / name).stat().st_size == (expected / name).stat().st_size
        and (folder / name).read_bytes() == (expected / name).read_bytes()
        for name in files
    )


def install(package, root, report):
    root.mkdir(parents=True, exist_ok=True)
    target = root / package.name
    cache = root / (package.name + ".zip")
    report(f"正在核对 {package.name}…")
    data = b""
    if cache.is_file() and cache.stat().st_size <= LIMIT:
        data = cache.read_bytes()
    cached = hashlib.sha256(data).hexdigest() == package.sha256
    if not cached:
        data = download(package, report)

    # Only verified bytes reach the ZIP reader. Publish a complete directory.
    with tempfile.TemporaryDirectory(dir=root, prefix=".stage-") as tmp:
        stage = Path(tmp) / "files"
        unpack(data, package, stage)
        if not cached:
            saved = Path(tmp) / "package.zip"
            saved.write_bytes(data)
            saved.replace(cache)
        if not matches(target, stage):
            if target.exists():
                # Keep modified files, including any user additions.
                backup = Path(tempfile.mkdtemp(dir=root, prefix=".backup-"))
                target.rename(backup / package.name)
            stage.rename(target)
    return (target / package.entry).resolve()


def ensure_tools(report, root=None):
    if root is None:
        root = DATA_DIR / "tools"
    return tuple(install(pkg, root, report) for pkg in (VGMSTREAM, WWISER))
