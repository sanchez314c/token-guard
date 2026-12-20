#!/bin/bash
# TokenGuard — Run from source on Linux
# Usage: ./run-source-linux.sh [gui|cli|both]
#   gui  — launch Electron dashboard (default)
#   cli  — install Python CLI into .venv and print usage
#   both — install CLI + launch GUI

set -e

cd "$(dirname "$0")"

MODE="${1:-gui}"

setup_python() {
    if [ ! -d ".venv" ]; then
        echo "Creating Python virtual environment..."
        python3 -m venv .venv
    fi
    source .venv/bin/activate
    if ! .venv/bin/tokenguard --help >/dev/null 2>&1; then
        echo "Installing tokenguard into .venv..."
        pip install -e . --quiet
    fi
}

setup_gui() {
    if [ ! -d "gui/node_modules" ]; then
        echo "Installing GUI dependencies..."
        (cd gui && npm install)
    fi
}

launch_gui() {
    echo "Starting TokenGuard GUI..."
    (cd gui && ./node_modules/.bin/electron . --no-sandbox)
}

case "$MODE" in
    gui)
        setup_gui
        launch_gui
        ;;
    cli)
        setup_python
        echo "TokenGuard CLI installed. Activate with: source .venv/bin/activate"
        .venv/bin/tokenguard help
        ;;
    both)
        setup_python
        setup_gui
        launch_gui
        ;;
    *)
        echo "Usage: ./run-source-linux.sh [gui|cli|both]"
        exit 1
        ;;
esac
