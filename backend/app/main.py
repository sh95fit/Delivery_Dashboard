import os

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.gzip import GZipMiddleware   # [P8-b-2c]
from fastapi.openapi.utils import get_openapi
from app.permissions import PermissionMiddleware

from app.routers import (
    auth_routes, control_exclude_routes, delivery_routes, health_routes,
    fuel_routes, incentive_routes, internal_target_routes, logistics_routes, manager_routes, me_routes, revenue_routes,
    routes_routes, status_routes, vehicle_routes, worker_routes, worklog_routes, permission_admin_routes, user_routes, refund_reason_routes, sales_routes, analysis_routes, sim_routes,
)

app = FastAPI(title="Delivery Dashboard API", version="0.4.0")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("APP_SECRET", "dev-secret-change-me"),
    max_age=60 * 60 * 24 * 7,
)

app.add_middleware(PermissionMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=2048)   # [P8-b-2c] 지도 응답(약 1MB) 압축 — 가장 바깥
app.include_router(permission_admin_routes.router)
app.include_router(user_routes.router)
app.include_router(health_routes.router)
app.include_router(auth_routes.router)
app.include_router(me_routes.router)
app.include_router(delivery_routes.router)
app.include_router(revenue_routes.router)
app.include_router(refund_reason_routes.router)
app.include_router(sales_routes.router)
app.include_router(analysis_routes.router)   # [P8-a-1]
app.include_router(sim_routes.router)   # [P9-1]
app.include_router(status_routes.router)
app.include_router(incentive_routes.router)
app.include_router(routes_routes.router)
app.include_router(internal_target_routes.router)
app.include_router(manager_routes.router)
app.include_router(vehicle_routes.router)
app.include_router(worker_routes.router)
app.include_router(worklog_routes.router)
app.include_router(logistics_routes.router)
app.include_router(fuel_routes.router)
app.include_router(control_exclude_routes.router)

def _custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    schema["servers"] = [{"url": "/api"}]
    schema.setdefault("components", {})
    schema["components"]["securitySchemes"] = {
        "InternalToken": {
            "type": "apiKey",
            "in": "header",
            "name": "X-Internal-Token",
            "description": "서버 .env의 INTERNAL_API_TOKEN 값 입력",
        }
    }
    for path in schema["paths"].values():
        for op in path.values():
            op.setdefault("security", []).append({"InternalToken": []})
    app.openapi_schema = schema
    return schema


app.openapi = _custom_openapi
