"""PostgreSQL: usuários, histórico de chat e registro de uploads."""
import logging
import time
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

from ..config import get_settings

log = logging.getLogger("uvicorn.error")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    email VARCHAR(255) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    role VARCHAR(20) NOT NULL CHECK (role IN ('admin', 'viewer')),
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS chat_history (
    id SERIAL PRIMARY KEY,
    user_email VARCHAR(255) NOT NULL REFERENCES users(email) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    sql_query TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS revoked_sessions (
    id VARCHAR(64) PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS uploaded_datasets (
    id SERIAL PRIMARY KEY,
    filename VARCHAR(255) NOT NULL,
    table_name VARCHAR(255) NOT NULL,
    row_count INTEGER DEFAULT 0,
    columns TEXT,
    uploaded_by VARCHAR(255),
    uploaded_at TIMESTAMPTZ DEFAULT NOW()
);
"""


@contextmanager
def cursor():
    conn = psycopg2.connect(get_settings().database_url, connect_timeout=10)
    try:
        with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
    finally:
        conn.close()


def init_db(retries: int = 15) -> None:
    for attempt in range(1, retries + 1):
        try:
            with cursor() as cur:
                cur.execute(SCHEMA)
            return
        except psycopg2.OperationalError:
            # Sem detalhes: a mensagem do driver pode conter host e usuário.
            log.warning("PostgreSQL indisponível (tentativa %s/%s)", attempt, retries)
            time.sleep(2)
    raise RuntimeError("Não foi possível conectar ao PostgreSQL")


def get_user(email: str) -> dict | None:
    with cursor() as cur:
        cur.execute("SELECT * FROM users WHERE email = %s", (email,))
        return cur.fetchone()


def get_session_user(email: str, session_id: str) -> dict | None:
    """Usuário da sessão, ou None se ele foi removido ou se a sessão foi encerrada."""
    with cursor() as cur:
        cur.execute(
            "SELECT email, name, role FROM users WHERE email = %s "
            "AND NOT EXISTS (SELECT 1 FROM revoked_sessions WHERE id = %s)",
            (email, session_id),
        )
        return cur.fetchone()


def revoke_session(session_id: str, expires_at: int) -> None:
    """Guarda a sessão encerrada até a data em que ela expiraria sozinha."""
    with cursor() as cur:
        cur.execute("DELETE FROM revoked_sessions WHERE expires_at < NOW()")
        cur.execute(
            "INSERT INTO revoked_sessions (id, expires_at) VALUES (%s, to_timestamp(%s)) "
            "ON CONFLICT (id) DO NOTHING",
            (session_id, expires_at),
        )


def list_users() -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT email, name, role, created_at FROM users ORDER BY email")
        return cur.fetchall()


def create_user(email: str, name: str, role: str, password_hash: str) -> bool:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO users (email, name, role, password_hash) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (email) DO NOTHING",
            (email, name, role, password_hash),
        )
        return cur.rowcount == 1


def delete_user(email: str) -> bool:
    with cursor() as cur:
        cur.execute("DELETE FROM users WHERE email = %s", (email,))
        return cur.rowcount == 1


def upsert_admin(email: str, password_hash: str) -> None:
    """A senha do administrador vem sempre do ambiente; trocar lá troca aqui."""
    with cursor() as cur:
        cur.execute(
            "INSERT INTO users (email, name, role, password_hash) "
            "VALUES (%s, 'Administrador', 'admin', %s) "
            "ON CONFLICT (email) DO UPDATE "
            "SET password_hash = EXCLUDED.password_hash, role = 'admin'",
            (email, password_hash),
        )


def save_message(user_email: str, role: str, content: str, sql_query: str | None = None) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO chat_history (user_email, role, content, sql_query) "
            "VALUES (%s, %s, %s, %s)",
            (user_email, role, content, sql_query),
        )


def get_chat_history(user_email: str, limit: int = 50) -> list[dict]:
    """Últimas mensagens do próprio usuário, em ordem cronológica."""
    with cursor() as cur:
        cur.execute(
            "SELECT role, content, sql_query AS sql, created_at FROM chat_history "
            "WHERE user_email = %s ORDER BY id DESC LIMIT %s",
            (user_email, limit),
        )
        return cur.fetchall()[::-1]


def clear_chat_history(user_email: str) -> None:
    with cursor() as cur:
        cur.execute("DELETE FROM chat_history WHERE user_email = %s", (user_email,))


def save_uploaded_dataset(
    filename: str, table_name: str, row_count: int, columns: str, user_email: str
) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO uploaded_datasets "
            "(filename, table_name, row_count, columns, uploaded_by) VALUES (%s, %s, %s, %s, %s)",
            (filename, table_name, row_count, columns, user_email),
        )


def get_uploaded_datasets() -> list[dict]:
    with cursor() as cur:
        cur.execute(
            "SELECT id, filename, table_name, row_count, columns, uploaded_at "
            "FROM uploaded_datasets ORDER BY uploaded_at DESC LIMIT 100"
        )
        return cur.fetchall()
