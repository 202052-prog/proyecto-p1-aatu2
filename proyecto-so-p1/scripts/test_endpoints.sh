#!/usr/bin/env bash
# ============================================================================
# Pruebas rápidas de todos los endpoints en ambos puertos.
# Uso: bash scripts/test_endpoints.sh [host]   (por defecto localhost)
# ============================================================================
set -u
HOST="${1:-localhost}"

for PORT in 3005 3006; do
    echo "================ Puerto ${PORT} ================"
    echo "--> GET /health"
    curl -s "http://${HOST}:${PORT}/health"; echo
    echo "--> GET /status"
    curl -s "http://${HOST}:${PORT}/status"; echo
    echo "--> POST /limits (cpu 50 %, memoria 256 MB)"
    curl -s -X POST "http://${HOST}:${PORT}/limits" -H "Content-Type: application/json" \
         -d '{"cpu_max": "50000 100000", "memory_max": "268435456", "proyecto": "prueba"}'; echo
    echo "--> POST /limits con valor inválido (espera 400)"
    curl -s -o /dev/null -w "HTTP %{http_code}\n" -X POST "http://${HOST}:${PORT}/limits" \
         -H "Content-Type: application/json" -d '{"cpu_max": "abc"}'
    echo "--> GET /noexiste (espera 404)"
    curl -s -o /dev/null -w "HTTP %{http_code}\n" "http://${HOST}:${PORT}/noexiste"
done
