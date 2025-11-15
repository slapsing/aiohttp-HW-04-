import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import web, WSMsgType
from aiohttp.http_websocket import WSMessage

routes = web.RouteTableDef()
log = logging.getLogger("aiohttp.server")

BASE_DIR = Path(__file__).parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


@routes.get("/health")
async def health(_request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "ts": datetime.now(timezone.utc).isoformat()})


@routes.get("/favicon.ico")
async def favicon(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC_DIR / "favicon.svg")


@routes.get("/")
async def index(_request: web.Request) -> web.FileResponse:
    return web.FileResponse(TEMPLATES_DIR / "index.html")


@routes.get("/ws")
async def ws_handler(request: web.Request) -> web.StreamResponse:
    hub = request.app["hub"]

    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    await hub.register(ws)
    log.info("WS connected: %s", request.remote)

    await ws.send_json({
        "type": "system",
        "ts": datetime.now(timezone.utc).isoformat(),
        "text": "connected",
        "clients": hub.clients_count,
    })

    try:
        while not ws.closed:
            msg: WSMessage = await ws.receive()
            if msg.type == WSMsgType.TEXT:
                txt = msg.data.strip().lower() if isinstance(msg.data, str) else ""
                if txt == "ping":
                    await ws.send_json({"type": "pong", "ts": datetime.now(timezone.utc).isoformat()})
            elif msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
                break
    finally:
        await hub.unregister(ws)
        log.info("WS disconnected: %s", request.remote)
    return ws


@routes.get("/news")
async def list_news(request: web.Request) -> web.Response:
    store = request.app["store"]
    try:
        limit = int(request.query.get("limit", "50"))
    except ValueError:
        limit = 50
    limit = max(1, min(limit, 200))
    items = await store.list(limit=limit)
    return web.json_response({"data": items, "count": len(items)})


@routes.post("/news")
async def post_news(request: web.Request) -> web.Response:
    store = request.app["store"]
    hub = request.app["hub"]
    metrics = request.app["metrics"]

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    title = str(payload.get("title", "")).strip()
    text = str(payload.get("text", "")).strip()
    if not title or not text:
        return web.json_response({"error": "title and text are required"}, status=400)
    if len(title) > 200 or len(text) > 4000:
        return web.json_response({"error": "too long"}, status=413)

    msg = await store.add(title=title, text=text)
    await metrics.inc_news(msg["ts"])

    await hub.broadcast(msg)
    await hub.broadcast({
        "type": "event",
        "kind": "post_news",
        "status": 201,
        "id": msg["id"],
        "ts": msg["ts"],
        "title": title,
    })
    return web.json_response(msg, status=201)


@routes.get("/metrics")
async def get_metrics(request: web.Request) -> web.Response:
    hub = request.app["hub"]
    store = request.app["store"]
    metrics = request.app["metrics"]

    snap = await metrics.snapshot()
    snap.update({
        "clients": hub.clients_count,
        "in_memory": await store.count(),
        "now": datetime.now(timezone.utc).isoformat(),
    })
    by = snap.get("http_by_status", {})
    s2 = sum(v for k, v in by.items() if 200 <= int(k) < 300)
    s4 = sum(v for k, v in by.items() if 400 <= int(k) < 500)
    s5 = sum(v for k, v in by.items() if 500 <= int(k) < 600)
    snap["http_grouped"] = {"2xx": s2, "4xx": s4, "5xx": s5}
    return web.json_response(snap)


@routes.get("/debug/files")
async def debug_files(_request: web.Request) -> web.Response:
    def info(p: Path):
        try:
            return {
                "exists": p.exists(),
                "path": str(p.resolve()),
                "size": p.stat().st_size if p.exists() else None,
                "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime)) if p.exists() else None,
            }
        except Exception as e:
            return {"exists": False, "error": str(e)}

    return web.json_response({
        "BASE_DIR": str(BASE_DIR.resolve()),
        "TEMPLATES_DIR": str(TEMPLATES_DIR.resolve()),
        "STATIC_DIR": str(STATIC_DIR.resolve()),
        "files": {
            "index.html": info(TEMPLATES_DIR / "index.html"),
            "static/app.js": info(STATIC_DIR / "app.js"),
            "static/app.css": info(STATIC_DIR / "app.css"),
            "static/favicon.svg": info(STATIC_DIR / "favicon.svg"),
        }
    })


def setup_routes(app: web.Application) -> None:
    app.add_routes(routes)
    app.router.add_static("/static/", path=str(STATIC_DIR), name="static")
