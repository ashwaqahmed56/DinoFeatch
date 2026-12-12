#!/usr/bin/env bash
# One-command APK builder for WSL2 (Ubuntu) or Linux.
# Usage (from repo root inside WSL2/Ubuntu):
#   bash android/build_apk.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STAGE_DIR="$ROOT_DIR/build/android"

echo "[1/3] Staging DinoFetch Android source + arm64 binaries..."
python3 "$ROOT_DIR/android/prepare_android.py" --out "$STAGE_DIR"

echo "[2/3] Checking & patching Buildozer..."
if ! command -v buildozer >/dev/null 2>&1; then
  echo "buildozer not found. Install dependencies inside Ubuntu first:"
  echo "  sudo apt-get update && sudo apt-get install -y git zip unzip openjdk-17-jdk python3-pip python3-venv autoconf automake libtool pkg-config zlib1g-dev libncurses-dev cmake libffi-dev libssl-dev gettext lld patch patchelf"
  echo "  python3 -m venv ~/.buildozer-venv && source ~/.buildozer-venv/bin/activate"
  echo "  pip install --upgrade pip buildozer cython packaging"
  exit 1
fi
python3 "$ROOT_DIR/android/patch_buildozer.py"

echo "[3/3] Building debug APK (signed for direct sideloading)..."
cd "$STAGE_DIR"
buildozer -v android debug

mkdir -p "$ROOT_DIR/dist"
cp -f "$STAGE_DIR"/bin/*.apk "$ROOT_DIR/dist/"
echo "Done! APK copied to: $ROOT_DIR/dist/"
ls -lh "$ROOT_DIR"/dist/*.apk
