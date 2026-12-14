#!/usr/bin/env python3
"""
P1 - Microservicio de Control de Recursos con cgroups v2
=========================================================

Curso: Sistemas Operativos - UNAMBA (Ingeniería Informática y Sistemas)

Este daemon expone una API REST mínima (solo con la librería estándar de
Python) que permite limitar el consumo de CPU y memoria de procesos Linux
mediante la interfaz de archivos de **cgroups v2** montada en /sys/fs/cgroup.

Funcionamiento general:
  1. Al iniciar, crea (si no existe) el subgrupo /sys/fs/cgroup/suba_app y
     habilita en la raíz los controladores "cpu" y "memory" para que el
     subgrupo tenga los archivos cpu.max y memory.max.
  2. Levanta un servidor HTTP por cada puerto configurado (3005 y 3006), cada
     uno en su propio hilo, para atender a los dos proyectos que consumen el
     servicio (G5 Control Radial y G6 VolunTurno).
  3. Los clientes consultan el estado (GET /health, GET /status) o aplican
     límites y mueven procesos al subgrupo (POST /limits).

Endpoints:
  GET  /health  -> estado del servicio y límites actuales del subgrupo.
  GET  /status  -> métricas: loadavg, cpu.stat, memory.current, procesos.
  POST /limits  -> JSON {"cpu_max": "50000 100000", "memory_max": "268435456",
                         "pid": 1234, "proyecto": "G5"} (todos opcionales).

Requisitos: Linux con cgroups v2 (Ubuntu 22.04+), Python 3.8+ y permisos de
root (escribir en /sys/fs/cgroup requiere privilegios). Se ejecuta como
servicio systemd: ver systemd/cgroup-service.service.
"""

from __future__ import annotations  # permite anotaciones "str | None" en Python 3.8/3.9

import json
import os
import re
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --------------------------------------------------------------------------
# Configuración
# --------------------------------------------------------------------------

# Punto de montaje estándar de la jerarquía unificada de cgroups v2.
CGROUP_BASE = "/sys/fs/cgroup"

# Subgrupo propio donde se colocan los procesos a limitar.
SUBGROUP = os.path.join(CGROUP_BASE, "suba_app")

# Escucha en todas las interfaces para que otros equipos de la red accedan.
HOST = "0.0.0.0"

# 3005 -> G5 Control Radial | 3006 -> G6 VolunTurno
PORTS = [3005, 3006]

# Varios hilos (uno por petición y por puerto) pueden escribir en los mismos
# archivos del cgroup; el candado evita escrituras intercaladas.
LOCK = threading.Lock()

# cpu.max acepta "max" o "<cuota> [<periodo>]" en microsegundos.
# Ej.: "50000 100000" = 50 ms de CPU cada 100 ms = 50 % de un núcleo.
CPU_MAX_RE = re.compile(r"^(max|\d+)( \d+)?$")

# memory.max acepta "max" o un número de bytes (con sufijo K, M o G opcional).
MEMORY_MAX_RE = re.compile(r"^(max|\d+[KMG]?)$")


# --------------------------------------------------------------------------
# Utilidades sobre el sistema de archivos de cgroups
# --------------------------------------------------------------------------

def log(msg: str) -> None:
    """Escribe en stdout; systemd lo redirige a journald (journalctl -u ...)."""
    print(msg, flush=True)


def ensure_subgroup() -> None:
    """Crea el subgrupo y habilita los controladores cpu y memory.

    En cgroups v2 un controlador solo aparece en un cgroup hijo si está
    habilitado en el archivo cgroup.subtree_control de su padre. Escribir
    "+cpu" o "+memory" en ese archivo lo activa para los hijos.
    """
    # mkdir dentro de /sys/fs/cgroup crea un nuevo cgroup (el kernel genera
    # automáticamente sus archivos de interfaz: cgroup.procs, cpu.max, ...).
    os.makedirs(SUBGROUP, exist_ok=True)

    root_subtree = os.path.join(CGROUP_BASE, "cgroup.subtree_control")
    if os.path.exists(root_subtree):
        with open(root_subtree, "r", encoding="utf-8") as f:
            available = f.read().strip()
        for ctrl in ("cpu", "memory"):
            if ctrl in available:
                continue  # ya habilitado: no hace falta volver a escribir
            try:
                with open(root_subtree, "w", encoding="utf-8") as f:
                    f.write(f"+{ctrl}\n")
            except OSError as exc:
                # Puede fallar si no somos root o si el controlador no existe.
                log(f"[WARN] No se pudo habilitar el controlador {ctrl}: {exc}")


def read_file_safe(path: str) -> str | None:
    """Lee un archivo de interfaz del cgroup; devuelve None si no existe."""
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def write_file(path: str, value: str) -> None:
    """Escribe un valor en un archivo de interfaz del cgroup.

    El kernel valida el contenido: un valor inválido produce OSError (EINVAL),
    que se captura en el handler y se devuelve al cliente como error 500.
    """
    with open(path, "w", encoding="utf-8") as f:
        f.write(value.strip() + "\n")


# --------------------------------------------------------------------------
# Manejador HTTP
# --------------------------------------------------------------------------

class CgroupHandler(BaseHTTPRequestHandler):
    """Atiende las peticiones HTTP de ambos puertos."""

    def _send_json(self, status_code: int, payload: dict) -> None:
        """Serializa la respuesta a JSON y añade cabeceras CORS para que los
        frontends web de los otros grupos puedan consumir la API."""
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        """Respuesta a la petición "preflight" CORS de los navegadores."""
        self._send_json(200, {"status": "ok"})

    def do_GET(self) -> None:
        """GET /health y GET /status."""
        port_used = self.server.server_address[1]

        if self.path == "/health":
            # Se asegura de que el subgrupo exista (por si fue borrado).
            with LOCK:
                ensure_subgroup()
            self._send_json(
                200,
                {
                    "status": "ok",
                    "port": port_used,
                    "service": "P1 - Control de Recursos cgroups v2",
                    "subgroup": SUBGROUP,
                    "cpu_max": read_file_safe(os.path.join(SUBGROUP, "cpu.max")),
                    "memory_max": read_file_safe(os.path.join(SUBGROUP, "memory.max")),
                },
            )
            return

        if self.path == "/status":
            # Métricas leídas directamente de /proc y de los archivos del cgroup.
            self._send_json(
                200,
                {
                    "port": port_used,
                    "subgroup": SUBGROUP,
                    "loadavg": read_file_safe("/proc/loadavg"),
                    # cpu.stat: usage_usec, nr_throttled, throttled_usec, ...
                    "cpu_stat": read_file_safe(os.path.join(SUBGROUP, "cpu.stat")),
                    "memory_current": read_file_safe(os.path.join(SUBGROUP, "memory.current")),
                    "memory_max": read_file_safe(os.path.join(SUBGROUP, "memory.max")),
                    "cpu_max": read_file_safe(os.path.join(SUBGROUP, "cpu.max")),
                    # PIDs que actualmente pertenecen al subgrupo.
                    "procs": read_file_safe(os.path.join(SUBGROUP, "cgroup.procs")),
                },
            )
            return

        self._send_json(404, {"error": "Endpoint no encontrado"})

    def do_POST(self) -> None:
        """POST /limits: aplica cpu.max, memory.max y/o mueve un PID al subgrupo."""
        if self.path != "/limits":
            self._send_json(404, {"error": "Endpoint no encontrado"})
            return

        # Lectura del cuerpo de la petición según Content-Length.
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length) if length > 0 else b"{}"

        try:
            data = json.loads(raw_body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._send_json(400, {"error": "JSON inválido"})
            return
        if not isinstance(data, dict):
            self._send_json(400, {"error": "Se esperaba un objeto JSON"})
            return

        # Validación previa para devolver errores claros (400) en lugar de
        # depender solo del EINVAL del kernel.
        if data.get("cpu_max") and not CPU_MAX_RE.match(str(data["cpu_max"]).strip()):
            self._send_json(400, {"error": "cpu_max debe ser 'max' o '<cuota> <periodo>' (µs)"})
            return
        if data.get("memory_max") is not None and not MEMORY_MAX_RE.match(str(data["memory_max"]).strip()):
            self._send_json(400, {"error": "memory_max debe ser 'max' o bytes (ej. 268435456 o 256M)"})
            return

        applied = {}
        with LOCK:
            ensure_subgroup()
            try:
                # Límite de CPU: el planificador CFS "estrangula" (throttling)
                # al grupo cuando consume su cuota dentro del periodo.
                if "cpu_max" in data and data["cpu_max"]:
                    cpu_path = os.path.join(SUBGROUP, "cpu.max")
                    write_file(cpu_path, str(data["cpu_max"]))
                    applied["cpu_max"] = read_file_safe(cpu_path)

                # Límite de memoria: si el grupo lo supera y no puede
                # recuperar memoria, el kernel invoca al OOM killer.
                if "memory_max" in data and data["memory_max"] is not None:
                    mem_path = os.path.join(SUBGROUP, "memory.max")
                    write_file(mem_path, str(data["memory_max"]))
                    applied["memory_max"] = read_file_safe(mem_path)

                # Mover un proceso: escribir su PID en cgroup.procs lo migra
                # (junto con todos sus hilos) al subgrupo.
                if "pid" in data and data["pid"] is not None:
                    procs_path = os.path.join(SUBGROUP, "cgroup.procs")
                    write_file(procs_path, str(int(data["pid"])))
                    applied["pid_added"] = int(data["pid"])
            except (OSError, ValueError) as exc:
                self._send_json(500, {"error": f"Error al escribir en cgroups v2: {exc}"})
                return

        log(f"[LIMITS] puerto={self.server.server_address[1]} "
            f"proyecto={data.get('proyecto', 'general')} aplicado={applied}")
        self._send_json(
            200,
            {
                "message": "Límites actualizados",
                "port": self.server.server_address[1],
                "proyecto": data.get("proyecto", "general"),
                "applied": applied,
            },
        )

    def log_message(self, format: str, *args) -> None:
        """Silencia el log por defecto de cada petición (evita ruido en journald)."""
        return


# --------------------------------------------------------------------------
# Arranque del daemon
# --------------------------------------------------------------------------

def serve_on_port(port: int) -> None:
    """Crea un servidor HTTP multihilo en el puerto indicado y lo atiende."""
    server = ThreadingHTTPServer((HOST, port), CgroupHandler)
    log(f"Servicio cgroups v2 escuchando en http://{HOST}:{port}")
    server.serve_forever()


def main() -> None:
    """Prepara el cgroup y lanza un hilo servidor por cada puerto."""
    if not os.path.isfile(os.path.join(CGROUP_BASE, "cgroup.controllers")):
        log("[ERROR] cgroups v2 no está montado en /sys/fs/cgroup")
        sys.exit(1)

    ensure_subgroup()

    threads = []
    for p in PORTS:
        # daemon=True: los hilos terminan cuando termina el proceso principal
        # (por ejemplo, al hacer systemctl stop).
        t = threading.Thread(target=serve_on_port, args=(p,), daemon=True)
        t.start()
        threads.append(t)

    # El hilo principal espera indefinidamente a los servidores.
    for t in threads:
        t.join()


if __name__ == "__main__":
    main()
