"""DuckDB em memória, isolado do sistema de arquivos, da rede e do ambiente.

Barreiras para SQL de usuários e da IA:
1. o motor é travado depois da carga (sem acesso externo nem mudança de configuração);
2. a consulta é analisada, e só passa um único SELECT sobre tabelas conhecidas;
3. tempo, memória, tamanho do resultado e consultas simultâneas são limitados.
"""
import json
import math
import os
import threading
from contextlib import contextmanager
from decimal import Decimal

import duckdb

from ..config import get_settings

CORE_TABLES = ("contract_costs", "dim_users", "user_activity")
UPLOAD_PREFIX = "up_"
MAX_UPLOADED_TABLES = 10

_BLOCKED_FUNCTIONS = {
    # revelam configuração ou escrevem no log
    "current_setting", "getenv", "getvariable", "current_query", "version", "write_log",
    # geram valores enormes a partir de uma consulta curta
    "repeat", "lpad", "rpad", "range", "generate_series", "list_resize", "array_resize",
}
_MAX_CONCURRENT_QUERIES = 2
_BLOCKED_NODES = {"TABLE_FUNCTION", "SHOW_REF"}
_RESERVED_PREFIXES = ("duckdb_", "pg_", "sqlite_", "pragma_", "information_schema")


class QueryRejected(ValueError):
    """Consulta recusada ou inválida; a mensagem pode ser mostrada ao usuário."""


def _limit_memory_growth(megabytes: int) -> None:
    """O memory_limit do DuckDB não cobre textos e listas; este limite do sistema cobre."""
    try:
        import resource
    except ImportError:  # Windows, só em desenvolvimento
        return
    with open("/proc/self/status") as status:
        current_kb = next(int(line.split()[1]) for line in status if line.startswith("VmData"))
    resource.setrlimit(resource.RLIMIT_DATA, (current_kb * 1024 + megabytes * 1024 * 1024,) * 2)


def _clean(value):
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    return value


def _walk(node):
    if isinstance(node, dict):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, list):
        for child in node:
            yield from _walk(child)


class DuckDBService:
    def __init__(self, data_path: str):
        self._conn = duckdb.connect(":memory:")
        self._write_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(_MAX_CONCURRENT_QUERIES)
        self._load(data_path)
        self._lock_down()

    def _load(self, data_path: str) -> None:
        def source(name: str) -> str:
            path = os.path.join(data_path, name)
            if not os.path.exists(path):
                raise RuntimeError(f"Arquivo de dados ausente: {name}")
            return path

        self._conn.execute(
            "CREATE TABLE contract_costs AS SELECT date::TIMESTAMP AS data_parsed, "
            "amount::DOUBLE AS valor_clean FROM read_csv(?, header=true)",
            [source("costs.csv")],
        )
        self._conn.execute(
            "CREATE TABLE dim_users AS SELECT * REPLACE "
            "(is_active::VARCHAR AS is_active, is_admin::VARCHAR AS is_admin) "
            "FROM read_csv(?, header=true)",
            [source("users.csv")],
        )
        self._conn.execute(
            "CREATE TABLE user_activity AS SELECT date::TIMESTAMP AS date_parsed, "
            "* EXCLUDE (date) FROM read_csv(?, header=true)",
            [source("activity_daily.csv")],
        )

    def _lock_down(self) -> None:
        for statement in (
            "SET memory_limit = '200MB'",
            "SET threads = 2",
            "SET temp_directory = ''",
            "SET python_enable_replacements = false",
            "SET autoinstall_known_extensions = false",
            "SET autoload_known_extensions = false",
            "SET allow_community_extensions = false",
            "SET enable_external_access = false",
            "SET lock_configuration = true",
        ):
            self._conn.execute(statement)

    # --- consultas -------------------------------------------------------

    def tables(self) -> list[str]:
        rows = self._conn.cursor().execute(
            "SELECT table_name FROM duckdb_tables() ORDER BY table_name"
        )
        return [row[0] for row in rows.fetchall()]

    @contextmanager
    def _slot(self):
        if not self._slots.acquire(timeout=get_settings().query_timeout_seconds):
            raise QueryRejected("Servidor ocupado. Tente novamente em instantes.")
        try:
            yield
        finally:
            self._slots.release()

    def validate(self, sql: str) -> None:
        cur = self._conn.cursor()
        try:
            statements = cur.extract_statements(sql)
        except duckdb.Error as exc:
            raise QueryRejected(f"SQL inválido: {exc}") from None
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise QueryRejected("Apenas uma consulta SELECT por vez é permitida.")

        tree = json.loads(cur.execute("SELECT json_serialize_sql(?::VARCHAR)", [sql]).fetchone()[0])
        if tree.get("error"):
            raise QueryRejected("Este tipo de consulta não é permitido.")

        nodes = list(_walk(tree["statements"]))
        ctes = set()
        for node in nodes:
            for entry in (node.get("cte_map") or {}).get("map", []):
                name = entry["key"].lower()
                if name.startswith(_RESERVED_PREFIXES):
                    raise QueryRejected("Nome de CTE reservado.")
                ctes.add(name)

        allowed = {name.lower() for name in self.tables()} | ctes
        for node in nodes:
            kind = node.get("type")
            if kind in _BLOCKED_NODES:
                raise QueryRejected("Funções de tabela e comandos SHOW não são permitidos.")
            if kind == "BASE_TABLE" and (
                node.get("table_name", "").lower() not in allowed
                or node.get("schema_name", "") not in ("", "main")
                or node.get("catalog_name", "") not in ("", "memory")
            ):
                raise QueryRejected("Tabela não disponível para consulta.")
            if str(node.get("function_name", "")).lower() in _BLOCKED_FUNCTIONS:
                raise QueryRejected("Função não permitida.")

    def query(self, sql: str) -> tuple[list[str], list[list], bool]:
        """Executa SQL não confiável: valida, limita o tempo e a quantidade de linhas."""
        with self._slot():
            try:
                self.validate(sql)
                return self._run(sql)
            except RecursionError:
                raise QueryRejected("Consulta aninhada demais.") from None
            except MemoryError:
                raise QueryRejected("A consulta excedeu o limite de memória.") from None

    def _run(self, sql: str) -> tuple[list[str], list[list], bool]:
        settings = get_settings()
        cur = self._conn.cursor()
        timer = threading.Timer(settings.query_timeout_seconds, cur.interrupt)
        timer.start()
        try:
            cur.execute(sql)
            columns = [item[0] for item in cur.description]
            rows, size = [], 0
            while len(rows) <= settings.query_max_rows and (batch := cur.fetchmany(50)):
                rows += batch
                size += sum(len(str(cell)) for row in batch for cell in row)
                if size > settings.query_max_result_bytes:
                    raise QueryRejected("O resultado é grande demais. Refine a consulta.")
        except duckdb.InterruptException:
            raise QueryRejected("A consulta excedeu o tempo limite.") from None
        except duckdb.OutOfMemoryException:
            raise QueryRejected("A consulta excedeu o limite de memória.") from None
        except duckdb.Error as exc:
            raise QueryRejected(f"Erro na consulta: {exc}") from None
        finally:
            timer.cancel()
            cur.close()
        truncated = len(rows) > settings.query_max_rows
        rows = rows[: settings.query_max_rows]
        return columns, [[_clean(cell) for cell in row] for row in rows], truncated

    def records(self, sql: str) -> list[dict]:
        """Consultas fixas da própria aplicação."""
        cur = self._conn.cursor().execute(sql)
        columns = [item[0] for item in cur.description]
        return [dict(zip(columns, map(_clean, row))) for row in cur.fetchall()]

    def describe(self, table: str) -> list[dict]:
        if table not in self.tables():
            raise QueryRejected("Tabela não encontrada.")
        rows = self._conn.cursor().execute(
            "SELECT column_name, data_type FROM duckdb_columns() "
            "WHERE table_name = ? ORDER BY column_index",
            [table],
        )
        return [{"name": name, "type": kind} for name, kind in rows.fetchall()]

    def table_counts(self) -> list[dict]:
        # Os nomes vêm do catálogo e foram gerados pela aplicação.
        return [
            {"name": t, "row_count": self.records(f'SELECT COUNT(*) AS n FROM "{t}"')[0]["n"]}
            for t in self.tables()
        ]

    def schema_for_llm(self) -> str:
        parts = []
        for table in self.tables():
            columns = ", ".join(f"{c['name']} ({c['type']})" for c in self.describe(table))
            parts.append(f"Table: {table}\n  Columns: {columns}")
        return "\n\n".join(parts)

    # --- upload ----------------------------------------------------------

    def load_upload(self, table: str, frame) -> None:
        """Cria ou substitui uma tabela de upload; nunca uma tabela original."""
        if not table.startswith(UPLOAD_PREFIX) or not table.isidentifier():
            raise QueryRejected("Nome de tabela inválido.")
        with self._write_lock:
            uploads = [t for t in self.tables() if t.startswith(UPLOAD_PREFIX)]
            if table not in uploads and len(uploads) >= MAX_UPLOADED_TABLES:
                raise QueryRejected("Limite de tabelas enviadas atingido.")
            cur = self._conn.cursor()
            cur.register("incoming_upload", frame)
            try:
                cur.execute(f'CREATE OR REPLACE TABLE "{table}" AS SELECT * FROM incoming_upload')
            finally:
                cur.unregister("incoming_upload")


_service: DuckDBService | None = None
_service_lock = threading.Lock()


def get_db_service() -> DuckDBService:
    global _service
    with _service_lock:
        if _service is None:
            _service = DuckDBService(get_settings().data_path)
            _limit_memory_growth(get_settings().memory_growth_mb)
        return _service
