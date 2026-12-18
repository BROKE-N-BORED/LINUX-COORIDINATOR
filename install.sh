#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/pc-coordinator-app"
mkdir -p "$APP_DIR" "$HOME/.local/share/applications" "$HOME/.local/share/icons"
cp -r "$DIR/pc_coordinator" "$DIR/workflows" "$APP_DIR/"
cp "$DIR/run.sh" "$APP_DIR/run.sh"
cp "$DIR/icon.svg" "$APP_DIR/icon.svg"
cp "$DIR/icon.svg" "$HOME/.local/share/icons/pc-coordinator.svg"
chmod +x "$APP_DIR/run.sh"
cat > "$HOME/.local/share/applications/pc-coordinator.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PC Coordinator
Exec=$APP_DIR/run.sh
Icon=pc-coordinator
Categories=Utility;System;
Terminal=false
EOF
chmod +x "$HOME/.local/share/applications/pc-coordinator.desktop"
# verify the install actually imports before reporting success
if python3 -c "import sys; sys.path.insert(0, '$APP_DIR'); import pc_coordinator" 2>/dev/null; then
  echo "PC Coordinator installed. Open it from your applications menu."
else
  echo "Install copied files, but the program could not be verified with python3." >&2
  exit 1
fi
