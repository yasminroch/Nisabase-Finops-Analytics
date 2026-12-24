"""DuckDB em memória, isolado do sistema de arquivos, da rede e do ambiente.

Não importa pandas nem as configurações da aplicação: também roda no processo de
consultas (sandbox.py), que precisa ser leve.
"""
import json
import math
import os
from decimal import Decimal

import duckdb

UPLOAD_PREFIX = "up_"

_BLOCKED_FUNCTIONS = {
    # revelam configuração ou escrevem no log
    "current_setting", "getenv", "getvariable", "current_query", "version", "write_log",
    # geram valores enormes a partir de uma consulta curta
    "repeat", "lpad", "rpad", "range", "generate_series", "list_resize", "array_resize",
}
_BLOCKED_NODES = {"TABLE_FUNCTION", "SHOW_REF"}
_RESERVED_PREFIXES = ("duckdb_", "pg_", "sqlite_", "pragma_", "information_schema")


class QueryRejected(ValueError):
    """Consulta recusada ou inválida; a mensagem pode ser mostrada ao usuário."""


def clean(value):
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    return value


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _walk(node):
    if isinstance(node, dict):
        yield node
        for child in node.values():
            yield from _walk(child)
    elif isinstance(node, list):
        for child in node:
            yield from _walk(child)


class Engine:
    def __init__(self, data_path: str, uploads: list[dict] = (), memory_mb: int = 128):
        self.conn = duckdb.connect(":memory:", config={"threads": 2})
        self._load(data_path)
        for upload in uploads:
            self._load_upload(upload)
        self._lock_down(memory_mb)

    def _load(self, data_path: str) -> None:
        def source(name: str) -> str:
            path = os.path.join(data_path, name)
            if not os.path.exists(path):
                raise RuntimeError(f"Arquivo de dados ausente: {name}")
            return path

        self.conn.execute(
            "CREATE TABLE contract_costs AS SELECT date::TIMESTAMP AS data_parsed, "
            "amount::DOUBLE AS valor_clean FROM read_csv(?, header=true)",
            [source("costs.csv")],
        )
        self.conn.execute(
            "CREATE TABLE dim_users AS SELECT * REPLACE "
            "(is_active::VARCHAR AS is_active, is_admin::VARCHAR AS is_admin) "
            "FROM read_csv(?, header=true)",
            [source("users.csv")],
        )
        self.conn.execute(
            "CREATE TABLE user_activity AS SELECT date::TIMESTAMP AS date_parsed, "
            "* EXCLUDE (date) FROM read_csv(?, header=true)",
            [source("activity_daily.csv")],
        )

    def _load_upload(self, upload: dict) -> None:
        columns = ", ".join(f"{quote(c['name'])} {c['type']}" for c in upload["columns"])
        self.conn.execute(f"CREATE TABLE {quote(upload['table'])} ({columns})")
        self.conn.execute(
            f"INSERT INTO {quote(upload['table'])} "
            "SELECT * FROM read_csv(?, header=true, all_varchar=true, delim=',', quote='\"')",
            [upload["path"]],
        )

    def _lock_down(self, memory_mb: int) -> None:
        for statement in (
            f"SET memory_limit = '{int(memory_mb)}MB'",
            "SET temp_directory = ''",
            "SET python_enable_replacements = false",
            "SET autoinstall_known_extensions = false",
            "SET autoload_known_extensions = false",
            "SET allow_community_extensions = false",
            "SET enable_external_access = false",
            "SET lock_configuration = true",
        ):
            self.conn.execute(statement)

    # --- consultas da própria aplicação ------------------------------------

    def tables(self) -> list[str]:
        rows = self.conn.cursor().execute(
            "SELECT table_name FROM duckdb_tables() ORDER BY table_name"
        )
        return [row[0] for row in rows.fetchall()]

    def describe(self, table: str) -> list[dict]:
        if table not in self.tables():
            raise QueryRejected("Tabela não encontrada.")
        rows = self.conn.cursor().execute(
            "SELECT column_name, data_type FROM duckdb_columns() "
            "WHERE table_name = ? ORDER BY column_index",
            [table],
        )
        return [{"name": name, "type": kind} for name, kind in rows.fetchall()]

    def records(self, sql: str) -> list[dict]:
        cur = self.conn.cursor().execute(sql)
        columns = [item[0] for item in cur.description]
        return [dict(zip(columns, map(clean, row))) for row in cur.fetchall()]

    # --- consultas de usuários e da IA -------------------------------------

    def validate(self, sql: str) -> None:
        """Só deixa passar um único SELECT sobre tabelas conhecidas."""
        cur = self.conn.cursor()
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

    def run(self, sql: str, max_rows: int, max_bytes: int) -> tuple[list[str], list[list], bool]:
        """Executa SQL já validado, limitando linhas e tamanho do resultado."""
        self.conn.execute(sql)
        columns = [item[0] for item in self.conn.description]
        rows, size = [], 0
        while len(rows) <= max_rows and (batch := self.conn.fetchmany(50)):
            rows += batch
            size += sum(len(str(cell)) for row in batch for cell in row)
            if size > max_bytes:
                raise QueryRejected("O resultado é grande demais. Refine a consulta.")
        truncated = len(rows) > max_rows
        return columns, [[clean(cell) for cell in row] for row in rows[:max_rows]], truncated
