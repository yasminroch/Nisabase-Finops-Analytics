"""Acesso aos dados analíticos.

Os painéis usam um DuckDB dentro da aplicação, só com consultas fixas. O SQL de usuários
e da IA vai para um processo isolado (sandbox.py).
"""
import os
import tempfile
import threading

from ..config import get_settings
from .engine import UPLOAD_PREFIX, Engine, QueryRejected, quote
from .sandbox import Limits, Sandbox

__all__ = ["CORE_TABLES", "UPLOAD_PREFIX", "QueryRejected", "close_db_service", "get_db_service"]

CORE_TABLES = ("contract_costs", "dim_users", "user_activity")
MAX_UPLOADED_TABLES = 10


class DuckDBService:
    def __init__(self):
        settings = get_settings()
        self.engine = Engine(settings.data_path)
        self._uploads: dict[str, dict] = {}
        self._upload_dir = tempfile.TemporaryDirectory(prefix="uploads-")
        self._upload_lock = threading.Lock()
        self.sandbox = Sandbox(
            settings.data_path,
            Limits(
                timeout_seconds=settings.query_timeout_seconds,
                max_rows=settings.query_max_rows,
                max_bytes=settings.query_max_result_bytes,
                memory_mb=settings.query_memory_mb,
            ),
        )

    def query(self, sql: str) -> tuple[list[str], list[list], bool]:
        """SQL não confiável: colunas, linhas e se o resultado foi cortado."""
        return self.sandbox.query(sql)

    def records(self, sql: str) -> list[dict]:
        """Consultas fixas da própria aplicação."""
        return self.engine.records(sql)

    def tables(self) -> list[str]:
        return self.engine.tables()

    def describe(self, table: str) -> list[dict]:
        return self.engine.describe(table)

    def table_counts(self) -> list[dict]:
        return [
            {"name": t, "row_count": self.records(f"SELECT COUNT(*) AS n FROM {quote(t)}")[0]["n"]}
            for t in self.tables()
        ]

    def schema_for_llm(self) -> str:
        parts = []
        for table in self.tables():
            columns = ", ".join(f"{c['name']} ({c['type']})" for c in self.describe(table))
            parts.append(f"Table: {table}\n  Columns: {columns}")
        return "\n\n".join(parts)

    def load_upload(self, table: str, frame) -> None:
        """Cria ou substitui uma tabela de upload; nunca uma tabela original."""
        if not table.startswith(UPLOAD_PREFIX) or not table.isidentifier():
            raise QueryRejected("Nome de tabela inválido.")
        with self._upload_lock:
            if table not in self._uploads and len(self._uploads) >= MAX_UPLOADED_TABLES:
                raise QueryRejected("Limite de tabelas enviadas atingido.")
            cur = self.engine.conn.cursor()
            cur.register("incoming_upload", frame)
            try:
                cur.execute(
                    f"CREATE OR REPLACE TABLE {quote(table)} AS SELECT * FROM incoming_upload"
                )
            finally:
                cur.unregister("incoming_upload")
            path = os.path.join(self._upload_dir.name, f"{table}.csv")
            frame.to_csv(path, index=False)
            self._uploads[table] = {
                "table": table, "path": path, "columns": self.describe(table)
            }
            self.sandbox.reload(list(self._uploads.values()))

    def close(self) -> None:
        self.sandbox.close()
        self._upload_dir.cleanup()


_service: DuckDBService | None = None
_service_lock = threading.Lock()


def get_db_service() -> DuckDBService:
    global _service
    with _service_lock:
        if _service is None:
            _service = DuckDBService()
        return _service


def close_db_service() -> None:
    global _service
    with _service_lock:
        if _service:
            _service.close()
            _service = None
