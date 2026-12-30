import logging
from contextlib import asynccontextmanager

import redis
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import auth, bookings, conversations, operations, properties, public, records
from app.database import SessionLocal
from app.security import ensure_owner, require_owner
from app.services.common import DomainError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
# HTTP client logs would include private calendar links.
for name in ("httpx", "httpx2"):
    logging.getLogger(name).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI):
    with SessionLocal() as session:
        ensure_owner(session)
    yield


app = FastAPI(title="Property Management Assistant", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.exception_handler(DomainError)
def domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.exception_handler(redis.RedisError)
def redis_error(_: Request, __: redis.RedisError) -> JSONResponse:
    return JSONResponse({"detail": "A background service is unavailable. Try again shortly."}, status_code=503)


api = APIRouter(prefix="/api")
api.include_router(public.router)
api.include_router(auth.router)
private = APIRouter(dependencies=[Depends(require_owner)])
for router in (properties.router, bookings.router, conversations.router, operations.router, *records.routers):
    private.include_router(router)
api.include_router(private)
app.include_router(api)
