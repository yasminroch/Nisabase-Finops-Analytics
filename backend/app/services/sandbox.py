"""Processo descartável para o SQL de usuários e da IA.

Uma consulta pode esgotar a memória de formas que o DuckDB não controla. Aqui, quem
morre é este processo, com limite próprio, e outro assume: a aplicação segue no ar.
"""
import logging
import multiprocessing
import threading
from dataclasses import dataclass

from .engine import Engine, QueryRejected

log = logging.getLogger("uvicorn.error")

START_TIMEOUT = 90  # a carga pode demorar em instâncias com pouca CPU
GRACE_SECONDS = 5

MEMORY_MESSAGE = "A consulta excedeu o limite de memória."
TIMEOUT_MESSAGE = "A consulta excedeu o tempo limite."


@dataclass(frozen=True)
class Limits:
    timeout_seconds: float
    max_rows: int
    max_bytes: int
    memory_mb: int


# --- dentro do processo isolado ---------------------------------------------


def _limit_memory(megabytes: int) -> None:
    try:
        import resource
    except ImportError:  # Windows, só em desenvolvimento
        return
    with open("/proc/self/status") as status:
        current_kb = next(int(line.split()[1]) for line in status if line.startswith("VmData"))
    resource.setrlimit(resource.RLIMIT_DATA, (current_kb * 1024 + megabytes * 1024 * 1024,) * 2)
    # Se faltar memória na máquina, o sistema encerra este processo antes da aplicação.
    with open("/proc/self/oom_score_adj", "w") as score:
        score.write("1000")


class _Watchdog(threading.Thread):
    """Interrompe consultas demoradas. É uma thread só, criada antes do limite de memória."""

    def __init__(self, engine: Engine, timeout: float):
        super().__init__(daemon=True)
        self._engine, self._timeout = engine, timeout
        self._begin, self._end = threading.Semaphore(0), threading.Semaphore(0)
        self.fired = False
        self.start()

    def run(self):
        while True:
            self._begin.acquire()
            if not self._end.acquire(timeout=self._timeout):
                self.fired = True
                while not self._end.acquire(timeout=0.2):
                    self._engine.conn.interrupt()

    def __enter__(self):
        self.fired = False
        self._begin.release()

    def __exit__(self, *_):
        self._end.release()


def _serve(pipe, data_path: str, uploads: list[dict], limits: Limits) -> None:
    import duckdb

    engine = Engine(data_path, uploads, memory_mb=limits.memory_mb // 2)
    watchdog = _Watchdog(engine, limits.timeout_seconds)
    _limit_memory(limits.memory_mb)
    pipe.send("ready")
    while True:
        try:
            sql = pipe.recv()
        except EOFError:
            return
        try:
            with watchdog:
                engine.validate(sql)
                result = engine.run(sql, limits.max_rows, limits.max_bytes)
            reply = ("ok", result)
        except QueryRejected as exc:
            reply = ("rejected", str(exc))
        except RecursionError:
            reply = ("rejected", "Consulta aninhada demais.")
        except (MemoryError, duckdb.OutOfMemoryException):
            reply = ("memory", MEMORY_MESSAGE)
        except duckdb.Error as exc:
            reply = ("rejected", TIMEOUT_MESSAGE if watchdog.fired else f"Erro na consulta: {exc}")
        pipe.send(reply)
        if reply[0] == "memory":
            return  # recomeça limpo, em vez de seguir com a memória fragmentada


# --- dentro da aplicação ----------------------------------------------------


class Sandbox:
    def __init__(self, data_path: str, limits: Limits):
        self._data_path, self._limits = data_path, limits
        self._uploads: list[dict] = []
        self._context = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._process = self._pipe = None
        self._ready = False
        self._start()

    def _start(self) -> None:
        self._stop()
        self._pipe, child = self._context.Pipe()
        self._process = self._context.Process(
            target=_serve, args=(child, self._data_path, self._uploads, self._limits), daemon=True
        )
        self._process.start()
        child.close()

    def _stop(self) -> None:
        self._ready = False
        if self._process:
            self._process.kill()
            self._process.join()
            self._pipe.close()
            self._process = None

    def _wait_ready(self) -> None:
        if self._ready:
            return
        if not self._pipe.poll(START_TIMEOUT) or self._pipe.recv() != "ready":
            raise EOFError
        self._ready = True

    def query(self, sql: str) -> tuple[list[str], list[list], bool]:
        if not self._lock.acquire(timeout=self._limits.timeout_seconds + GRACE_SECONDS):
            raise QueryRejected("Servidor ocupado. Tente novamente em instantes.")
        try:
            try:
                if not self._process:
                    self._start()
                self._wait_ready()
            except (EOFError, OSError):
                self._stop()
                log.error("O processo de consultas não iniciou")
                raise QueryRejected(
                    "Consultas indisponíveis no momento. Tente novamente em instantes."
                ) from None
            try:
                self._pipe.send(sql)
                if not self._pipe.poll(self._limits.timeout_seconds + GRACE_SECONDS):
                    status, result = "timeout", TIMEOUT_MESSAGE
                else:
                    status, result = self._pipe.recv()
            except (EOFError, OSError):
                status, result = "memory", MEMORY_MESSAGE
            if status in ("memory", "timeout"):
                log.warning("Processo de consultas reiniciado (%s)", status)
                self._start()
            if status != "ok":
                raise QueryRejected(result)
            return result
        finally:
            self._lock.release()

    def reload(self, uploads: list[dict]) -> None:
        """Recomeça com a nova lista de arquivos enviados."""
        with self._lock:
            self._uploads = list(uploads)
            self._start()

    def close(self) -> None:
        with self._lock:
            self._stop()
