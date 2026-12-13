"""EVT-09 鉴权组件的本地桩：真实接入前用请求头模拟角色。

真实接入点见 README「对接点」：把 current_actor 换成 EVT-09 的 JWT 解析即可，
其余路由只依赖 Actor.id / Actor.role 两个字段。
"""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException


@dataclass
class Actor:
    id: str
    name: str
    role: str  # admin | organizer | judge | attendee


def current_actor(
    x_actor_id: str = Header(default="admin", alias="X-Actor-Id"),
    x_actor_name: str = Header(default="", alias="X-Actor-Name"),
    x_role: str = Header(default="admin", alias="X-Role"),
) -> Actor:
    return Actor(id=x_actor_id, name=x_actor_name or x_actor_id, role=x_role)


def admin_only(actor: Actor = Depends(current_actor)) -> Actor:
    if actor.role not in ("admin", "organizer"):
        raise HTTPException(status_code=403, detail={"code": "admin_required", "role": actor.role})
    return actor
