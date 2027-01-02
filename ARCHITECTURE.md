[CutRepo](README.md) · [开发与测试](docs/development.md) · [Python 与图层](docs/effects.md)

# CutRepo 架构

**Python 定义如何生成画面和声音，工程脚本主动声明哪些部分可以交互。** 人在网页里调参数、改剪点，Agent 通过 Python 读写同一份工程。浏览器只需理解对象、控件和时间范围，任意 Python 函数内部的逻辑留在源码里。

两个示例展示了这条边界。打开 [月球迫降](examples/moon/main.py)，可以看到一个滑块怎样控制三种效果。打开 [迫降回放](examples/cuts/main.py)，可以查到同一帧原片在成片里的两次出现，并只给回放添加音效。

## 一份工程，两个编辑入口

```mermaid
flowchart LR
    Agent["Agent / Python"] -->|编写逻辑| Script["main.py 和依赖文件"]
    Agent -->|调用 API| Project["Project"]
    Web["浏览器"] -->|提交编辑| Session["本地服务 / Session"]
    Session --> Project
    Project -->|校验并保存| Scene["scene.json"]
    Scene --> Runtime["runtime.build"]
    Script --> Runtime
    Media["原始素材"] --> Runtime
    Runtime -->|对象描述| Project
    Runtime -->|交互预览| Session
    Session -->|状态与媒体| Web
    Runtime -->|正式合成| File["导出文件"]
```

[CLI](src/cutrepo/cli.py) 的 `cutrepo open` 会连接或启动[本地服务](src/cutrepo/server.py)。[Library](src/cutrepo/library.py) 分开管理记住的工程路径和正在运行的会话。一个端口可以打开多个工程，每个活动工程有自己的 [Session](src/cutrepo/session.py)、锁、预览任务和工作进程。命令行也能独立打开工程或导出。

| 持久化内容 | 由谁维护 | 恢复工程时的作用 |
| --- | --- | --- |
| `main.py`、Python 模块、HTML、SVG 等源码 | 作者或 Agent，也可从网页定位到编辑器 | 重建媒体处理逻辑、对象声明和默认值 |
| `scene.json` | 网页和 Python 共用的 [Project](src/cutrepo/project.py) 与 [Store](src/cutrepo/scene.py) | 保存剪点、参数覆盖、对象变换、复制关系和工程设置等 |
| 原始素材、`stickers/`、可选的 `assets.lock` | 工程作者与[素材管理](src/cutrepo/assets.py) | 已登记的素材可以按内容校验和重新定位。普通路径仍依赖原有文件布局 |
| `.review/` | 本地会话 | 预览视频、波形和缩略图可重建。审片反馈、归档和本机素材路径记录也在这里，清缓存时应保留 |
| `.cutrepo/operations.sqlite3` | [网页操作历史](src/cutrepo/operations.py) | 保存最近 100 步压缩的编辑状态及当前位置，跨服务重启可用 |
| Git 检查点 | [版本管理](src/cutrepo/history.py) | 回到指定的脚本和编辑状态。原始录播、外部依赖仍需单独保存 |

**执行边界**　[Project.open](src/cutrepo/project.py) 在工程目录启动新的 Python 解释器，运行 [runtime.build](src/cutrepo/runtime.py)，取回可编辑的元数据和状态版本。进程隔离了不同工程的模块和工作目录。工程代码拥有运行用户的系统权限，打开、预览、导出和历史对比都应只使用可信工程。

## 一个滑块怎样联动画面和声音

[月球迫降](examples/moon/main.py) 在 `hit` 对象下声明了一个稳定的参数 ID。下面摘取控制面板的核心两行。

```python
with ui.object("hit", "撞击效果", start=4, end=5.5, at=4 + 1/24):
    impact = ui.slider("hit.power", "冲击力", default=60, min=0, max=100)
```

1. 运行时先读取已保存的参数，通过 [ui.bind](src/cutrepo/ui.py) 绑定，再导入工程的 `main.py` 并调用 `build()`。脚本读取 `impact.value` 即可获得当前值。
2. [前端类型](tools/editor/src/model.ts) 描述对象和控件。[控件面板](tools/editor/src/controls.ts) 根据选中的对象显示名称、范围和当前值。增加一个使用现有控件类型的效果，只需要改工程代码。
3. 示例的 `flash()` 在生成帧时读取冲击力，计算镜头位移和闪光强度。`build()` 构造音轨时用同一参数调整增益。单帧预览能检查视觉效果，试听完整联动要等音轨重新构建。
4. 网页提交参数时，后端验证取值并保存覆盖。Agent 可以用 `project.set_parameter("hit.power", 80)` 和 `project.save()` 完成相同修改。恢复默认值时会移除这项覆盖。

**保存冲突**　假设 Agent 打开了工程，人随后拖动剪点并保存。Agent 手里的 `revision` 此时已经过期。[Store.save](src/cutrepo/scene.py) 在文件锁内重新核对状态摘要，发现不一致就抛出 `Conflict`。调用方应重新读取并核对修改目标。通过检查后，Store 在同目录写临时文件，刷新到磁盘，再原子替换 `scene.json`。

这项保护只覆盖通过 Store 保存的工程状态。外部编辑器可以独立修改 Python、HTML 等文件。查找某项编辑的实际来源时，可用 `Project.sources()` 区分脚本声明、文件和已保存覆盖，详见[源码定位](src/cutrepo/locations.py)。

## 同一帧出现两次，怎样只改回放

时间线保留三个坐标系。剪辑区间使用左闭右开的整数帧 `[in, out)`，帧号从零开始。网页播放头使用秒。

| 坐标 | 含义 | 迫降回放中的例子 |
| --- | --- | --- |
| 素材帧 | 按工程帧率换算的原素材位置 | `run.mp4` 的 6 秒处是第 144 帧 |
| 构建帧 | `build()` 返回的基础视频中的位置，包含预留的修剪余量 | 这次撞击出现在第 108 和 192 帧 |
| 成片帧 | 应用主轨剪点并按顺序拼接后的位置 | 观众在第 72 和 132 帧看到这次撞击 |

在干净的仓库根目录执行以下代码，可以验证[示例的默认剪点](examples/cuts/scene.json)。最后两行只修改内存里的工程，演示给回放开头补三帧。

```python
from cutrepo import Project

project = Project.open("examples/cuts")
timeline = project.timeline
impact = timeline.origin(72)
assert impact["frame"] == 144
assert list(timeline.occurrences(impact["path"], 144)) == [72, 132]
assert timeline.origin(132)["clip"] == "replay"

project.edit("trim", id="replay", start=165, end=228)  # 原区间 [168, 228)
assert list(project.timeline.occurrences(impact["path"], 144)) == [72, 135]
```

[Timeline.origin](src/cutrepo/timeline.py) 先按片段在成片的起点二分定位，再把段内偏移加到入点上，得到构建帧。若有镜头来源记录，就从构建帧减去镜头起点，加上它在素材中的首帧。反向查询 `occurrences()` 会返回所有匹配的位置。

[Sequence](src/cutrepo/sequence.py) 和 [MediaSource](src/cutrepo/media.py) 在能确认一一对应时提供来源记录。任意 Python 合成、变速或帧率变化可能打破这种关系。此时仍能按构建结果剪辑，`origin()` 会返回 `None`。若已保存剪点依赖的帧率、总帧数或镜头基准发生变化，加载时会提示核对剪点。

图层和独立音频可以选择自己的时间依据。

- `anchor="output"` 固定在成片时间，适合片头标识。
- `anchor="source"` 跟随构建视频中的一段内容。同一段被复制后，关联效果可在多个位置出现。
- `anchor=clip("replay")` 绑定到回放片段，修剪时保留局部时间原点。示例的 `echo` 音效因此只跟随回放。分割时保留原有绑定关系，复制时可选择是否带上附属对象。

这些操作更新的是帧区间和绑定关系，无需逐段生成视频文件。边界情况见[时间线测试](tests/test_timeline.py)和[对象绑定测试](tests/test_binding.py)。

## 从拖动剪点到更新预览

保存剪点和发布新预览是两个独立事件。下图展示自动预览模式下的一次主轨编辑。

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant S as Session
    participant D as Project / Store
    participant R as 渲染进程
    B->>S: 提交修剪操作、状态版本和预览版本
    S->>D: 校验剪点并保存
    D-->>S: 新 revision
    alt 素材或旧预览覆盖了新区间
        S-->>B: 新时间映射和播放区间
    else 缺少可复用画面
        S-->>B: 保留旧预览并标记过期
    end
    S->>R: 连续编辑停下后请求交互预览
    R-->>S: 基础视频、图层资源、元数据和输入记录
    alt 构建输入仍然匹配
        S-->>B: 发布新的预览 version
    else 构建期间输入改变
        S->>S: 丢弃过期结果并重新检查
    end
```

[Session.cut](src/cutrepo/session.py) 把连续修剪的自动重建推迟到最后一次操作约 1.2 秒后。[播放规划](src/cutrepo/playback.py) 优先选择可直接播放的原始镜头，其余区间尝试复用旧预览中已合成的帧。[浏览器](tools/editor/src/playback.ts) 按新顺序播放，音频按请求范围读取连续的 PCM 采样。新增区间若需要尚未算出的 Python 效果，就等待重建。

交互预览将基础视频与可独立操作的图层、音轨分开。[图层编辑器](tools/editor/src/layers.ts) 可以移动贴图、调整遮挡顺序，[音频编辑器](tools/editor/src/audio.ts) 可以试听音量变化。需要在 Python 中求值的草稿可请求[常驻工作进程](src/cutrepo/worker.py)生成预览帧。手动预览和临时暂停适合 Agent 连续修改多个文件，详见[渲染与交付](docs/rendering.md)。

**缓存的正确性取决于输入声明。** [增量预览](src/cutrepo/incremental.py) 可以识别直接使用的媒体。对于确定性的自定义函数，作者可用 `@preview_cache(depends_on=...)` 声明素材和辅助函数，缓存键还会考虑函数源码、相关参数和剪点。没有可靠依据时重新计算。读取时间、网络或未声明的外部文件可能让旧结果失效，给这类函数启用复用前要先控制这些输入。

## 正式导出和版本回看

`cutrepo render` 从当前工程和原素材重新构建。以普通视频导出为例，[渲染器](src/cutrepo/render.py) 应用主轨时间映射，再合成[图层](src/cutrepo/layers.py)、混合[独立音频](src/cutrepo/audio.py)，最后交给[交付编码器](src/cutrepo/delivery.py)。网页使用的低分辨率预览文件不会参与正式编码。[CLI](src/cutrepo/cli.py) 先在目标目录下暂存，成功后再发布，遇到已存在的文件名会自动编号。

排查“已经保存，为什么画面没变”时，先区分三个版本。

| 标识 | 回答的问题 | 更新时机 |
| --- | --- | --- |
| `Project.revision` | 我准备保存的编辑状态是否仍然有效？ | 工程状态内容变化 |
| `Session.status["version"]` | 浏览器当前拿到哪一套预览媒体？ | 新预览通过输入校验并发布 |
| Git 检查点 ID | 哪组受管理的工程文件可以恢复或对比？ | 创建检查点 |

网页的撤销、重做和任意步骤跳转共用一条操作历史。图层草稿在浏览器中管理，保存时一并提交中间调整。服务端通过 `Project` 校验并记录步骤，只把最终结果写入 `scene.json`。历史写入和移动都检查工程状态版本与预览输入。外部修改或写入中断导致两处记录不匹配时，当前工程文件优先，下一次编辑重新建立起点。

[检查点](src/cutrepo/checkpoints.py) 用临时 Git 索引生成提交，更新 `refs/cutrepo/checkpoints`，保留用户当前分支和暂存区。工程位于上级仓库跟踪的子目录时，可以使用独立的 `.cutrepo/history.git`。普通分支的推送不会自动携带这个自定义引用。

[历史对比](src/cutrepo/comparison.py) 在临时目录展开待比较的文件，链接共享素材，再分别运行工程。当前工作区可以继续保留未提交修改。旧版本运行时仍依赖本机的 Python 环境和可用素材，替换原片或改变依赖可能影响复现结果。

审片反馈有独立的生命周期。[反馈模块](src/cutrepo/feedback.py) 在 `.review/notes.json` 记录待办。改写一条反馈会换一个 ID，Agent 依据旧 ID 提交的批量处理会被拒绝，避免误清新意见。处理成功时先写入 `notes-archive.json`，再移除对应待办。

## 从哪里扩展

| 需求 | 推荐入口 | 验证方式 |
| --- | --- | --- |
| 为一条视频设计新效果或联动参数 | 工程 `main.py`、[控件 API](src/cutrepo/ui.py)、[月球迫降](examples/moon/main.py) | [参数与导出](tests/test_render.py) |
| 让一段现有格式的源码可以编辑并生成画面 | [ui.source_layer](src/cutrepo/ui.py)、[CSV 示例](examples/chart/main.py) | [源码编辑](tests/test_source_editor.py) |
| 增加一种通用的时间线操作 | [Timeline](src/cutrepo/timeline.py)、[Project](src/cutrepo/project.py)、[时间线界面](tools/editor/src/timeline.ts) | [剪点映射](tests/test_timeline.py)、[浏览器回归](tests/test_switch.py) |
| 优化预览复用或修改导出路径 | [增量预览](src/cutrepo/incremental.py)、[渲染器](src/cutrepo/render.py) | [缓存失效](tests/test_incremental.py)、[交付](tests/test_delivery.py) |
| 更换转录模型、选材方式或剪辑风格 | [Agent 指引](AGENTS.md)、[偏好](PREFERENCES.md)、[素材与选材](docs/footage.md) | 用真实素材验证选段和反馈。核心剪辑与导出可离线运行 |

具体测试命令和 CI 覆盖范围见[开发指南](docs/development.md)。
