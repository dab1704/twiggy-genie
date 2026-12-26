"""The FastAPI app. Run it with:  uvicorn app.main:app"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session
from starlette.routing import Route

from app.db import get_session
from app.errors import AppError, add_error_handlers
from app.mcp_server import mcp, mcp_app
from app.routes_auth import router as auth_router
from app.routes_cart import router as cart_router
from app.routes_chat import router as chat_router
from app.routes_orders import router as orders_router
from app.routes_restaurants import router as restaurants_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():  # the MCP server needs this running (once per server object)
        yield


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
add_error_handlers(app)
app.include_router(auth_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(chat_router)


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
