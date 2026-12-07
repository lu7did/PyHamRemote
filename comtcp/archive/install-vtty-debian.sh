#!/usr/bin/env bash
set -euo pipefail
[ "$(uname -s)" = Linux ] || exit 2
sudo apt-get update
sudo apt-get install -y git build-essential "linux-headers-$(uname -r)" python3-venv
repo=${1:-"$HOME/src/vtty"}
if [ ! -d "$repo/.git" ]; then mkdir -p "$(dirname "$repo")"; git clone https://github.com/anszom/vtty.git "$repo"; fi
cd "$repo"
git rev-parse HEAD
make
sudo make modules_install
sudo modprobe vtty
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=vtmx
sudo usermod -aG dialout "$(id -un)"
ls -l /dev/vtmx
printf '%s\n' 'Cierre y vuelva a iniciar sesión para aplicar dialout. Revise firma del módulo; no desactive Secure Boot.'
