#!/usr/bin/env bash
# 构建 Token.app：SwiftPM 编译 → 渲染图标 → 组装 .app → 固定签名 → 同步钥匙串 ACL
# 用法: ./build.sh [--skip-acl]   （--skip-acl 跳过钥匙串 ACL 同步）
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="Token"
BUNDLE_ID="com.local.token.menu"
SKIP_ACL="${1:-}"

echo "==> swift build (release)"
swift build -c release --product TokenMenu

BIN=".build/release/TokenMenu"
APP="build/${APP_NAME}.app"
ICONSET="build/AppIcon.iconset"

echo "==> render icons"
rm -rf "$ICONSET" "$APP"
mkdir -p "$ICONSET" "$APP/Contents/MacOS" "$APP/Contents/Resources"
"$BIN" --render-icons "$ICONSET"

echo "==> build .icns"
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"

echo "==> assemble bundle"
cp "$BIN" "$APP/Contents/MacOS/${APP_NAME}"
cp Resources/Info.plist "$APP/Contents/Info.plist"

echo "==> codesign"
# 优先用本机固定的 Apple Development 身份签名：CDHash 稳定，钥匙串 ACL
# 只需授权一次（ad-hoc 签名每次构建 CDHash 都变，会导致每次重建后都弹授权框）。
IDENTITY="$(security find-identity -v -p codesigning 2>/dev/null | \
    grep '"Apple Development' | head -1 | sed 's/.*"\(.*\)"/\1/' || true)"
if [ -n "$IDENTITY" ]; then
    echo "   使用固定身份: $IDENTITY"
    codesign --force --deep -s "$IDENTITY" "$APP"
else
    echo "   未找到 Apple Development 身份，fallback 到 ad-hoc"
    codesign --force --deep -s - "$APP"
fi

echo "==> sync keychain ACL (TightenACL)"
# 钥匙串 ACL 中的 SecTrustedApplication 基于构建时的应用签名，重建后会变化；
# 构建后同步一次，应用读取令牌免弹窗（xctest 需要拥有该项访问权，详见测试注释）。
if [ "${SKIP_ACL}" = "--skip-acl" ]; then
    echo "   跳过（--skip-acl）"
else
    TOKEN_APP_PATH="$(pwd)/$APP" swift test --filter TightenACL 2>&1 | grep -E "ACL:.*update" || true
fi

echo ""
echo "构建完成: $APP"
echo "运行: open \"$(pwd)/$APP\""
echo "安装到应用程序: cp -R \"$(pwd)/$APP\" /Applications/"
