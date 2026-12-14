#!/usr/bin/env bash
# ============================================================================
# Despliegue automatizado - P1 Control de Recursos con cgroups v2
# Uso (desde la raíz del repositorio en Ubuntu Server):
#     sudo bash scripts/setup.sh
# ============================================================================
set -euo pipefail

# Directorio raíz del repositorio (funciona aunque se llame desde otra ruta).
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="/opt/proyecto-so-p1"
SERVICE="cgroup-service"

echo "[1/6] Verificando que el sistema usa cgroups v2..."
if [ "$(stat -fc %T /sys/fs/cgroup)" != "cgroup2fs" ]; then
    echo "ERROR: /sys/fs/cgroup no es cgroups v2 (se requiere Ubuntu 22.04 o superior)."
    exit 1
fi
echo "      OK: $(cat /sys/fs/cgroup/cgroup.controllers)"

echo "[2/6] Instalando dependencias (python3, curl, ufw)..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3 curl ufw

echo "[3/6] Copiando el código a ${INSTALL_DIR}..."
sudo mkdir -p "${INSTALL_DIR}/src"
sudo cp -r "${REPO_DIR}/src/." "${INSTALL_DIR}/src/"
sudo chmod 755 "${INSTALL_DIR}/src/app.py"

echo "[4/6] Configurando firewall UFW (22, 3005, 3006)..."
sudo bash "${REPO_DIR}/scripts/firewall.sh"

echo "[5/6] Instalando y activando la unidad systemd..."
sudo cp "${REPO_DIR}/systemd/${SERVICE}.service" "/etc/systemd/system/${SERVICE}.service"
sudo systemctl daemon-reload
sudo systemctl enable "${SERVICE}"
sudo systemctl restart "${SERVICE}"

echo "[6/6] Verificando estado y endpoints..."
sleep 2
systemctl is-active "${SERVICE}"
curl -s http://localhost:3005/health; echo
curl -s http://localhost:3006/health; echo

echo ""
echo "Despliegue completado. Logs: journalctl -u ${SERVICE} -f"
