[CutRepo](../README.md) / [文档目录](../README.md#使用手册) / [架构设计](../ARCHITECTURE.md)

# 开发与测试

[持续集成](#持续集成) · [回归测试](#回归测试) · [开发网页前端](#开发网页前端)

## 持续集成

[GitHub Actions](../.github/workflows/ci.yml) 在推送、拉取请求和手动触发时运行三组检查，使用仓库内的示例，无需 API 密钥。

| Ubuntu 24.04 上的任务 | 主要检查 |
| --- | --- |
| Python 3.10 · 源码安装 | 最低支持版本、基础依赖、FFmpeg 编码器、单元测试和示例导出 |
| Python 3.12 · wheel 安装 | 从源码归档构建 wheel，检查安装后的许可证、网页和工程模板，启用 HTML/SVG 测试，创建工程、导出回放并运行六组浏览器测试 |
| Node.js 22 · 编辑器和 VS Code | TypeScript 类型、已提交的构建产物与源码是否一致、VS Code 扩展行为 |

复现安装包问题时，在干净的仓库副本中创建并激活 Python 3.12 的 `.venv`，从根目录执行以下命令。保留此环境运行下方的浏览器测试。

```bash
python -m pip install build
python -m build
wheels=(dist/*.whl)
python -m pip install "${wheels[0]}[html]"
python -m playwright install chromium
python -m pip check
./start.sh --check
python -m tools.check_package
CUTREPO_TEST_HTML=1 python -m unittest discover -v
```

## 回归测试

运行 `.venv/bin/python -m unittest discover` 检查时间映射、跨切点音频和对象范围，同时检查参数校验和导出后的亮度、音量联动。设置 `CUTREPO_TEST_HTML=1` 可启用依赖 Chromium 的测试。

浏览器交互测试需要 Playwright 和 Chromium，在根目录单独执行。六组测试使用临时工程，前两组分别监听 18787 和 18789，可用 `CHROMIUM` 指定浏览器路径。后四组使用临时端口，可用 `CUTREPO_CHROMIUM` 指定浏览器路径。

```bash
for suite in review switch source_editor audio feedback settings; do
  .venv/bin/python "tests/test_${suite}.py" || break
done
```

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
