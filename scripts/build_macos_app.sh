#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ "$(uname -s)" != "Darwin" ]]; then
  printf '%s\n' "错误：macOS .app 只能在 macOS 构建。" >&2
  exit 1
fi

PYTHON_BIN="${PYTHON_BIN:-$ROOT_DIR/.venv/bin/python}"
if [[ ! -x "$PYTHON_BIN" ]]; then
  BOOTSTRAP_PYTHON="python3"
  if command -v python3.12 >/dev/null 2>&1; then
    BOOTSTRAP_PYTHON="python3.12"
  fi
  "$BOOTSTRAP_PYTHON" -m venv "$ROOT_DIR/.venv"
  PYTHON_BIN="$ROOT_DIR/.venv/bin/python"
fi

DIST_DIR="${SJTU_DIST_DIR:-$ROOT_DIR/dist}"
BUILD_DIR="${SJTU_BUILD_DIR:-$ROOT_DIR/build}"
APP_PATH="$DIST_DIR/SJTU Learning Assistant.app"
export SJTU_FFMPEG_STAGE="${SJTU_FFMPEG_STAGE:-$DIST_DIR/ffmpeg}"
export PYTHON_BIN
LOCAL_CODESIGN_IDENTITY="SJTU Learning Assistant Local Development"
CODESIGN_IDENTITY="${SJTU_CODESIGN_IDENTITY:-}"
if [[ -z "$CODESIGN_IDENTITY" ]] && /usr/bin/security find-identity -v -p codesigning 2>/dev/null | /usr/bin/grep -Fq "$LOCAL_CODESIGN_IDENTITY"; then
  CODESIGN_IDENTITY="$LOCAL_CODESIGN_IDENTITY"
fi
if [[ -z "$CODESIGN_IDENTITY" ]]; then
  CODESIGN_IDENTITY="-"
fi


clean_packaging_xattrs() {
  local path
  for path in \
    "$ROOT_DIR/packaging" \
    "$ROOT_DIR/dashboard-web/dist"; do
    if [[ -e "$path" ]]; then
      /usr/bin/xattr -cr "$path"
    fi
  done
  for path in "$ROOT_DIR/LICENSE" "$ROOT_DIR/THIRD_PARTY_NOTICES.md"; do
    if [[ -e "$path" ]]; then
      /usr/bin/xattr -c "$path"
    fi
  done
}

"$PYTHON_BIN" -m pip install --upgrade pip
"$PYTHON_BIN" -m pip install -r requirements-dev.txt

# 发行构建使用已提交图标；开发时再显式运行生成器。
npm --prefix dashboard-web ci --no-audit --no-fund
npm --prefix dashboard-web run test
npm --prefix dashboard-web run lint
npm --prefix dashboard-web run build
"$PYTHON_BIN" -m pytest -vv -o faulthandler_timeout=120 tests
"$PYTHON_BIN" scripts/check_licenses.py
node scripts/check_licenses.mjs
"$PYTHON_BIN" scripts/scan_secrets.py

clean_bundle_xattrs() {
  local attribute
  for attribute in \
    'com.apple.fileprovider.fpfs#P' \
    com.apple.ResourceFork \
    com.apple.FinderInfo; do
    /usr/bin/xattr -dr "$attribute" "$APP_PATH" 2>/dev/null || true
    /usr/bin/xattr -drs "$attribute" "$APP_PATH" 2>/dev/null || true
  done
}

sign_bundle() {
  local attempt
  /usr/bin/xattr -cr "$APP_PATH"
  /bin/sleep 1
  for attempt in 1 2 3 4 5; do
    clean_bundle_xattrs
    if /usr/bin/codesign --force --deep --sign "$CODESIGN_IDENTITY" "$APP_PATH"; then
      return 0
    fi
    /bin/sleep 1
  done
  printf '%s\n' "错误：清理 bundle xattr 后仍无法完成代码签名。" >&2
  return 1
}

clean_packaging_xattrs
# Preserve a requested verified stage even when it lives inside dist/build.
FFMPEG_REUSE_DIR=""
if [[ "${SJTU_FFMPEG_SKIP_BUILD:-0}" == 1 ]] && [[ -d "$SJTU_FFMPEG_STAGE" ]]; then
  "$PYTHON_BIN" scripts/verify_ffmpeg.py --stage "$SJTU_FFMPEG_STAGE"
  FFMPEG_REUSE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/sjtu-ffmpeg-reuse.XXXXXXXX")"
  mv "$SJTU_FFMPEG_STAGE" "$FFMPEG_REUSE_DIR/ffmpeg"
fi
rm -rf "$BUILD_DIR" "$DIST_DIR"
mkdir -p "$BUILD_DIR" "$DIST_DIR"
if [[ -n "$FFMPEG_REUSE_DIR" ]]; then
  mkdir -p "$(dirname "$SJTU_FFMPEG_STAGE")"
  mv "$FFMPEG_REUSE_DIR/ffmpeg" "$SJTU_FFMPEG_STAGE"
  rmdir "$FFMPEG_REUSE_DIR"
fi
# Build after cleaning; never let PyInstaller collect a wheel's FFmpeg.
bash scripts/build_ffmpeg.sh
PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR=1 \
  "$PYTHON_BIN" -m PyInstaller --noconfirm --clean \
    --workpath "$BUILD_DIR" --distpath "$DIST_DIR" packaging/desktop.spec

# The Desktop path may be managed by File Provider, which can recreate FinderInfo.
# Preserve a valid unsigned artifact only when no persistent signing identity is
# available; configured identities must either sign successfully or fail clearly.
/usr/bin/xattr -cr "$APP_PATH"
/bin/sleep 5
if [[ "$CODESIGN_IDENTITY" == "-" ]] && /usr/bin/xattr -lr "$APP_PATH" 2>/dev/null | /usr/bin/grep -E \
  'com\.apple\.(FinderInfo|ResourceFork)' >/dev/null; then
  /usr/bin/codesign --remove-signature "$APP_PATH" 2>/dev/null || true
  rm -rf "$APP_PATH/Contents/_CodeSignature"
  printf '%s\n' "提示：目标目录会恢复 FinderInfo；已保留未签名应用。"
else
  set +e
  sign_bundle
  sign_status=$?
  set -e
  if test "$sign_status" -eq 0; then
    /usr/bin/codesign --verify --deep --strict --verbose=2 "$APP_PATH"
    printf '已使用签名身份：%s\n' "$CODESIGN_IDENTITY"
  else
    /usr/bin/codesign --remove-signature "$APP_PATH" 2>/dev/null || true
    rm -rf "$APP_PATH/Contents/_CodeSignature"
    if [[ "$CODESIGN_IDENTITY" != "-" ]]; then
      printf '错误：无法使用签名身份 %s。\n' "$CODESIGN_IDENTITY" >&2
      exit 1
    fi
    printf '%s\n' "提示：ad-hoc 签名未完成；已保留未签名应用。"
  fi
fi

"$PYTHON_BIN" scripts/verify_macos_bundle.py "$APP_PATH"
"$PYTHON_BIN" scripts/verify_ffmpeg.py --bundle "$APP_PATH"
"$PYTHON_BIN" scripts/verify_office_bundle.py "$APP_PATH"
/usr/bin/plutil -lint "$APP_PATH/Contents/Info.plist"

printf '已生成并验证应用：%s\n' "$APP_PATH"
