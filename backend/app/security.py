"""Autenticação, autorização, limites de uso e proteções HTTP."""
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import Depends, HTTPException, Request

from .config import get_settings
from .services import database

COOKIE_NAME = "session"
ALGORITHM = "HS256"
ISSUER = "finops-analytics"

# Parâmetros mínimos recomendados pela OWASP; cabem em instâncias de 512 MB.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)
_DUMMY_HASH = _hasher.hash("usuario-inexistente")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Gasta o mesmo tempo quando o usuário não existe, para não revelar e-mails."""
    try:
        valid = _hasher.verify(hashed or _DUMMY_HASH, password)
    except (Argon2Error, InvalidHashError):
        return False
    return valid and hashed is not None


def create_token(email: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    claims = {
        "sub": email,
        "iss": ISSUER,
        "jti": secrets.token_urlsafe(24),
        "iat": now,
        "exp": now + timedelta(minutes=settings.session_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=ALGORITHM)


def _read_token(request: Request) -> dict | None:
    """Conteúdo do token da requisição, se a assinatura e a validade conferirem."""
    try:
        return jwt.decode(
            request.cookies.get(COOKIE_NAME, ""),
            get_settings().jwt_secret,
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["sub", "iss", "exp", "jti"]},
        )
    except jwt.PyJWTError:
        return None


def current_user(request: Request) -> dict:
    """Valida a sessão e consulta o banco: sair ou ser removido corta o acesso na hora."""
    claims = _read_token(request)
    user = database.get_session_user(claims["sub"], claims["jti"]) if claims else None
    if not user:
        raise HTTPException(status_code=401, detail="Sessão inválida ou expirada")
    return dict(user)


def end_session(request: Request) -> None:
    """Cancela a sessão no servidor, para que uma cópia do token deixe de valer."""
    if claims := _read_token(request):
        database.revoke_session(claims["jti"], claims["exp"])


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Ação restrita a administradores")
    return user


class RateLimiter:
    """Janela deslizante em memória (a aplicação roda em um único processo)."""

    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > 10_000:
                self._hits = defaultdict(
                    deque,
                    {k: v for k, v in self._hits.items() if v and v[-1] > now - self.window},
                )
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                raise HTTPException(
                    status_code=429, detail="Muitas tentativas. Aguarde e tente novamente."
                )
            hits.append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


login_by_ip = RateLimiter(20, 15 * 60)
# Por conta, porque o IP informado pelo proxy pode ser forjado.
login_by_email = RateLimiter(8, 15 * 60)
_queries = RateLimiter(60, 60)
_chats = RateLimiter(15, 60)


def query_user(user: dict = Depends(current_user)) -> dict:
    _queries.check(user["email"])
    return user


def chat_user(user: dict = Depends(current_user)) -> dict:
    _chats.check(user["email"])
    return user


SECURITY_HEADERS = {
    "content-security-policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "strict-transport-security": "max-age=31536000",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "x-robots-tag": "noindex, nofollow",
}


class SecurityMiddleware:
    """Cabeçalhos de segurança, limite de corpo e proteção contra CSRF."""

    def __init__(self, app, max_body_bytes: int):
        self.app = app
        self.max_body = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        headers = {k.lower(): v for k, v in scope["headers"]}
        is_api = scope["path"].startswith("/api")
        async def secure_send(message):
            if message["type"] == "http.response.start":
                extra = dict(SECURITY_HEADERS)
                if is_api:
                    extra["cache-control"] = "no-store"
                elif scope["path"].startswith("/assets/") and message["status"] == 200:
                    # O nome desses arquivos muda a cada versão, então nunca ficam velhos.
                    extra["cache-control"] = "public, max-age=31536000, immutable"
                else:
                    # O navegador confere se há versão nova antes de usar a página salva.
                    extra["cache-control"] = "no-cache"
                message["headers"] = list(message.get("headers", [])) + [
                    (k.encode(), v.encode()) for k, v in extra.items()
                ]
            await send(message)

        async def reject(status: int, detail: str):
            await secure_send(
                {
                    "type": "http.response.start",
                    "status": status,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            body = f'{{"detail":"{detail}"}}'.encode()
            await secure_send({"type": "http.response.body", "body": body})

        # Outro site não consegue enviar este cabeçalho sem CORS, que não é habilitado.
        if (
            is_api
            and scope["method"] not in ("GET", "HEAD", "OPTIONS")
            and headers.get(b"x-requested-with") != b"fetch"
        ):
            return await reject(403, "Origem da requisição não permitida")

        length = headers.get(b"content-length", b"0")
        if not length.isdigit() or int(length) > self.max_body:
            return await reject(413, "Conteúdo grande demais")

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_body:
                raise HTTPException(status_code=413, detail="Conteúdo grande demais")
            return message

        await self.app(scope, limited_receive, secure_send)
