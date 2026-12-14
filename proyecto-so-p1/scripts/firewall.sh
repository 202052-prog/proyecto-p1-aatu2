#!/usr/bin/env bash
# ============================================================================
# Reglas de firewall (UFW) para el P1 - Control de Recursos con cgroups v2
# Uso: sudo bash scripts/firewall.sh
# ============================================================================
set -euo pipefail

# Política por defecto: bloquear lo entrante, permitir lo saliente.
sudo ufw default deny incoming
sudo ufw default allow outgoing

# SSH primero, para no perder el acceso remoto al servidor al activar UFW.
sudo ufw allow 22/tcp comment 'SSH administracion'

# Puertos del microservicio.
sudo ufw allow 3005/tcp comment 'P1 cgroups - G5 Control Radial'
sudo ufw allow 3006/tcp comment 'P1 cgroups - G6 VolunTurno'

# Activa el firewall sin pedir confirmación interactiva.
sudo ufw --force enable

sudo ufw status verbose
