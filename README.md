# Rack Orquestator 🗄️

Aplicación web dockerizada para **monitorizar y editar un rack** de forma
interactiva. Dibuja tu rack (por defecto 10U), arrastra las piezas que tienes
(regleta/PDU, MiniPC, switch, cluster de 4 Raspberry Pi 4 sobre 2U, servidores,
paneles, bandejas o piezas genéricas) y edita cada elemento en vivo.

![rack](https://img.shields.io/badge/rack-10U-blue) ![docker](https://img.shields.io/badge/docker-compose-2496ED)

## Arquitectura

| Servicio  | Tecnología            | Función                                             |
|-----------|-----------------------|-----------------------------------------------------|
| `backend` | FastAPI + SQLite      | API REST y persistencia del rack y sus piezas       |
| `frontend`| nginx + HTML/CSS/JS   | Dibujo interactivo del rack (drag & drop) y proxy API |

El frontend hace de proxy inverso hacia el backend en `/api`, así que todo se
sirve desde el mismo origen (sin problemas de CORS). Los datos se guardan en un
volumen Docker (`rack-data`), por lo que persisten entre reinicios.

```
navegador ──▶ nginx (frontend :8080) ──/api/──▶ FastAPI (backend :8000) ──▶ SQLite (/data/rack.db)
```

## Puesta en marcha

Requisitos: Docker y Docker Compose.

```bash
docker compose up --build
```

Abre **http://localhost:8080**

Para cargar la configuración de ejemplo (regleta + switch + MiniPC + cluster de
4 RPi 4) pulsa el botón **"Ejemplo"** en la barra superior, o desde la terminal:

```bash
curl -X POST http://localhost:8080/api/seed
```

Parar y borrar (incluyendo los datos):

```bash
docker compose down -v
```

## Uso

- **Añadir piezas**: arrastra una pieza del panel izquierdo hasta la posición
  deseada del rack, o pulsa el botón `+`. Si el hueco está ocupado, la pieza se
  coloca en el primer espacio libre.
- **Editar**: haz clic en cualquier pieza (en el dibujo o en la lista de la
  derecha) para cambiar nombre, tipo, altura (U), posición, color, IP, número de
  puertos, estado (online/offline/aviso) y notas.
- **Eliminar**: dentro del editor de la pieza, botón *Eliminar*.
- **Tamaño del rack**: cambia el número de U arriba y pulsa *Guardar rack*.
- **Nodos independientes**: una pieza puede contener varios *nodos*, cada uno con
  su propio nombre e IP (p. ej. el cluster de 4 Raspberry Pi). El estado de la
  pieza se calcula agregando el de sus nodos (online / aviso / offline). Añade o
  quita nodos desde el editor de la pieza.
- **Monitorización por ping** (botón *◉ Monitorizar*): el backend hace ping ICMP
  (con reserva TCP a puertos comunes) a cada IP —incluidas las de los nodos— y
  actualiza el estado automáticamente. Marca *Auto* para repetirlo cada 15 s.
- **Crear piezas** (botón *＋ Crear pieza*): define un tipo de pieza propio
  (nombre, altura en U, color, puertos y nº de nodos) que se añade al catálogo.
  Los tipos creados se pueden borrar con la ✕ del catálogo.
- **Exportar / Importar**: descarga toda la configuración (rack + piezas + nodos
  + catálogo propio) como JSON, y vuelve a cargarla cuando quieras.
- **Resumen**: el panel derecho muestra ocupación, nº de piezas, cuántas están
  *online* e incidencias. El punto de color en cada pieza/nodo indica su estado.

## Piezas incluidas en el catálogo

- Regleta de rack (PDU) — 1U
- MiniPC — 1U
- Switch — 1U
- **4x Raspberry Pi 4 (2U)** — bandeja de 2U con **4 nodos independientes**, cada uno con su propia IP y estado
- Servidor (2U)
- Panel de parcheo — 1U
- Bandeja — 1U
- Pieza genérica — 1U (para cualquier equipo "promedio")
- …y las que tú crees con **＋ Crear pieza**

## API REST

| Método | Ruta                     | Descripción                                   |
|--------|--------------------------|-----------------------------------------------|
| GET    | `/api/rack`              | Rack + piezas instaladas (con sus nodos)      |
| PUT    | `/api/rack`              | Cambiar nombre / número de U                   |
| GET    | `/api/catalog`          | Catálogo de piezas (integradas + propias)     |
| POST   | `/api/catalog`          | Crear un tipo de pieza propio                 |
| DELETE | `/api/catalog/{kind}`   | Borrar un tipo de pieza propio                |
| POST   | `/api/pieces`           | Añadir pieza (con nodos opcionales)           |
| PUT    | `/api/pieces/{id}`      | Modificar pieza / sus nodos                   |
| DELETE | `/api/pieces/{id}`      | Quitar pieza                                  |
| POST   | `/api/ping`             | Hacer ping a todas las IPs y actualizar estado|
| POST   | `/api/pieces/{id}/ping` | Hacer ping solo a una pieza                   |
| GET    | `/api/export`           | Exportar toda la configuración (JSON)         |
| POST   | `/api/import`           | Importar una configuración (JSON)             |
| POST   | `/api/seed`             | Cargar configuración de ejemplo               |
| GET    | `/api/health`           | Healthcheck                                   |

El backend valida colisiones y que las piezas quepan dentro del rack.

> **Nota sobre el ping:** el contenedor hace ping a las IPs de tu LAN. En Docker
> Desktop (Mac/Windows) el tráfico ICMP saliente hacia la red local suele
> funcionar vía NAT; si en tu entorno se bloqueara, el backend recurre a una
> comprobación TCP a puertos comunes (22, 80, 443, 8080…) para detectar el host.

## Desarrollo local (sin Docker)

```bash
# Backend
cd backend
pip install -r requirements.txt
DB_PATH=./rack.db uvicorn main:app --reload --port 8000

# Frontend: sirve la carpeta y apunta el API al backend
cd ../frontend
# En index.html añade antes de app.js:  <script>window.RACK_API="http://localhost:8000/api"</script>
python -m http.server 8080
```
