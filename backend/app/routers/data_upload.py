import io
import re

import pandas as pd
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..security import current_user, require_admin
from ..services import database
from ..services.duckdb_service import UPLOAD_PREFIX, QueryRejected, get_db_service

router = APIRouter(prefix="/api/data", tags=["data"], dependencies=[Depends(current_user)])

MAX_ROWS = 100_000
MAX_COLUMNS = 100


def upload_table_name(filename: str) -> str:
    """O prefixo impede que um upload sobrescreva as tabelas originais."""
    name = re.sub(r"[^a-z0-9]+", "_", filename.rsplit(".", 1)[0].lower()).strip("_")
    return UPLOAD_PREFIX + (name[:50] or "dados")


@router.post("/upload")
def upload_csv(file: UploadFile = File(...), admin: dict = Depends(require_admin)):
    filename = (file.filename or "")[:200]
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Apenas arquivos .csv são aceitos")
    try:
        frame = pd.read_csv(io.BytesIO(file.file.read()), nrows=MAX_ROWS + 1)
    except (ValueError, UnicodeDecodeError):  # inclui os erros de parsing do pandas
        raise HTTPException(status_code=400, detail="Não foi possível ler o CSV") from None
    if frame.empty:
        raise HTTPException(status_code=400, detail="O arquivo CSV está vazio")
    if len(frame) > MAX_ROWS or len(frame.columns) > MAX_COLUMNS:
        raise HTTPException(
            status_code=400, detail=f"Limite de {MAX_ROWS} linhas e {MAX_COLUMNS} colunas"
        )

    table = upload_table_name(filename)
    try:
        get_db_service().load_upload(table, frame)
    except QueryRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None

    columns = [str(c) for c in frame.columns]
    database.save_uploaded_dataset(filename, table, len(frame), ", ".join(columns), admin["email"])
    return {
        "message": f"Arquivo '{filename}' carregado com sucesso!",
        "table_name": table,
        "row_count": len(frame),
        "columns": columns,
    }


@router.get("/datasets")
def list_datasets():
    return {"datasets": database.get_uploaded_datasets()}


@router.get("/tables")
def list_all_tables():
    return {"tables": get_db_service().table_counts()}
