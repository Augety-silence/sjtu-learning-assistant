# 开发指南

本仓库为 Python 后端 + React 19 / TypeScript / Vite 前端 + pywebview 桌面应用。模块目录定位见[架构索引](architecture.md)。

## 常用检查

### 后端测试

```bash
python3 -m pip install -r requirements-dev.txt
python3 -m pytest -vv tests
```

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
