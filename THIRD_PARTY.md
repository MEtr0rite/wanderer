# Wanderer · 第三方来源与许可

- [AoE4Music v1.0.0](https://github.com/yulisukida/AoE4Music/tree/618858f5f8c99d00940e4fbd5ac9c1f75c00e7ba) · yulisukida。项目沿用了其事件、播放列表与 Switch 追踪思路，参考了 `audit_music.py`、`inspect_music.py` 和文明映射。附带 [MIT 许可原文](LICENSE-AoE4Music.txt)。本版建库直接解析本地 XML 和 wwiser 输出，无需下载原仓库。
- [wwiser](https://github.com/bnnm/wwiser/tree/9412b38be555cc16c37e455f8393539de4013548) · bnnm。建库时作为外部程序解析 SoundBank。自动配置使用提交 `9412b38` 的源码包。
- [vgmstream](https://github.com/vgmstream/vgmstream/releases/tag/r2168) · vgmstream contributors。播放时作为外部程序解码 WEM。自动配置使用 `r2168` 的 Windows x64 发布包。
- [NumPy](https://numpy.org/)、[SoundFile](https://github.com/bastibe/python-soundfile) 和 [sounddevice](https://github.com/spatialaudio/python-sounddevice) 在本地安装。上述第三方工具和库各自的许可见其发行包。

Wanderer 源码包不含上述工具。首次自动建库时从各自的 GitHub 项目下载，下载地址和 SHA-256 见 [tool_setup.py](tool_setup.py)。也可使用手动模式指定本地工具。

《帝国时代 IV》音乐和其他游戏素材的权利归各自权利人。请自行安装游戏。请勿在提交或问题附件中上传游戏数据、音频或本地生成的曲库。

Wanderer 的原创代码采用 [MIT 许可证](LICENSE)。[AoE4Music 的 MIT 许可](LICENSE-AoE4Music.txt) 适用于对应的上游内容。
