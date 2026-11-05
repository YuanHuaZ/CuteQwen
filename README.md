# CuteQwen · 千问桌宠

依据 `素材/` 里的三视图做的 Windows 桌宠，**只有一套形象：Q 版（会动）**。

形象来自 `素材/紫罗兰梦境少女三视图.png` 的正视图抠图（`tools/build_chibi2.py`），
运行时不是播预烘焙帧，而是每帧用网格形变实时算出来的：

- 呼吸、摆头（鼠标在左边就往左倒）、歪头、眨眼；
- 头发是**第二套位移场**，用更软的弹簧跟着身体走，永远慢半拍——"会动"主要就是这一下；
- 左键拎起来的时候姿态是刚性的，松手落地才压一下。

尺寸三档（小 160 / 中 220 / 大 300），位置和尺寸存在 `config.json`（已 gitignore）。

## 快速开始

需要 **Python 3.9+**、`tkinter`（Windows 官方安装包自带）、`Pillow`。

```bash
pip install pillow
python -m qwenpet.app
```

双击 **`启动桌宠.bat`** 即可：它拉起 `launch.vbs` 后立刻退出（0.05 秒内），
桌宠用 `pythonw` 无控制台、**脱离父进程**启动 —— 关掉任何 cmd 窗口都不会带走它。

| 脚本 | 用途 |
| --- | --- |
| `启动桌宠.bat` | 正常启动（不留控制台，瞬间返回） |
| `诊断启动.bat` | 出问题时用：带控制台输出与报错 |
| `launch.vbs` | 实际启动逻辑：优先用 DSH 自带运行时，否则在 PATH 里找并用 `-c "import sys"` 实测（跳过应用商店的假 python） |

> 桌宠已在运行时再点一次不会重复启动（有互斥体）。退出用右键菜单里的「退出」。

## 交互

| 操作 | 效果 |
| --- | --- |
| **左键单击** | **说句话**（从台词表里随机挑一句） |
| 左键拖拽 | 拎起来，松手落地（拖动过程中不形变） |
| 双击 | 摸摸头 |
| 右键 | 摸摸头 / 散步 / 大小 / 回到右下角 / 睡觉 / 叫醒 / 关于 / 退出 |
| 鼠标移动 | 眼珠不动，但身体会往鼠标那侧歪（头发慢半拍跟上） |
| 放置约 3 分钟 | 自己睡着（不再随机说话），点一下即醒 |

窗口无边框、置顶、颜色键透明，**透明区域的点击会穿透**，不挡鼠标。位置与尺寸存在
`config.json`（已 gitignore）。

## 项目结构

```
CuteQwen/
├─ qwenpet/
│  ├─ app.py            桌宠主程序：无边框窗口 / 状态机 / 拖拽 / 气泡 / 左键说话
│  ├─ live2.py          分层网格形变（身体 + 头发两套位移场、眨眼）
│  ├─ palette.py        配色（色相掩膜采样自素材，含来源注释）
│  ├─ selftest.py       自检：开窗跑一遍并截屏
│  └─ __init__.py
├─ tools/
│  ├─ build_chibi2.py   三视图抠图 + 分层掩膜 -> assets/chibi2/
│  └─ make_launchers.py 重新生成 .bat / .vbs（CRLF + GBK）
├─ assets/
│  └─ chibi2/           运行时唯一的形象资源：sprite.png + masks.png + meta.json
├─ 素材/                原始三视图与立绘（只有 build_chibi2.py 读它）
├─ 启动桌宠.bat / 诊断启动.bat / launch.vbs
└─ DESIGN.md            造型如何从素材推出来、渲染管线、迭代记录
```

整套仓库运行期只有 **6 个 py 文件 + 3 个 png/json**，其余全部可删。
早期「原画形象 / 预烘焙帧 / 整图形变」那三套方案（`rig.py`、`build_assets.py`、`live.py`、
`assets/frames|orig|chibi`）已经删掉了，代码留在 git 历史里（`git show b6adeb6`）。

## 重新生成

```bash
python tools/build_chibi2.py      # 素材换了就跑这个（抠图 + 分层掩膜）
python -m qwenpet.selftest        # 开窗自检并截屏
```

## 已知限制

- 透明用 Windows 颜色键（`-transparentcolor`），不是逐像素 alpha；键色 `#2E2140` 刻意与描边
  `#2A2350` 不同，抗锯齿边缘只会形成极淡的深色边。
- 只在 Windows 上验证过。
- Q 版的头发是把素材头发**掩膜化**后着色，边缘会有约 1px 的阶梯感（来自形态学闭运算），
  小尺寸下不明显，放大看会看出来。
