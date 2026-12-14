#!/usr/bin/env bash
# ============================================================================
# Desinstalación del P1 (detiene el servicio y elimina archivos instalados).
# Uso: sudo bash scripts/uninstall.sh
# ============================================================================
set -u
sudo systemctl disable --now cgroup-service 2>/dev/null || true
sudo rm -f /etc/systemd/system/cgroup-service.service
sudo systemctl daemon-reload
sudo rm -rf /opt/proyecto-so-p1
# rmdir elimina el cgroup solo si ya no contiene procesos.
sudo rmdir /sys/fs/cgroup/suba_app 2>/dev/null || echo "Aviso: suba_app aún tiene procesos o no existe."
sudo ufw delete allow 3005/tcp || true
sudo ufw delete allow 3006/tcp || true
echo "P1 desinstalado."
