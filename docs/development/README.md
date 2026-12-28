# 开发指南

本仓库为 Python 后端 + React 19 / TypeScript / Vite 前端 + pywebview 桌面应用。模块目录定位见[架构索引](architecture.md)。

## 常用检查

### 后端测试

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -vv tests
```

Windows 的 GitHub Actions 全量测试默认使用最多 4 个 pytest-xdist 进程。原生窗口、凭据和打包等共享资源测试集中在同一个进程，其余用例按文件分配。指定测试文件时仍串行执行。本地可以设置环境变量 `SJTU_TEST_WORKERS=4` 复现全量调度，显式传入 `-n 0` 可禁用并行。

### 前端测试、Lint 与构建

```bash
cd dashboard-web
npm ci
npm run test
npm run lint
npm run build
npm run check-storybook
npm run build-storybook
```

### 文档、许可证与秘密扫描

```bash
python3 scripts/check_docs.py
python3 scripts/check_licenses.py
node scripts/check_licenses.mjs
python3 scripts/scan_secrets.py
```

## 专题文档

- [架构索引](architecture.md)
- [产品与界面设计](DESIGN.md)
- [图书馆与会议室](campus-facilities.md)
- [独立校园网页窗口](campus-window-preview.md)
- [Windows 兼容性](windows-compatibility.md)
- [Windows Canvas 后台同步凭据](windows-canvas-credentials.md)
- [发行检查](releasing.md)
