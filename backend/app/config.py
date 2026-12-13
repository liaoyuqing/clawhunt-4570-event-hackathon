"""运行期配置：只从环境变量读取，不在代码里保存口令。"""
import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@postgres:5432/event_hackathon",
)
DB_SCHEMA = os.environ.get("DB_SCHEMA", "evt4570")
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Asia/Shanghai")
DEFAULT_EVENT_CODE = os.environ.get("DEFAULT_EVENT_CODE", "EVT-HACK-2026")
