#!/bin/bash
# Install script for namespace-reporter

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="${HOME}/bin"

# Create bin directory if it doesn't exist
mkdir -p "$INSTALL_DIR"

# Make script executable
chmod +x "${SCRIPT_DIR}/namespace_reporter.py"

# Create symlink
ln -sf "${SCRIPT_DIR}/namespace_reporter.py" "${INSTALL_DIR}/namespace-reporter"

echo "✅ Installed namespace-reporter to ${INSTALL_DIR}/namespace-reporter"

# Check if ~/bin is in PATH
if [[ ":$PATH:" != *":${INSTALL_DIR}:"* ]]; then
    echo "⚠️  ${INSTALL_DIR} is not in your PATH"
    echo "   Add this to your shell config:"
    echo "   export PATH=\"\$PATH:${INSTALL_DIR}\""
fi

echo ""
echo "Usage:"
echo "  namespace-reporter              # Summary view"
echo "  namespace-reporter detail <ns>  # Detailed namespace view"
echo "  namespace-reporter top          # Top namespaces by resources"
echo "  namespace-reporter --json       # JSON output"
