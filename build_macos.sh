#!/bin/zsh
set -euo pipefail

cd "$(dirname "$0")"

if [[ "${DAYBLOCK_USE_CURRENT_PYTHON:-0}" == "1" ]]; then
  PYTHON_BIN="${PYTHON_BIN:-python3}"
else
  BUILD_VENV="${DAYBLOCK_BUILD_VENV:-.venv-build}"
  python3 -m venv "$BUILD_VENV"
  source "$BUILD_VENV/bin/activate"
  PYTHON_BIN="python"
  "$PYTHON_BIN" -m pip install --upgrade pip
  "$PYTHON_BIN" -m pip install -r requirements-build.txt
fi

"$PYTHON_BIN" scripts/verify_licenses.py
"$PYTHON_BIN" -m unittest -v
iconutil -c icns assets/DayBlock.iconset -o assets/DayBlock.icns
"$PYTHON_BIN" -m PyInstaller --noconfirm --clean --windowed --name DayBlock \
  --osx-bundle-identifier com.dayblock.desktop \
  --icon "assets/DayBlock.icns" \
  --add-data "THIRD_PARTY_NOTICES.md:." --add-data "licenses:licenses" \
  --add-data "assets/dayblock-icon-256.png:assets" \
  --exclude-module numpy --exclude-module scipy --exclude-module pandas \
  --exclude-module matplotlib --exclude-module PIL --exclude-module lxml \
  --exclude-module openpyxl app.py

xattr -cr dist/DayBlock.app
codesign --force --deep --sign - --timestamp=none dist/DayBlock.app
codesign --verify --deep --strict --verbose=2 dist/DayBlock.app
file dist/DayBlock.app/Contents/MacOS/DayBlock
find dist/DayBlock.app/Contents/Resources -maxdepth 1 -name '*.icns' -print -quit | grep -q .
ditto -c -k --sequesterRsrc --keepParent dist/DayBlock.app dist/DayBlock-macOS.zip

echo "완료: dist/DayBlock.app, dist/DayBlock-macOS.zip"
