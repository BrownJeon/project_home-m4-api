"""읽기 전용 관측 경로 (task-006). X-Observer-Token 으로만 열린다(관리자 토큰 불가).

응답에 키 원문·키 미리보기·KB 컬렉션 이름을 담지 않는다. 키는 key_id(sha256 앞 12자)로만 표시.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from redis.exceptions import RedisError

from .. import metering
from ..auth import require_observer
from ..store import daily_calls_by_key_id, list_keys_for_observer

TOP_ROUTES_PER_KEY = 5
SUMMARY_DAYS = 7


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    prefix="/observe",
    dependencies=[Depends(_no_store), Depends(require_observer)],
)


def _redis_unavailable(exc: RedisError) -> HTTPException:
    return HTTPException(
        status_code=503,
        detail="metrics store unavailable",
        headers={"Cache-Control": "no-store"},
    )


def _day_list(n: int) -> list[str]:
    today = datetime.now(timezone.utc).date()
    return [(today - timedelta(days=i)).isoformat() for i in range(n)]


def _totals(rows: list[dict]) -> dict:
    by_class: Counter = Counter()
    for r in rows:
        by_class[r["status_class"]] += r["count"]
    total = sum(by_class.values())
    e5, e4, rl = by_class["5xx"], by_class["4xx"], by_class["429"]
    return {
        "total": total,
        "by_class": dict(sorted(by_class.items())),
        "errors_5xx": e5,
        "errors_4xx": e4,
        "rate_limited_429": rl,
        "error_rate": round(e5 / total, 4) if total else 0.0,
        "client_error_rate": round(e4 / total, 4) if total else 0.0,
    }


@router.get("/keys")
async def observe_keys():
    try:
        return {"keys": await list_keys_for_observer()}
    except RedisError as exc:
        raise _redis_unavailable(exc) from exc


@router.get("/usage")
async def observe_usage(days: int = Query(default=7, ge=1, le=90)):
    day_list = _day_list(days)
    try:
        per_day = await metering.read_days(day_list)
        calls = await daily_calls_by_key_id(day_list)
    except RedisError as exc:
        raise _redis_unavailable(exc) from exc
    daily = []
    for d in day_list:
        routes = [
            {
                "key_id": r["key_id"],
                "route": r["route"],
                "status_class": r["status_class"],
                "count": r["count"],
                "avg_ms": round(r["total_ms"] / r["count"], 1) if r["count"] else 0.0,
                "max_ms": r["max_ms"],
            }
            for r in per_day[d]
        ]
        daily.append({"date": d, "routes": routes, "calls_by_key": calls[d]})
    return {
        "timezone": "UTC",
        "days": days,
        "from": day_list[-1],
        "to": day_list[0],
        "daily": daily,
    }


@router.get("/summary")
async def observe_summary():
    day_list = _day_list(SUMMARY_DAYS)
    try:
        per_day = await metering.read_days(day_list)
    except RedisError as exc:
        raise _redis_unavailable(exc) from exc
    week_rows = [r for d in day_list for r in per_day[d]]

    route_counts: dict[str, Counter] = defaultdict(Counter)
    for r in week_rows:
        route_counts[r["key_id"]][r["route"]] += r["count"]
    top = {
        key_id: [
            {"route": route, "count": n}
            for route, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_ROUTES_PER_KEY]
        ]
        for key_id, c in sorted(route_counts.items())
    }
    return {
        "timezone": "UTC",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "today": {"date": day_list[0], **_totals(per_day[day_list[0]])},
        "last_7_days": {"from": day_list[-1], "to": day_list[0], **_totals(week_rows)},
        "top_routes_by_key": top,
    }
