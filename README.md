# Wanderer · 漫游

一个在 Windows 上播放《帝国时代 IV》探索音乐的本地 Python 播放器。选一个文明和时代，让音乐一直演奏下去。可以独听 Explore，也可以用 Rare 给旋律添一点鼓点和号角。

支持 15 个文明和 4 个时代。程序按需解码玩家自己电脑上的 Steam 游戏文件，使用 48 kHz 立体声输出。仓库不附带游戏音乐、SoundBank、生成的索引或第三方二进制文件。

## 快速开始

1. 准备好 Windows x64、Steam 版《帝国时代 IV》，以及 [Python 3.11](https://www.python.org/downloads/windows/)（含 Tk 和 Python Launcher）或 [uv](https://github.com/astral-sh/uv)。
2. [下载 Wanderer 源码包](https://github.com/MEtr0rite/wanderer/archive/refs/heads/main.zip)，解压到可写文件夹，双击 `install.cmd`。它优先使用 uv，否则调用 `py -3.11`，在本目录建立虚拟环境、安装依赖并启动。首次安装需要联网。
3. **只需选择游戏安装目录**（`Age of Empires IV` 或其下的 `cardinal`），点击「建立曲库」。Wanderer 会从 GitHub 自动下载并校验 vgmstream 和 wwiser，然后读取本机游戏文件。两个工具合计下载约 5 MB，请预留约 500 MB 临时磁盘空间。
4. 建库完成后自动进入播放器。后续双击 `start.cmd` 即可打开，日常播放不需要联网或启动游戏。已有可用曲库的用户无需重新配置。

### 自动配置和离线模式

自动配置使用固定版本。解压前会核对 SHA-256，校验失败时停止安装。工具及压缩包默认保存在 `%LOCALAPPDATA%\Wanderer\tools`。重新建库会优先使用校验通过的缓存。已安装文件如与缓存不同，旧目录会备份到 `tools` 下的 `.backup-*` 文件夹。

若无法访问 GitHub，或希望使用已有工具，勾选「手动指定工具（离线）」。此模式跳过工具下载，需要已经安装好 Python 依赖。请只选择来源可信的文件。

- [vgmstream r2168](https://github.com/vgmstream/vgmstream/releases/tag/r2168) 使用 Windows x64 版 `vgmstream-win64.zip`。完整解压后选择 `vgmstream-cli.exe`，保留同目录下的 DLL。
- [wwiser 源码](https://github.com/bnnm/wwiser/tree/9412b38be555cc16c37e455f8393539de4013548) 选择完整源码目录中的 `wwiser.py`，也可以指定兼容的 `wwiser.pyz`。

## 控制

| 操作 | 效果 |
| --- | --- |
| 选择文明、时代 | 从新组合的序曲开始，暂停时保持暂停 |
| 播放按钮或空格 | 播放、暂停、原位继续 |
| 音量 | 只调节本程序输出 |
| Rare 点缀 | 0% 独听 Explore，默认 50% 时 Rare 的目标均方根电平约低 15 dB，并限制最大增益 |
| 时代留白 | 默认关闭。开启后会在尾声后等待，帝王时代约 50–65 秒，其他时代约 60–75 秒。取消勾选可跳过剩余等待 |
| 随机文明 | 下一轮从当前文明以外的文明中等概率选择，默认关闭 |
| 随机时代 | 下一轮从当前时代以外的时代中等概率选择，默认关闭 |

## 选曲规则

第一轮从你选定的文明和时代开始。两个随机选项可以单独勾选，也可以同时勾选。只勾一项时，另一项保持不变。同时勾选时，文明和时代都会变化。尾声结束后，播放器在下一轮序曲开始时更新下拉框和标题。开启「时代留白」后，倒计时结束才切换。留白期间仍可更改随机选项。

每轮先对不同的配器组合等概率抽签。共用同一套 Explore 和 Rare 素材的槽位合并计算。例如苏格兰帝王时代的 1 和 4 归为一套，与 2、3 各有三分之一概率。不同轮可以抽到相同配器。

每轮随机播放 3、4 或 5 个主乐段，三种长度各占三分之一。先播一次序曲，再在同一套配器内逐段随机选曲，避免连续重复同一 Explore 音轨。最后一个主乐段到达退出点后接尾声，再按「时代留白」开关决定是否等待。序曲和尾声不计入主乐段数。

Wanderer 参考了 Windows 版游戏的 SoundBank（格式版本 150），按乐段标记对齐分轨，并参考游戏中的留白时长和淡变规则。每轮的配器抽签、主乐段数量和 Rare 电平由播放器设定。播放器没有加载 Wwise SDK，也没有模拟完整的对局状态机。本项目与游戏发行方无关联。

## 本地数据与隐私

默认数据目录为 `%LOCALAPPDATA%\Wanderer`。可在启动前设置环境变量 `WANDERER_DATA`，建议使用项目目录之外的绝对路径。从旧版升级后，若出现建库窗口，请重新选择路径并建库。旧目录中的文件会保留。

- `library.json` 保存游戏资源目录和解码器的绝对路径。通过界面建库时生成的 `build.log` 及错误截图也可能含有 Windows 用户名和本机路径。
- 报告问题时，请只摘录必要的错误信息，隐去用户名、设备名和路径。请勿上传完整索引、日志或游戏文件。
- 播放器只读游戏目录。建库时的 wwiser 中间文件和播放时临时提取的内嵌 WEM 会在正常处理结束后清理。

## 配置与排错

游戏更新、移动游戏或解码器后，在项目目录中运行以下 PowerShell 命令重新配置。

```powershell
.\.venv\Scripts\python.exe player.py --setup
```

- 建库失败时请先检查 `build.log`、SoundBank 版本及 wwiser 路径。已验证的组合为 Windows 版 SoundBank v150、wwiser 源码 `9412b38` 和 vgmstream `r2168`。新版本若改变对象结构，可能需要更新解析器。
- 没有声音时检查 Windows 默认设备、音量、暂停状态和留白倒计时。换设备后请重启播放器。

若要从命令行安装并查看建库参数，可在项目目录中运行以下命令。

```powershell
.\install.cmd --no-launch
.\.venv\Scripts\python.exe build_library.py --help
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe player.py --test
```

第一条使用合成数据，不依赖游戏。第二条需要已建好的曲库和可用的默认输出设备，会以应用音量零测试界面、解码、音频回调、暂停续播和切换。

## 许可与鸣谢

Wanderer 的原创代码采用 [MIT 许可证](LICENSE)。音乐对象追踪方法参考 [AoE4Music](https://github.com/yulisukida/AoE4Music)。游戏素材和第三方工具的许可信息见 [第三方来源与许可](THIRD_PARTY.md)。
