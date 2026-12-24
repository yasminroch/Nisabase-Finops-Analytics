from fastapi import APIRouter, Depends, HTTPException

from ..models.schemas import QueryRequest, QueryResponse
from ..security import query_user
from ..services.duckdb_service import QueryRejected, get_db_service

router = APIRouter(prefix="/api/queries", tags=["queries"], dependencies=[Depends(query_user)])


@router.post("/execute", response_model=QueryResponse)
def execute_query(request: QueryRequest):
    try:
        columns, rows, truncated = get_db_service().query(request.sql)
    except QueryRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return QueryResponse(columns=columns, rows=rows, row_count=len(rows), truncated=truncated)


@router.get("/tables")
def list_tables():
    return {"tables": get_db_service().tables()}


@router.get("/schema/{table_name}")
def get_table_schema(table_name: str):
    try:
        return {"table": table_name, "columns": get_db_service().describe(table_name)}
    except QueryRejected as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
