# P1 - Control de Recursos con cgroups v2

**Universidad Nacional Micaela Bastidas de Apurímac** · Escuela Profesional de Ingeniería Informática y Sistemas
**Curso:** Sistemas Operativos · **Docente:** Ing. Virgilio Martinez Duran · Abancay 2026

**Integrantes:**
- Jhojan Javier Huaman Molina
- Emerzon Delgado Huamani
- Kevin Leandro Rivero Huillcapuma

---

## 1. Descripción

Microservicio/daemon en **Python 3** (solo librería estándar) que se ejecuta como servicio **systemd** en Ubuntu Server y permite **limitar CPU y memoria de procesos Linux** mediante la interfaz de archivos de **cgroups v2** (`/sys/fs/cgroup`).

El servicio crea el subgrupo `/sys/fs/cgroup/suba_app` y expone una API REST en dos puertos:

| Puerto | Proyecto consumidor |
|--------|---------------------|
| `3005` | G5 – Control Radial |
| `3006` | G6 – VolunTurno     |

```
 Cliente (curl / frontend G5, G6)
            │ HTTP JSON
            ▼
 ┌───────────────────────────┐      escribe/lee      ┌──────────────────────────────┐
 │ cgroup-service (systemd)  │ ────────────────────▶ │ /sys/fs/cgroup/suba_app/      │
 │ src/app.py  :3005 :3006   │                       │  cpu.max  memory.max          │
 └───────────────────────────┘                       │  cgroup.procs  cpu.stat       │
            ▲ UFW: 22, 3005, 3006                     └──────────────────────────────┘
                                                                 │ el kernel aplica
                                                                 ▼ los límites
                                                      procesos movidos al subgrupo
```

## 2. Estructura del repositorio

```
proyecto-so-p1/
├── src/app.py                       # Código del daemon (comentado)
├── systemd/cgroup-service.service   # Unidad systemd (con límites cgroups propios y hardening)
├── scripts/
│   ├── setup.sh                     # Despliegue automatizado
│   ├── firewall.sh                  # Reglas UFW
│   ├── test_endpoints.sh            # Pruebas de todos los endpoints
│   ├── demo_cpu.sh                  # Demostración en vivo del límite de CPU
│   └── uninstall.sh                 # Desinstalación
├── docs/Informe_Tecnico_P1_cgroups.pdf
├── slides/Sustentacion_P1_cgroups.pptx (+ .pdf)
└── README.md
```

## 3. Requisitos

- Ubuntu Server **22.04 o 24.04** (usa cgroups v2 por defecto).
- Python **3.8+** (`python3`), `curl`, `ufw` (el `setup.sh` los instala).
- Usuario con `sudo`.

Comprobar que el sistema usa cgroups v2:

```bash
stat -fc %T /sys/fs/cgroup      # debe mostrar: cgroup2fs
cat /sys/fs/cgroup/cgroup.controllers   # debe incluir: cpu memory
```

## 4. Despliegue (comandos exactos)

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/241208-lab/proyecto-so-p1.git
cd proyecto-so-p1
sudo bash scripts/setup.sh
```

`setup.sh` realiza: verificación de cgroups v2 → instalación de dependencias → copia a `/opt/proyecto-so-p1` → firewall UFW → instalación y arranque de la unidad systemd → prueba de `/health`.

### Despliegue manual (paso a paso)

```bash
sudo mkdir -p /opt/proyecto-so-p1/src
sudo cp -r src/. /opt/proyecto-so-p1/src/
sudo bash scripts/firewall.sh
sudo cp systemd/cgroup-service.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now cgroup-service
```

## 5. Verificar el estado del servicio

```bash
systemctl status cgroup-service          # debe decir: active (running)
journalctl -u cgroup-service -f          # logs en tiempo real
sudo ss -tlnp | grep -E '3005|3006'      # puertos escuchando
sudo ufw status verbose                  # reglas de firewall
systemd-cgls -u cgroup-service.service   # cgroup del propio daemon
systemctl show cgroup-service -p CPUQuotaPerSecUSec -p MemoryMax
ls /sys/fs/cgroup/suba_app               # archivos del subgrupo creado
```

## 6. API y pruebas de endpoints

| Método | Ruta      | Descripción |
|--------|-----------|-------------|
| GET    | `/health` | Estado del servicio y límites actuales (`cpu_max`, `memory_max`). |
| GET    | `/status` | Métricas: `loadavg`, `cpu.stat`, `memory.current`, procesos del subgrupo. |
| POST   | `/limits` | Aplica `cpu_max`, `memory_max` y/o mueve un `pid` al subgrupo. |

Formato de valores:
- `cpu_max`: `"max"` o `"<cuota> <periodo>"` en microsegundos. `"50000 100000"` = 50 % de una CPU.
- `memory_max`: `"max"`, bytes (`"268435456"`) o con sufijo (`"256M"`).

```bash
# Salud (puertos 3005 y 3006)
curl http://localhost:3005/health
curl http://localhost:3006/health

# Métricas
curl http://localhost:3005/status

# Aplicar límites: 50 % CPU y 256 MB de RAM
curl -X POST http://localhost:3005/limits \
     -H "Content-Type: application/json" \
     -d '{"cpu_max": "50000 100000", "memory_max": "268435456", "proyecto": "G5"}'

# Mover un proceso al subgrupo limitado
curl -X POST http://localhost:3006/limits \
     -H "Content-Type: application/json" \
     -d '{"pid": 1234, "proyecto": "G6"}'

# Quitar límites
curl -X POST http://localhost:3005/limits \
     -H "Content-Type: application/json" \
     -d '{"cpu_max": "max", "memory_max": "max"}'
```

Desde otra máquina de la red, reemplazar `localhost` por la IP del servidor (`ip a`).

Pruebas automáticas y demostración:

```bash
bash scripts/test_endpoints.sh            # prueba todos los endpoints en ambos puertos
sudo bash scripts/demo_cpu.sh             # proceso al 100 % de CPU → limitado al 20 %
```

Respuestas de error: `400` (JSON o valores inválidos), `404` (ruta inexistente), `500` (el kernel rechazó la escritura, p. ej. PID inexistente).

## 7. Verificar que el kernel aplica los límites

```bash
cat /sys/fs/cgroup/suba_app/cpu.max          # ej.: 50000 100000
cat /sys/fs/cgroup/suba_app/memory.max       # ej.: 268435456
cat /sys/fs/cgroup/suba_app/cgroup.procs     # PIDs dentro del subgrupo
grep throttled /sys/fs/cgroup/suba_app/cpu.stat   # nr_throttled > 0 = límite actuando
```

Resultado obtenido en nuestras pruebas (`demo_cpu.sh`): el proceso `yes` pasó de **100 %** a **~18 %** de CPU con `cpu_max = "20000 100000"`, y `cpu.stat` registró `nr_throttled 43`.

## 8. Configuración nativa de Linux utilizada

- **systemd** (`systemd/cgroup-service.service`): `Restart=always`, logs a journald, y límites cgroups para el propio daemon (`CPUQuota=20%`, `MemoryMax=128M`, `TasksMax=64`) más hardening (`NoNewPrivileges`, `PrivateTmp`, `ProtectHome`).
- **cgroups v2**: subgrupo `suba_app` con controladores `cpu` y `memory`.
- **UFW** (`scripts/firewall.sh`): deny incoming por defecto; permite 22, 3005 y 3006.

## 9. Operación

```bash
sudo systemctl restart cgroup-service
sudo systemctl stop cgroup-service
sudo bash scripts/uninstall.sh            # desinstalar todo
```

## 10. Solución de problemas

| Síntoma | Causa / solución |
|---------|------------------|
| `stat` no muestra `cgroup2fs` | Sistema con cgroups v1: usar Ubuntu 22.04+ o arrancar con `systemd.unified_cgroup_hierarchy=1`. |
| `curl` no responde desde otra PC | Revisar `sudo ufw status` y la IP del servidor. |
| Error 500 al enviar `pid` | El PID no existe; verificar con `ps -p <PID>`. |
| No existe `cpu.max` en `suba_app` | El controlador `cpu` no se habilitó: `cat /sys/fs/cgroup/cgroup.subtree_control`. |
| El servicio no arranca | `journalctl -u cgroup-service -n 50` |
