#!/bin/sh
# Abre o Email. Usa o ambiente criado por instalar.sh, se existir.
cd "$(dirname "$0")" || exit 1
if [ -x .venv/bin/python ]; then exec .venv/bin/python main.py "$@"; else exec python3 main.py "$@"; fi
