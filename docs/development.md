[CutRepo](../README.md) / [文档目录](../README.md#使用手册)

# 开发与测试

[回归测试](#回归测试) · [开发网页前端](#开发网页前端)

## 回归测试

运行 `.venv/bin/python -m unittest discover` 检查时间映射、跨切点音频和对象范围，同时检查参数校验和导出后的亮度、音量联动。可选浏览器回归测试需要 Playwright 和 Chromium。在根目录用装有 Playwright 的 Python 执行 `python3 tests/test_review.py`、`python3 tests/test_switch.py`、`python3 tests/test_source_editor.py`、`python3 tests/test_audio.py` 、`python3 tests/test_feedback.py` 和 `python3 tests/test_settings.py`。六组测试使用临时工程，前两组分别监听 18787 和 18789，可用 `CHROMIUM` 指定浏览器路径。后四组使用临时端口，可用 `CUTREPO_CHROMIUM` 指定浏览器路径。

## 开发网页前端

使用 CutRepo、编写 Python 工程和导出视频都无需安装 Node.js。修改前端脚本时，在 [tools/editor/src](../tools/editor/src) 编辑 TypeScript。工程列表入口是 `home.ts` 和 `home.html`，审片页入口是 `review.ts`。审片页的 HTML 与样式在 `src/cutrepo/web/`。

[model.ts](../tools/editor/src/model.ts) 描述前端使用的工程状态、控件和图层数据。变更 Python 返回的字段时同步检查这里的类型。时间线片段和图层起止位置使用帧号，播放头和选区使用秒。

```bash
cd tools/editor
npm ci
npm run build
npm test
```

`npm run typecheck` 可单独执行严格类型检查。`npm run build` 先检查再打包，完成后刷新网页即可。生成的 `src/cutrepo/web/editor.js` 和 `src/cutrepo/web/home.html` 随 Python 包分发，与源码一同提交。`npm test` 在内存中重新打包并与工作区的两个生成文件逐字节比对，能发现遗漏的构建步骤。
