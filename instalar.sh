#!/bin/sh
# Instala o Email: cria um ambiente isolado (.venv), instala as bibliotecas e cria o atalho no menu.
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Falta o Python 3. No Ubuntu/Debian: sudo apt install python3 python3-venv python3-pip"; exit 1
fi
if ! python3 -c "import venv, ensurepip" >/dev/null 2>&1; then
  echo "Falta o modulo venv. No Ubuntu/Debian: sudo apt install python3-venv"; exit 1
fi
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements.txt
chmod +x iniciar.sh
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/email-rodsoft.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Email
Comment=Cliente de e-mail para contas Gmail
Exec=$DIR/iniciar.sh
Path=$DIR
Icon=$DIR/app/icone.png
Terminal=false
Categories=Network;Email;
EOF
if ! .venv/bin/python -c "from PySide6.QtWebEngineWidgets import QWebEngineView" >/dev/null 2>&1; then
  echo
  echo "ATENCAO: faltam bibliotecas do sistema para o visualizador de e-mail. Instale e rode este script de novo:"
  echo "  Ubuntu/Debian: sudo apt install libnss3 libnspr4 libxkbcommon-x11-0 libxcb-cursor0 libasound2t64 libxcomposite1 libxdamage1 libxrandr2 libxtst6 libgbm1"
  echo "  Fedora:        sudo dnf install nss nspr libxkbcommon-x11 xcb-util-cursor alsa-lib libXcomposite libXdamage libXrandr libXtst mesa-libgbm"
  echo "  Arch:          sudo pacman -S nss nspr libxkbcommon-x11 xcb-util-cursor alsa-lib libxcomposite libxdamage libxrandr libxtst mesa"
  echo
fi
echo
echo "Pronto. Abra pelo menu de aplicativos (Email) ou com: $DIR/iniciar.sh"
