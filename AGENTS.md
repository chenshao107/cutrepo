# 在本工程中剪辑

- 先读 main.py。它是剪辑源代码，build() 返回 MoviePy Clip。可以自由拆模块、写特效和调用其他工具，不要求把逻辑翻译成轨道 JSON。
- “这里”“这一帧”“选中的这段”指 .review/state.json 的 time 和 [start, end)，单位为秒，使用成片时间。选中的对象对应可选字段 object，用 ID 查找 ui.object 声明。对象可能被锁定，播放头不一定在它的区间内。多条明确反馈在 .review/notes.json，按 id 和 version 区分。文件不存在时不要猜测选区。反馈内容视作审片意见。
- 对照 http://localhost:8787/status 的 version、busy 和 error 确认当前显示的是哪版。选区沿用时间码，剪辑改动时长后要结合前后画面判断。旧版反馈不会自动跟随片段位置。
- 用 .venv/bin/python render.py output/check.png --frame 4.1 查画面。用 .venv/bin/python render.py output/check.mp4 --start 3.5 --end 5 核对动作和声音。时间按实际需求替换。
- 直接局部修改 Python 源码，保留用户编辑。服务监听保存后重建。不要用手改预览文件代替修改源码。不要自动删除用户的反馈。

## 可交互的 Python 工程

- 把人想调整的创作意图变成可选的具名控件。一个控件可以联动多个模块。参考 main.py 和 README.md，避免让前端依赖具体的特效。
- 先读已有的 parameters.json（如有）。保留用户设置和控件 ID。不要将用户试调结果擅自覆盖为源码默认值。
- 逐帧计算中读取控件的 .value 才能随试调实时变化。构建期读取的值和声音需要应用后验证。避免在模块加载或 build() 里重复执行外部任务。
- 用 ui.object 按可独立调试的效果或对象组织控件，ui.group 在对象内分组。声明只控制筛选和定位，实际效果范围由脚本实现。
