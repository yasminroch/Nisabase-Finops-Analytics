from fastapi import APIRouter, Depends

from ..security import current_user
from ..services.duckdb_service import get_db_service

router = APIRouter(
    prefix="/api/dashboard", tags=["dashboard"], dependencies=[Depends(current_user)]
)

LICENSES_CONTRACTED = 300  # valor fictício, coerente com scripts/generate_data.py


def _data(sql: str) -> dict:
    return {"data": get_db_service().records(sql)}


@router.get("/metrics")
def get_metrics():
    db = get_db_service()
    users = db.records(
        "SELECT COUNT(*) AS total, COUNT(*) FILTER (is_active = 'true') AS active FROM dim_users"
    )[0]
    cost = db.records(
        "SELECT valor_clean FROM contract_costs WHERE valor_clean > 0 "
        "ORDER BY data_parsed DESC LIMIT 1"
    )
    current_cost = cost[0]["valor_clean"] if cost else 0
    return {
        "total_users": users["total"],
        "active_users": users["active"],
        "idle_users": users["total"] - users["active"],
        "total_cost_current_month": f"R$ {current_cost:,.2f}",
        "licenses_contracted": LICENSES_CONTRACTED,
    }


@router.get("/cost-trend")
def get_cost_trend():
    return _data("""
        SELECT STRFTIME(data_parsed, '%Y-%m') AS month, valor_clean AS cost
        FROM contract_costs WHERE valor_clean > 0 ORDER BY data_parsed
    """)


@router.get("/users-by-department")
def get_users_by_department():
    return _data("""
        SELECT COALESCE(NULLIF(department, 'N/A'), 'Sem departamento') AS department,
               COUNT(*) AS user_count,
               COUNT(*) FILTER (is_active = 'true') AS active_count
        FROM dim_users GROUP BY 1 ORDER BY user_count DESC, 1 LIMIT 15
    """)


@router.get("/users-by-cost-center")
def get_users_by_cost_center():
    return _data("""
        SELECT cost_center, COUNT(*) AS user_count,
               COUNT(*) FILTER (is_active = 'true') AS active_count
        FROM dim_users WHERE cost_center != 'N/A'
        GROUP BY 1 ORDER BY user_count DESC, 1 LIMIT 15
    """)


@router.get("/idle-users")
def get_idle_users():
    return _data("""
        SELECT metabase_user_id, department, cost_center, job_title, last_login, joined_at
        FROM dim_users WHERE is_active = 'true' AND last_login IS NULL
        ORDER BY joined_at LIMIT 30
    """)


@router.get("/activity-timeline")
def get_activity_timeline():
    return _data("""
        SELECT STRFTIME(date_parsed, '%Y-%m') AS month,
               COUNT(*) AS total_events,
               SUM(viewed_dashboard)::BIGINT AS dashboard_views,
               SUM(viewed_card)::BIGINT AS card_views,
               COUNT(DISTINCT metabase_user_id) AS unique_users
        FROM user_activity GROUP BY 1 ORDER BY 1
    """)


@router.get("/top-active-users")
def get_top_active_users():
    return _data("""
        SELECT a.metabase_user_id, u.department, u.cost_center,
               COUNT(*) AS activity_days,
               SUM(a.viewed_dashboard)::BIGINT AS dashboards_viewed,
               SUM(a.viewed_card)::BIGINT AS cards_viewed
        FROM user_activity a LEFT JOIN dim_users u USING (metabase_user_id)
        GROUP BY 1, 2, 3 ORDER BY activity_days DESC, 1 LIMIT 20
    """)
