# CutRepo 作品

从作品目录操作，先读 `main.py` 和已有的 `scene.json`，保留手调值、对象 ID 和原始素材。只运行可信的工程和历史脚本。用户描述创作意图即可，用「版本」「对比」「恢复」沟通，除非用户询问，无需解释 Git 或逐次汇报保存操作。

## 切片交付与审片

- 每次完成切片或修改后，在最终回复开头给出可点击的「打开剪辑器预览和修改」链接。多条切片按标题逐条对应到各自的作品页。若已导出 MP4，把下载链接放在剪辑器链接之后。工程列表、目录路径和成片文件都不能替代作品页。
- 在每个作品目录运行 `cutrepo open .`，使用命令返回的实际网址，核对页面可访问并保持服务运行。用 `cutrepo status .` 确认预览已完成（`busy` 为 false、`error` 为空、`preview.stale` 为 false）。预览过期时可用 `cutrepo preview refresh` 单次刷新，保留用户的预览模式。
- 如果无法打开作品页或更新预览，先尝试修复。遇到旧服务与当前工程不兼容时，可用 `cutrepo open . --port 端口号` 在空闲端口启动当前版本，后续检查和刷新也要指定同一端口。仍受阻时说明具体原因和可用的查看方式，不猜测网址，也不把旧预览说成最新版。

## 可选的剪辑工具

- 选题用 `CANDIDATES` 组织 `Candidate` 和原片 `shot`。从外部用 `Project.open().candidates` 读取已选镜头和人工调整，核对后采用。
- 片头少字用 `p.objects[片段ID].timing.in_point -= 帧数`，片尾少字用 `out_point += 帧数`，后续片段自动顺移。先用 `p.timeline.bounds(p.timeline.owners[i])` 核对原片可用范围，保存后试听切点。固定在成片时间上的对象需另行核对。
- 滑移和滚动用 `p.edit("slip", id=片段ID, delta=帧数)` 和 `p.edit("roll", id=左片段ID, delta=帧数)`。编组调音用 `p.mix_group(组ID, volume=.8)`，修改后 `p.save()`。
- 用 `cutrepo loudness` 查混音。多版交付按 `DELIVERIES` 声明，先 `cutrepo deliver --list` 再按名称交付。

## 主动保留版本

- 用 `cutrepo checkpoint list` 查版本，用 `cutrepo checkpoint diff ID` 核对当前文件与某版的差异。检查点只覆盖已落盘的创作文件，不含未保存草稿、原片和反馈队列。
- 批量改稿、尝试另一种剪法或可能覆盖手调前，先保留现状。运行 `cutrepo checkpoint create "保留原节奏，试剪快节奏版前"`，可重复传 `--note ID` 关联指定待处理反馈。已有相同版本可复用。
- 独立创作阶段完成并验证后，或用户说「这版留着」时，主动保存有意义的版本，如「粗剪完成」「销售弹幕放大镜定稿」。小幅连续微调合并保存。用户明确要求命名时保留指定名称。

## 对比和恢复

- 「看看两版」用 `cutrepo checkpoint compare ID --time 12.5 --output output/对比`，按需替换成片秒数和未占用的目录。默认与当前磁盘版本对比，加 `--other ID` 指定另一版，加 `--seconds 2` 查看带声音的短片段。
- 「只换回原字幕」先保留现状，再读取旧版相关文件，仅合并需要的内容并验证，保留其他调整。可用 `git show 版本ID:文件路径` 读取 Git 版本，检查点在独立的 `.cutrepo/history.git` 时用 `git --git-dir=.cutrepo/history.git show 版本ID:文件路径`。
- 整版恢复前核对目标和影响范围，尤其是会移除的新增文件。范围不清或发现额外手改时先确认。用户已明确授权该范围后，用最新 diff 返回的 against 执行 `cutrepo checkpoint restore ID --against 值`，恢复会自动备份。遇到冲突先重新核对。
- 日常保存用本地检查点。保护用户分支、暂存区和未提交改动，不用 checkout 或 reset 覆盖工程。未经授权不要推送。
