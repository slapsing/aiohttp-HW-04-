import asyncio
import logging
import os
import threading
import time
import webbrowser

from aiohttp import web

try:
    import uvloop

    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
except Exception:
    pass

from routes import setup_routes
from newshub import NewsHub, NewsStore
from metrics import Metrics


@web.middleware
async def metrics_middleware(request: web.Request, handler):
    metrics: Metrics = request.app["metrics"]
    status = 500
    try:
        resp = await handler(request)
        if isinstance(resp, web.StreamResponse):
            status = resp.status
        else:
            status = 200
        return resp
    except web.HTTPException as ex:
        status = ex.status
        raise
    except Exception:
        status = 500
        raise
    finally:
        await metrics.inc_http(status)


async def on_startup(app: web.Application):
    logging.getLogger("aiohttp.server").info("Starting aio-news service")
    app["hub"] = NewsHub()
    app["store"] = NewsStore(maxlen=int(os.getenv("NEWS_MAXLEN", "50")))
    app["metrics"] = Metrics()


async def on_cleanup(app: web.Application):
    logging.getLogger("aiohttp.server").info("Shutting down aio-news service")
    hub: NewsHub = app["hub"]
    for ws in list(getattr(hub, "_clients", [])):
        try:
            await ws.close(code=1001, message="Server shutdown")
        except Exception:
            pass


def create_app() -> web.Application:
    app = web.Application(middlewares=[metrics_middleware])
    setup_routes(app)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


def _open_browser_soon(url: str, delay: float = 0.7) -> None:
    def _run():
        try:
            time.sleep(delay)
            webbrowser.open_new_tab(url)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))

    if os.getenv("OPEN_BROWSER", "1") != "0":
        _open_browser_soon(f"http://localhost:{port}/")

    web.run_app(create_app(), host=host, port=port)
