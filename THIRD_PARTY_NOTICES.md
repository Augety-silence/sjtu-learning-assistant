# 第三方软件声明

本项目本身使用 MIT License。下表仅列入由当前锁文件/已安装包元数据确认、且会进入桌面应用运行时或前端产物的直接依赖及其运行时依赖；版本以发布构建时的锁文件和 Python 环境为准。许可证检查脚本会读取实际元数据，发现未知许可证或 GPL/AGPL 强 copyleft 运行时依赖即失败。

## SJTU Canvas Helper 设计调研参考

- 来源：https://github.com/Okabe-Rintarou-0/SJTU-Canvas-Helper
- 仓库内参考提交：`8f57a2b1c50998b4b2b7e53168824625d7e81b78`
- 版权：Copyright (c) 2025 Zihong Lin；许可证：MIT。
- 原始源码、来源与完整许可保留于 `docs/sjtu-learning-assistant-file-capability-plan/reference/SJTU-Canvas-Helper/`，不进入桌面产品运行时。
- 参考主题：文件预览组织、下载任务进度、文件级 AI 交互。当前对比未检出大段连续重复，具体范围见 `docs/verification/canvas-native-2.0.2/comparison.md`。此次预览重构按本系统内容协议实现，并非将参考代码改名后声明原创。
- 两边都依赖的 React、React DOM、docx-preview、react-markdown、remark-gfm 各自保持上游许可。当前构建依赖、版本与声明以锁文件及下文为准。

## Python 运行时

| 包/组件 | 许可证 | 来源 |
|---|---|---|
| SQLAlchemy、Alembic、Mako | MIT | https://github.com/sqlalchemy/sqlalchemy；https://github.com/sqlalchemy/alembic；https://github.com/sqlalchemy/mako |
| httpx、httpcore | BSD-3-Clause | https://github.com/encode/httpx；https://github.com/encode/httpcore |
| anyio、h11 | MIT | https://github.com/agronholm/anyio；https://github.com/python-hyper/h11 |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| cryptography | Apache-2.0 OR BSD-3-Clause | https://github.com/pyca/cryptography；用于本地短期凭据的认证加密，分发包保留许可证元数据。 |
| idna、MarkupSafe | BSD-3-Clause | https://github.com/kjd/idna；https://github.com/pallets/markupsafe |
| typing_extensions | PSF-2.0 | https://github.com/python/typing_extensions |
| keyring、jaraco.classes、jaraco.context、jaraco.functools、more-itertools | MIT | https://github.com/jaraco/keyring；https://github.com/jaraco/jaraco.classes；https://github.com/jaraco/jaraco.context；https://github.com/jaraco/jaraco.functools；https://github.com/more-itertools/more-itertools |
| platformdirs | MIT | https://github.com/tox-dev/platformdirs |
| pypdfium2 / PDFium | Apache-2.0 OR BSD-3-Clause / BSD 风格及内附第三方声明 | https://github.com/pypdfium2-team/pypdfium2；分发包自带 licenses 目录，须随包保留。LibreOffice 为用户自行安装的外部工具，不捆绑分发。 |
| tzdata（Windows） | Apache-2.0 | https://github.com/python/tzdata |
| pywebview | BSD-3-Clause | https://github.com/r0x0r/pywebview |
| bottle、proxy_tools | MIT | https://github.com/bottlepy/bottle；https://github.com/jtushman/proxy_tools |
| PyObjC（core、Cocoa、Quartz、Security、WebKit、EventKit） | MIT | https://github.com/ronaldoussoren/pyobjc |

| imageio-ffmpeg（Python 包装库） | BSD-2-Clause | https://github.com/imageio/imageio-ffmpeg；不等于执行文件许可证。 |
| FFmpeg（自编译独立执行文件） | LGPL-2.1-or-later；同源码另含兼容许可证 | 官方 n7.1.3 固定源码构建，禁用 GPL/nonfree 和外部自动探测；完整源码、许可、构建配方及平台清单随包发布，详见 licenses/FFmpeg.txt。 |
| pypdf | BSD-3-Clause | https://github.com/py-pdf/pypdf |
| python-docx 1.2.0、python-pptx 1.0.2 | MIT | https://github.com/python-openxml/python-docx；https://github.com/scanny/python-pptx；完整许可见 licenses/Python-DOCX.txt 与 Python-PPTX.txt。 |
| lxml 6.2.0 | BSD-3-Clause 及内附第三方声明 | https://github.com/lxml/lxml；完整许可见 licenses/LXML.txt。 |
| XlsxWriter 3.3.4 | BSD-2-Clause | https://github.com/jmcnamara/XlsxWriter；完整许可见 licenses/XlsxWriter.txt。 |
| Pillow（运行时及构建） | MIT-CMU；另附第三方声明 | https://github.com/python-pillow/Pillow；完整声明随分发包元数据保留。 |

Apple 的系统框架由 macOS 提供；Windows WebView2、.NET 运行时与系统通知框架由 Windows 提供。它们不会复制到本仓库。应用发布包应同时携带各分发包自带的完整许可证文本；本文件不是许可证全文的替代品。

## 前端运行时

| 包/组件 | 许可证 | 来源 |
|---|---|---|
| React、React DOM、scheduler | MIT | https://github.com/facebook/react |
| Radix UI primitives（`@radix-ui/*`） | MIT | https://github.com/radix-ui/primitives |
| lucide-react / Lucide icons | ISC | https://github.com/lucide-icons/lucide |
| class-variance-authority | Apache-2.0 | https://github.com/joe-bell/cva |
| clsx | MIT | https://github.com/lukeed/clsx |
| tailwind-merge | MIT | https://github.com/dcastil/tailwind-merge |
| csstype | MIT | https://github.com/frenic/csstype |
| KaTeX 0.19.1（含随包数学字体） | MIT | https://github.com/KaTeX/KaTeX；下方保留许可证全文。 |
| remark-math 6.0.0、rehype-katex 7.0.1 | MIT | https://github.com/remarkjs/remark-math；包内 README 署名 Junyoung Choi。 |
| mdast-util-math、micromark-extension-math | MIT | https://github.com/syntax-tree/mdast-util-math；https://github.com/micromark/micromark-extension-math；包内许可证署名 Titus Wormer。 |

前端生产依赖的精确闭包与版本由 `dashboard-web/package-lock.json` 固定，并由 `scripts/check_licenses.mjs` 读取实际安装包的 `package.json` 验证。

### 数学渲染新增组件 MIT 许可

KaTeX: Copyright (c) 2013-2020 Khan Academy and other contributors

remark-math / rehype-katex: MIT © Junyoung Choi

mdast-util-math / micromark-extension-math: Copyright (c) 2020 Titus Wormer <tituswormer@gmail.com>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## 仅开发/构建依赖（不作为默认应用运行时 API）

| 包/组件 | 许可证 | 来源/说明 |
|---|---|---|
| PyInstaller | GPL-2.0-or-later WITH Bootloader-exception | https://github.com/pyinstaller/pyinstaller；仅用于构建。其 bootloader exception 允许分发生成的应用包，不把 PyInstaller 作为本项目运行时库使用。|
| packaging | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| Pillow（构建用途） | MIT-CMU | 同时属于运行时依赖，见上方声明；构建时生成项目图标。|
| Vite、Vitest、`@vitejs/plugin-react` | MIT | https://github.com/vitejs/vite；https://github.com/vitest-dev/vitest；仅构建/测试。|
| Tailwind CSS、PostCSS、Autoprefixer | MIT | https://github.com/tailwindlabs/tailwindcss；https://github.com/postcss/postcss；https://github.com/postcss/autoprefixer；仅构建。|
| Biome | MIT OR Apache-2.0 | https://github.com/biomejs/biome；仅 lint。|
| TypeScript | Apache-2.0 | https://github.com/microsoft/TypeScript；仅编译。|
| Testing Library、jsdom、类型声明及其测试工具链 | MIT | https://github.com/testing-library；https://github.com/jsdom/jsdom；https://github.com/DefinitelyTyped/DefinitelyTyped；仅测试/类型检查。|

## 可选迁移依赖

`psycopg` 与 `psycopg-binary` 使用 LGPL-3.0-only，来源为 https://github.com/psycopg/psycopg 。它们仅由 `requirements-postgres.txt` 安装，用于用户明确发起的一次性 PostgreSQL 导入、旧库检查或回滚；默认 SQLite 桌面应用不安装、不打包，也不将 PostgreSQL 驱动视为默认运行时依赖。许可证检查仅对此明确隔离的可选依赖作记录，不豁免任何其他 LGPL/GPL/AGPL 运行时依赖。

## 项目图标

`packaging/icon-source.svg` 为本项目原创的中性字母/书本图形，Copyright 2026 周济睿，按本项目 MIT License 发布；不使用上海交通大学校徽或其他学校商标。


## FFmpeg 来源与构建验证

发布构建不得收集 imageio-ffmpeg 供应商执行文件。应用使用专用 ffmpeg/bin 执行文件，由官方固定源码自编译；源码与 LGPLv2.1 全文放在 ffmpeg/source 和 ffmpeg/licenses，构建与校验脚本、平台清单随发布附带。校验实际许可证输出、编译开关、依赖、编解码和截图/音轨转换能力，缺少证据即拒绝发布。

独立调用不免除许可证义务；用户可替换或按附带配方重建 FFmpeg。Windows 编译工具链的 GCC runtime linking exception 和系统依赖按实际构建清单记录；不把系统依赖误称为项目源码。

## 内嵌文档渲染依赖

- PDF.js / pdfjs-dist 6.5.438：Apache-2.0，https://github.com/mozilla/pdf.js；使用原 npm 包，文字层和 canvas 正文渲染，本机解析，不依赖 CDN。
- docx-preview 0.4.1：Apache-2.0，https://github.com/VolodymyrBaydalka/docxjs；使用公开 renderAsync 接口。
- pptx-preview 1.0.7：npm 元数据 ISC；作者 README 明确允许已发布 npm 包免费自用和商用。仅使用未经修改的已发布 npm 包及公开 init/preview 接口，不复制或修改供应商源码。作者授权原文保存在 licenses/PPTX-Preview.txt。
- JSZip 3.10.1：MIT OR GPL-3.0-or-later；本项目选择 MIT 分支，https://github.com/Stuk/jszip，MIT 全文保存在 licenses/JSZip.txt。
