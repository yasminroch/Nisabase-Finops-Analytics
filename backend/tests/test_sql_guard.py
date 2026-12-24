import time

import duckdb
import pandas as pd
import pytest

from app.services.duckdb_service import CORE_TABLES, QueryRejected, get_db_service


@pytest.fixture(scope="module")
def db():
    return get_db_service()


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM dim_users",
    "SELECT department, COUNT(*) FROM dim_users GROUP BY 1 ORDER BY 2 DESC;",
    "WITH x AS (SELECT * FROM dim_users) SELECT COUNT(*) FROM x",
    "SELECT * FROM (SELECT 1 AS a) t JOIN contract_costs ON true",
    "SELECT STRFTIME(data_parsed, '%Y-%m') AS mes, valor_clean FROM contract_costs",
    "SELECT row_number() OVER (ORDER BY data_parsed) FROM contract_costs",
    "SELECT COUNT(*) FROM main.dim_users UNION ALL SELECT 1",
    "SELECT CASE WHEN is_active = 'true' THEN 1 ELSE 0 END FROM dim_users",
])
def test_consultas_legitimas(db, sql):
    assert db.query(sql)[1]


@pytest.mark.parametrize("sql", [
    "SELECT 1; DROP TABLE dim_users",
    "DROP TABLE dim_users",
    "/* x */ DELETE FROM dim_users",
    "INSERT INTO dim_users SELECT * FROM dim_users",
    "WITH x AS (SELECT 1) DELETE FROM dim_users",
    "CREATE TABLE t AS SELECT 1",
    "COPY dim_users TO '/tmp/x.csv'",
    "COPY (SELECT 1) TO '/app/app/main.py'",
    "ATTACH '/tmp/x.db'",
    "INSTALL httpfs",
    "LOAD httpfs",
    "SET enable_external_access = true",
    "PRAGMA database_list",
    "EXPORT DATABASE '/tmp/x'",
    "SHOW TABLES",
    "DESCRIBE dim_users",
    "SELECT * FROM (SHOW TABLES)",
    "SELECT * FROM (DESCRIBE dim_users)",
    "SELECT * FROM read_text('/proc/self/environ')",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM '/etc/passwd'",
    "SELECT * FROM '/app/data/users.csv'",
    "SELECT * FROM glob('/*')",
    "SELECT (SELECT content FROM read_text('/proc/self/environ'))",
    "SELECT * FROM dim_users WHERE EXISTS (SELECT * FROM read_blob('/etc/passwd'))",
    "WITH x AS (SELECT * FROM read_text('/etc/passwd')) SELECT * FROM x",
    "SELECT 1 UNION ALL SELECT content FROM read_text('/etc/passwd')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM duckdb_secrets()",
    "SELECT * FROM query('SELECT 1')",
    "SELECT * FROM query_table('dim_users')",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM duckdb_tables",
    "WITH duckdb_tables AS (SELECT 1) SELECT * FROM duckdb_tables",
    "SELECT * FROM sqlite_master",
    "SELECT * FROM pg_catalog.pg_tables",
    "SELECT current_setting('memory_limit')",
    "SELECT getenv('JWT_SECRET')",
    "SELECT * FROM frame",
    "SELECT * FROM range(1000000000)",
    "isto não é sql",
    "",
])
def test_consultas_recusadas(db, sql):
    with pytest.raises(QueryRejected):
        db.query(sql)
    assert set(CORE_TABLES) <= set(db.tables())


@pytest.mark.parametrize("sql", [
    "SELECT * FROM read_text('/proc/self/environ')",
    "SELECT * FROM read_csv('/etc/passwd')",
    "COPY (SELECT 1) TO '/tmp/vazou.csv'",
    "ATTACH '/tmp/x.db'",
    "SET enable_external_access = true",
    "SET lock_configuration = false",
    "INSTALL httpfs",
])
def test_motor_bloqueia_mesmo_sem_a_validacao(db, sql):
    """Segunda barreira: ignora validate() e fala direto com o DuckDB."""
    with pytest.raises(duckdb.Error):
        db.engine.conn.cursor().execute(sql).fetchall()


def test_tempo_limite(db):
    started = time.monotonic()
    with pytest.raises(QueryRejected, match="tempo limite"):
        db.query("SELECT SUM(a.viewed_card * b.viewed_card * c.viewed_card) "
                 "FROM user_activity a, user_activity b, user_activity c")
    assert time.monotonic() - started < 10


# Dobra o texto a cada nível, sem usar nenhuma função bloqueada.
DOBRA = "SELECT 'xxxxxxxxxx' AS s"
for _ in range(30):
    DOBRA = f"SELECT s || s AS s FROM ({DOBRA})"


@pytest.mark.parametrize("sql", [
    "SELECT repeat('x', 1000000000)",
    "SELECT lpad('x', 2000000000, 'y')",
    "SELECT range(300000000)",
    "SELECT unnest(generate_series(1, 300000000))",
    "SELECT format('{:>1000000000}', 'x')",
    "SELECT printf('%1000000000d', 1)",
    "SELECT length(s) FROM (" + DOBRA + ")",
    "SELECT list(a.date_parsed) FROM user_activity a, user_activity b",
    "SELECT string_agg(a.date_parsed::VARCHAR) FROM user_activity a, user_activity b",
    "WITH RECURSIVE t AS (SELECT 'xxxxxxxx' AS s UNION ALL SELECT s || s FROM t) "
    "SELECT max(length(s)) FROM t",
    "SELECT string_agg(department) OVER () FROM dim_users, contract_costs",
    "SELECT * FROM " + "(SELECT * FROM " * 400 + "dim_users" + ")" * 400,
])
def test_abuso_de_recursos_nao_derruba_o_servidor(db, sql):
    with pytest.raises(QueryRejected):
        db.query(sql)
    # O banco continua saudável depois do ataque.
    assert db.query("SELECT COUNT(*) FROM dim_users")[1] == [[420]]


def test_ataques_repetidos_nao_degradam_o_servico(db):
    for _ in range(8):
        with pytest.raises(QueryRejected, match="memória"):
            db.query("SELECT length(s) FROM (" + DOBRA + ")")
        assert db.query("SELECT COUNT(*) FROM dim_users")[1] == [[420]]


def test_processo_morto_e_substituido(db):
    db.sandbox._process.kill()
    db.sandbox._process.join()
    with pytest.raises(QueryRejected):
        db.query("SELECT 1")
    assert db.query("SELECT 1")[1] == [[1]]


def test_paineis_nao_dependem_do_processo_de_consultas(db):
    with db.sandbox._lock:
        assert db.records("SELECT COUNT(*) AS n FROM dim_users") == [{"n": 420}]


def test_limite_de_linhas(db):
    _, rows, truncated = db.query("SELECT * FROM user_activity")
    assert len(rows) == 1000 and truncated


def test_upload_nao_sobrescreve_tabela_original(db):
    frame = pd.DataFrame({'col"una; DROP': [1, 2]})
    for name in ("dim_users", 'up_x"; DROP TABLE dim_users; --'):
        with pytest.raises(QueryRejected):
            db.load_upload(name, frame)
    db.load_upload("up_teste", frame)
    assert db.query("SELECT * FROM up_teste")[1] == [[1], [2]]


def test_upload_preserva_tipos_e_valores(db):
    frame = pd.DataFrame({
        "texto": ['com "aspas", vírgula', "duas\nlinhas", None],
        "inteiro": [1, 2, 3], "decimal": [1.5, None, 3.0], "logico": [True, False, True],
        "codigo": ["007", "010", "1e5"],
    })
    db.load_upload("up_tipos", frame)
    sql = "SELECT * FROM up_tipos"
    assert db.query(sql)[1] == [list(r.values()) for r in db.records(sql)]
    assert db.query("SELECT codigo, typeof(inteiro) FROM up_tipos")[1][0] == ["007", "BIGINT"]
