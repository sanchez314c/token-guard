#!/bin/bash
# TokenGuard — Run from source on Linux
# Usage: ./run-source-linux.sh

set -e

cd "$(dirname "$0")"

# Check for node_modules in gui
if [ ! -d "gui/node_modules" ]; then
    echo "Installing dependencies..."
    (cd gui && npm install)
fi

# Run in dev mode (use local electron, NOT global npx cache)
echo "Starting TokenGuard..."
(cd gui && ./node_modules/.bin/electron . --no-sandbox)
