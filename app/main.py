"""The FastAPI app. Run it with:  uvicorn app.main:app"""
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.routing import Route

from app import genie_store
from app.db import get_session
from app.errors import AppError, add_error_handlers
from app.group import router as group_router
from app.ideas import router as ideas_router
from app.mcp_server import mcp, mcp_app
from app.routes_approvals import router as approvals_router
from app.routes_auth import router as auth_router
from app.routes_cart import router as cart_router
from app.routes_chat import router as chat_router
from app.routes_orders import router as orders_router
from app.routes_restaurants import router as restaurants_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await genie_store.make_new_tables()
    except Exception as error:
        print(f"Could not check the tables: {type(error).__name__}")
    try:
        await genie_store.free_old_locks()
    except Exception as error:  # the app must still start; the locks also end by themselves
        print(f"Could not free old chat locks: {type(error).__name__}")
    async with mcp.session_manager.run():  # the MCP server needs this running (once per server object)
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
add_error_handlers(app)
app.include_router(auth_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(chat_router)
app.include_router(approvals_router)
app.include_router(ideas_router)
app.include_router(group_router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    try:
        session.execute(text("SELECT 1"))  # a real database round trip
    except Exception:
        raise AppError("UNAVAILABLE", "Database is not reachable")
    return {"status": "ok"}


# The MCP server lives at /mcp. It is added as a route (not mounted at "/") so our JSON 404 errors keep working.
app.router.routes.append(Route("/mcp", endpoint=mcp_app))
app.router.routes.append(Route("/.well-known/oauth-protected-resource/mcp", endpoint=mcp_app))


# The website: built files from web/dist. Only "/" and "/assets" are used,
# so /api, /mcp and our JSON 404 errors stay exactly the same.
WEB = Path(__file__).resolve().parent.parent / "web" / "dist"
if WEB.exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def website():
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})
