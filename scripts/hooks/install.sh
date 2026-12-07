#!/usr/bin/env bash
# Instala os hooks do Capsula no repositório local.
#
#   bash scripts/hooks/install.sh
#
# Usa core.hooksPath, então os hooks ficam versionados no repo — quem clonar
# roda este script uma vez e passa a ter a mesma proteção.

set -euo pipefail

RAIZ="$(git rev-parse --show-toplevel)"
DIR="$RAIZ/scripts/hooks"

chmod +x "$DIR/pre-commit" 2>/dev/null || true
git config core.hooksPath scripts/hooks

echo "hooks instalados (core.hooksPath = scripts/hooks)"
echo
echo "  pre-commit: valida sintaxe de .js, .py e <script> inline de .html"
echo "              antes de deixar o commit passar."
echo
echo "Para desinstalar:  git config --unset core.hooksPath"
echo "Para pular uma vez: git commit --no-verify"
