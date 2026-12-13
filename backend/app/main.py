"""FastAPI 入口：/api/v1 接口 + 前端构建产物静态托管。"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .routers import content, review, scores

app = FastAPI(
    title="线下活动管理系统 · 赛事板块（EVT-08）",
    description="黑客松项目与评审：项目与 Demo 验证、人工成绩、在线评分、市集与终选。",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

api = APIRouter(prefix="/api/v1")
api.include_router(content.router)
api.include_router(scores.router)
api.include_router(review.router)


@api.get("/health")
def health():
    return {"status": "ok", "service": "evt-08-hackathon-review"}


app.include_router(api)

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse({"detail": "not found"}, status_code=404)
    index = DIST / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(
        {"detail": "前端尚未构建：先在 frontend 下执行 npm run build，或直接访问 /api/v1/openapi.json"},
        status_code=200,
    )
