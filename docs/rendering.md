[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 预览、渲染和交付

[画布、预览与交付](#画布预览与交付) · [非破坏性编辑](#非破坏性编辑) · [增量构建网页预览](#增量构建网页预览) · [脚本与数据](#脚本与数据) · [从候选选题到多版本交付](#从候选选题到多版本交付)

## 画布、预览与交付

新工程默认 **1920×1080、30 fps**，网页预览最高 540p，正式导出使用高质量 MP4。旧工程没有声明画布时沿用 `build()` 的尺寸和帧率。预览清晰度只影响编辑，所有成片都从工程原件合成。

点击网页顶部「设置与导出」，在弹窗中设置构图、自定义尺寸、帧率、留白颜色、预览高度和导出预设。点击「应用」保存到 `scene.json`。单改导出参数不会重建预览。「恢复脚本值」需再点「应用」。网页导出写入工程的 `output/`，重名会自动另存，可点击结果下载。导出期间保持工程服务运行。

| 预设 | 视频 | 有声音时的音频 |
| --- | --- | --- |
| delivery 发布 | MP4，画布尺寸，H.264 medium，CRF 18，BT.709，yuv420p | AAC 48 kHz，256 kbps |
| review 审片 | MP4，高度最高 540，H.264 veryfast，CRF 23 | AAC 48 kHz，128 kbps |
| lossless 无损母版 | MKV，FFV1，保留合成后的 8 位 RGB | PCM float32，沿用混音采样率 |

MP4 会将奇数宽高补到偶数。无损针对最终合成结果，文件通常很大。以下命令在作品目录运行，命令行参数仅覆盖本次导出。

```bash
cutrepo render output/final.mp4
cutrepo render output/high.mp4 --preset delivery --crf 16
cutrepo render output/review.mp4 --preset review
cutrepo render output/master.mkv --preset lossless
```

第一条沿用工程预设，选了无损时请用 .mkv。编辑代理使用独立的 `--preview`。详细要求见[交付准则](../AGENTS.md#正式交付)。

在 main.py 顶层声明画布，脚本在布局前就能读到用户调整。支持 `Canvas.landscape()`、`Canvas.portrait()`、`Canvas.square()` 和任意自定义尺寸。

```python
from cutrepo import Canvas, ui
canvas = ui.canvas(Canvas(1920, 1080, fps=30, background="#101418"))
x, y = canvas.point(0.5, 0.85)
PREVIEW_HEIGHT = 540
EXPORT_PRESET = "delivery"
EXPORT_CRF = 18
```

若底片比例不同，会等比居中补边，保留完整画面。绝对坐标图层仍按工程像素定位，改构图后需复查。已有切点、导入贴图或按帧保存的时间调整会锁定帧率。

Agent 在工程外部使用同一份设置，改完画布后重新打开工程再编辑图层或时间线。

```python
from cutrepo import Project
p = Project.open("作品目录")
print(p.canvas, p.settings)
p.configure(preview_height=720, preset="delivery", crf=17)
p.save()
```

点击「设为新工程默认」将当前已应用的设置保存到 `~/.config/cutrepo/defaults.json`，遵循 XDG_CONFIG_HOME。也可用 `cutrepo.settings.save_defaults(p.settings)`。创建时将偏好写入新工程脚本，此后换机器或修改个人偏好均不影响已有工程。

## 非破坏性编辑

**原文件只读。** 剪辑决定留在 Python 和 `scene.json`。迁移时带齐脚本、原件、运行环境和已有的 `assets.lock`。登记过的素材可按[素材找回指南](footage.md#素材改名后自动找回)重新定位。直接引用的路径仍需保持有效。删除预览缓存后可从原件重建。

例如从一段 1920×1080 的录播取 20 秒，第 5 到 8 秒同步放大右下角。主画面和特写独立读取同一份原片，只有主画面播放原声。

```python
from cutrepo import MediaSource, ui

live = MediaSource("assets/live.mp4")

ui.video("gift", "送礼特写", live, start=5, end=8, in_point=225,
         crop=(1400, 820, 400, 120), size=(600, 180),
         position=(640, 560), handles=(1, 2))

def build():
    return live.clip(220, 240, fps=30, size=(1280, 720))
```

- `clip` 以秒指定原片的左闭右开区间，按工程帧率对齐，返回 MoviePy 视频对象。剪辑、复制和重排继续用主轨或 Python 完成。此例的主轨第 0 帧对应原片第 220 秒。修改区间起点会改变时间映射，需核对已有切点。
- `crop=(左, 上, 宽, 高)` 使用原始像素，随后 `size=(宽, 高)` 指定处理尺寸，最后才叠加位置、缩放和旋转。省略 `size` 保持裁切后的尺寸。传入的宽高按指定值缩放，需保持比例时请自行计算。需要直接操作帧，可用 `with live.reader(30) as reader:` 和 `reader.frame(6750)` 取得原片第 225 秒的 RGB 数组。
- `ui.video` 和 `ui.audio` 的 `handles=(前, 后)` 指定可向外修剪的余量，单位秒，默认为零。此例初始显示 3 秒，最多可向前拉 1 秒、向后拉 2 秒，遇到文件边界会截断。预览会额外处理这段余量。改源码中的范围可以重新取用原片其他部分。
- 有原声时 `clip` 按需读取立体声音频。想单独微调时可给 `clip` 传 `audio=False`，再声明 `ui.audio("voice", "原声", live, in_point=220, start=0, end=20, anchor="source")`，避免声音重复。直接传给 `ui.audio` 的普通路径仍限制在工程内。
- 原片按需解码，顺播复用读取进程，跳切时重新定位。预览生成的底片、波形和 WebP 图块可重建。清理缓存请保留审片反馈和选区记录，勿直接清空整个 `.review/`。

## 增量构建网页预览

保存源码后，CutRepo 仍会执行工程的 `build()` 来获取当前对象和元数据。浏览器使用的底片（含主轨声音）、视频图层、HTML/SVG 各句和独立音轨波形分别检查依赖。修改字幕时，命中缓存的底片可以直接复用。画面位置、旋转和层级由合成阶段处理，移动贴图无需重新抠像。正式导出和命令行 `cutrepo render --preview` 都从工程和原件计算完整画面。

直接返回未经变换的 `MediaSource.clip()`、未加处理函数的 `ui.video`、内置 `green_screen`、`ui.html` 和 `ui.svg` 自动参与复用。任意 Python 函数默认重新计算。对输入明确、结果确定的函数，可用 `@preview_cache` 声明依赖。例如下面的主画面从录播取 10 秒并镜像，绿幕猫单独抠像。

```python
from cutrepo import MediaSource, preview_cache, ui
from cutrepo.video import green_screen

live = MediaSource("assets/live.mp4")
threshold = 22

@preview_cache(params=threshold)
def cat(rgb):
    return green_screen(rgb, threshold=threshold)

ui.video("cat", "疑惑猫", "assets/cat.mp4", start=2, end=4,
         in_point=3, size=(480, 270), process=cat)

def mirror(rgb):
    return rgb[:, ::-1].copy()

@preview_cache(depends_on=[live.path, mirror])
def build():
    return live.clip(220, 230, fps=30).image_transform(mirror)
```

- 装饰器只为预览生成器提供依赖声明。可标注 `build`、视频 `process`、源码图层的 `render` 和图像序列中的帧工厂。完整的一组帧工厂须全部声明，`functools.partial` 绑定的参数参与判断。自定义源码图层用 `cache=False` 可禁用复用。
- 框架记录函数源码、控件值及该阶段已知的输入。把额外读取的文件和调用的辅助函数列入 `depends_on`，把闭包值和全局配置放进可 JSON 编码的 `params`。文件按路径、文件标识、大小和时间戳识别。替换外部库或改变未显式记录的环境后，可调高 `version=2`。无法列全依赖、依赖随机数或当前时间的函数请保留默认行为。装饰器不会分析任意 Python 的间接依赖。
- 主轨切点或原片改变会重建整段底片。视频叠层按声明的区间及两端余量生成缓存。改动一个叠层的裁切会重做该层。图片序列在检查尺寸时仍可能调用首帧函数。网页播放头定位的合成帧、动画参数及图层元数据始终按本次工程重新生成。
- 在工程目录运行 `cutrepo status .`，查看 `meta.build` 中的耗时、缓存字节数和分项统计。各项 `hit`、`miss`、`skipped` 分别统计复用、重算和未参加缓存的次数。统计时间包含读写，整体还包括执行工程代码等开销。
- 复用文件单独放在 `.review/build/`，每工程默认上限 512 MiB，成功构建后按最近使用时间淘汰。启动服务前设置 `CUTREPO_PREVIEW_CACHE_MB=0` 可禁用。更换字体、浏览器或解码环境后可在服务空闲时只清理该子目录。保留 `.review/` 下的反馈和选区。

## 脚本与数据

```bash
cutrepo render output/final.mp4
cutrepo render output/preview.mp4 --preview
cutrepo render output/cut.mp4 --start 3.5 --end 5
cutrepo render output/frame.png --frame 4.1
```

`cutrepo render` 在输出目录内隔离临时文件，成功后发布完整成片并打印实际路径。已有 `final.mp4` 时会自动保存为 `final (2).mp4`，后续依次递增。单帧和预览也遵守此规则。预览的同名 JSON 已存在时两者一起改名。脚本需要使用命令输出的路径。输出文件系统需支持硬链接。

当前选区写入 `.review/state.json`，待办写入 `.review/notes.json`，已处理的意见保存在 `.review/notes-archive.json`。单位为秒，起点包含、终点不包含。该目录不提交 Git。不同工程的选区相互独立。同一工程开多个页面会覆盖该工程的当前选区。最后两个预览版本保留在本机。

服务检查 `main.py`、实际导入的工程 Python 模块、影响画面的工程设置和登记过的输入。素材、贴图和源码图层通过框架接口读取时自动登记。往 `analysis/` 写临时截图、OCR 日志，或往 `assets/` 放未引用的文件，都不会单独触发构建。

自定义 Python 直接读取的文件请显式声明，例如 `from cutrepo import watch` 后用 `text = watch("analysis/subtitles.txt").read_text()`。`watch` 返回绝对路径。若这段逻辑还使用了 `@preview_cache`，将输入同时列入 `depends_on`，让缓存跟着文件变化失效。动态扫描目录或未知依赖变化时可以点击「立即更新」。

每次重建单独执行 Python，播放头已同步且页面暂停时，先合成当前帧，再编码整段按工程预览高度限制的 H.264/MP3 预览。保持选中对象和时间位置，超出新时长的位置会被截断。正式导出按所选预设编码。请只运行信任的工程。长回放用原片时间区间定位，按需解码。语法错误时保留上版预览。浏览器的逐帧操作按秒数寻址，精确检查用 cutrepo render 抽帧。

## 从候选选题到多版本交付

在仓库根目录运行 `cutrepo open examples/cuts` 体验[迫降回放示例](../examples/cuts/main.py)。候选镜头、主轨和交付版本都由同一份 Python 工程声明。可以单独使用其中任意能力。

### 先选题，再决定剪哪条

```python
from cutrepo import Candidate, shot

context = shot("背景", "day1.mp4", 321.6, 329)
reply = shot("反应", "day2.mp4", 135, 142.8)
CANDIDATES = {
    "story": Candidate("完整来龙去脉", [context, reply], "确认回话之前有没有停顿。"),
    "short": Candidate("只留反应", [reply]),
}
```

声明放在 main.py 中。工程仍需提供 `build()`，仅选题阶段可以保留新工程的占位画面。明确起止秒数的候选只记录区间。打开「候选选题」可播放单段或按顺序连看，按原片秒数改入出点、换序、移除或选用。「还原脚本区间」找回被移除的镜头和脚本原始顺序，保存后生效。点播放才生成轻量代理，每次最多读取 30 秒，长段分块接播，段间可能有加载停顿。素材缺失、实际长度及裁切范围需在采用前核对。

「保存选题」只把决定写进 scene.json，主轨和原始脚本保持原样。脚本中镜头列表、路径或默认区间改变后，旧选择会标为需核对。下次保存采用当前列表。外部 Agent 脚本可在作品目录执行以下代码。

```python
from cutrepo import Project

p = Project.open()
for key, idea in p.candidates.items():
    if idea["selected"]:
        print(key, idea["shots"])
        sequence = p.candidate_sequence(key)
        # sequence.shots 是可以直接复用的 Shot 对象。
```

用 `p.set_candidate("story", selected=True, shots=rows)` 和 `p.save()` 做同样的调整。rows 取自该选题的 shots，仅修改顺序、取舍、start 和 end。要采用一条方案，让 Agent 把确认后的镜头写入主轨的 `Sequence`，已有切点时先核对镜头映射。避免在 main.py 加载自身时调用 `Project.open()`。

### 听切点、微调、回看两版

一句话少了开头，向左拖片段左端，或点「入帧」旁的减号。少了尾音，向右拖片段右端，或点「出帧」旁的加号。每次点击增减一帧。拖动时预览主轨首帧或最后保留的一帧，不含独立图层和声音。松手自动保存后可用「循环切点」听接缝。后续片段和绑定它们的字幕、音效随之顺移，固定在成片时间上的对象保持原位。

「剪辑轨」选中片段后，偏移值以帧为单位，可为负。下列剪辑操作会自动保存，均可撤销。循环使用当前可播放的时间线。

| 操作 | Python | 结果 |
| --- | --- | --- |
| 波纹修剪 | `p.objects["impact"].timing.out_point += 3` | 片尾补 3 帧，后续片段顺延 3 帧 |
| 滑移 | `p.edit("slip", id="impact", delta=3)` | 取材向后移 3 帧，成片位置和时长不变 |
| 滚动右切点 | `p.edit("roll", id="impact", delta=-2)` | 左片段缩短 2 帧，右片段提前 2 帧，总时长不变 |
| 循环切点 | 在网页选择切点左侧的片段 | 反复播放切点前后各一秒，点「循环选段」退出 |

Python 修改后调用 `p.save()`。直接返回 `MediaSource.clip()` 或 `Sequence.compose()` 且音画映射完整时，修剪、滑移和滚动均以各自原片为限。无须提前预留帧，也不会读到相邻镜头的画面和声音。自由 Python 合成、变速或替换音轨后，只能在可确认的窗口内修剪。用 `p.timeline.bounds(p.timeline.owners[i])` 查询第 i 段的合法范围。补入的内容不会继承相邻镜头的 `source` 图层或音效。

在「版本历史与检查点」选一版，点击「对比画面」，B 选当前磁盘或另一历史版。选择 2、5、10 秒后点「生成对比片段」，支持同步播放、分割、切换画面和单独试听 A 或 B。按成片时间对齐，调整镜头顺序后同一秒可能是不同内容。任一版播放结束时两边一起暂停。比较会执行两版受信任脚本，短视频仅用于预览。命令行示例为 `cutrepo checkpoint compare 版本ID --time 2.7 --seconds 2 --output output/试听`，省略时长仍生成两张 PNG。

### 分组混音和响度

对含独立音频的编组，网页可输入组音量百分比或「仅静音」。用 `with ui.group_object("effects", "音效", volume=.85):` 声明初始值。用 `p.objects["effects"].audio.volume = .6` 或 `p.mix_group("effects", muted=True)` 修改后保存。组音量乘以成员原音量，独立静音保留同组画面。主画面内置的声音不受组音量控制。需要分轨处理时用 `ui.audio` 声明。

「设置与导出」的「检查混音响度」按已保存的时间线和独立音轨分析整条成片的编码前混音。命令行用 `cutrepo loudness`，检查实际编码文件用 `cutrepo loudness --file output/成片.mp4`。报告综合响度（LUFS）、真峰值（dBTP）和响度范围（LU）。真峰值达到 0 dBTP 时提示风险。无声或过短时部分读数可能为空。检查不会调音、改稿或生成成片。

### 一份工程交付多个版本

```python
from cutrepo import Delivery, ui

DELIVERIES = {
    "发布版": Delivery(crf=18, cover=3.2),
    "短版": Delivery(start=2, end=6, size=(1080, 1080), cover=3),
    "审片版": Delivery("review"),
}

if ui.edition == "审片版":
    # 在这里声明只在审片版出现的图层或改变脚本逻辑。
    pass
```

键名用不带路径和扩展名的文件名。时间按成片绝对秒数，封面帧须落在该版本区间内。size 将完整合成等比放进目标画布，空白使用工程背景色。review 预设仍限制最高 540p。精确布局用 `ui.edition` 编程调整，普通预览和单次导出时值为 None。各版本应保持时间基准和已保存对象引用有效。未声明 DELIVERIES 时提供发布版和审片版。

在「设置与导出 → 多版本交付」勾选条目，结果可单独下载，失败项可重试。命令行在作品目录执行 `cutrepo deliver --list` 查看方案，`cutrepo deliver 短版 发布版` 只交付指定版本，`cutrepo deliver` 导出全部。按顺序独立构建，各自输出到 output/，遇重名另存，单条失败保留其他成功结果。导出期间请保持脚本和素材稳定。
