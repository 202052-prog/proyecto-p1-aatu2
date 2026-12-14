#!/usr/bin/env bash
# ============================================================================
# Demostración en vivo: limitar un proceso que consume 100 % de CPU.
# Uso: sudo bash scripts/demo_cpu.sh [puerto]   (por defecto 3005)
# Mientras corre, observar en otra terminal: top -p <PID>
# ============================================================================
set -euo pipefail
PORT="${1:-3005}"
API="http://localhost:${PORT}"

# 1) Proceso "glotón": bucle infinito que consume un núcleo completo.
yes > /dev/null &
PID=$!
echo "Proceso de prueba (yes) iniciado con PID ${PID}"
trap 'kill ${PID} 2>/dev/null || true' EXIT

sleep 3
echo "CPU antes del límite:"
ps -o pid,pcpu,comm -p "${PID}"

# 2) Limitar al 20 % (20 ms cada 100 ms) y mover el proceso al subgrupo.
curl -s -X POST "${API}/limits" -H "Content-Type: application/json" \
     -d "{\"cpu_max\": \"20000 100000\", \"memory_max\": \"256M\", \"pid\": ${PID}, \"proyecto\": \"demo\"}"
echo

sleep 5
echo "CPU después del límite (debe rondar el 20 %):"
top -b -n 1 -p "${PID}" | tail -n 2

# 3) Evidencia del throttling registrada por el kernel.
echo "Estadísticas del cgroup:"
cat /sys/fs/cgroup/suba_app/cpu.stat

# 4) Restaurar el límite (sin restricción) para no afectar otras pruebas.
curl -s -X POST "${API}/limits" -H "Content-Type: application/json" \
     -d '{"cpu_max": "max"}' > /dev/null
echo "Límite de CPU restaurado a 'max'. Fin de la demo."
