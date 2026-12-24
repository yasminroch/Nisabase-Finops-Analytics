from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..config import get_settings
from ..models.schemas import LoginRequest, UserCreate
from ..security import (
    COOKIE_NAME,
    create_token,
    current_user,
    end_session,
    hash_password,
    login_by_email,
    login_by_ip,
    require_admin,
    verify_password,
)
from ..services import database

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response):
    email = body.email.strip().lower()
    login_by_ip.check(request.client.host if request.client else "desconhecido")
    login_by_email.check(email)

    user = database.get_user(email)
    if not verify_password(body.password, user["password_hash"] if user else None):
        raise HTTPException(status_code=401, detail="Credenciais inválidas")
    login_by_email.reset(email)

    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        create_token(email),
        max_age=settings.session_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api",
    )
    return {"user": {"email": email, "name": user["name"], "role": user["role"]}}


@router.post("/logout")
def logout(request: Request, response: Response):
    end_session(request)
    response.delete_cookie(COOKIE_NAME, path="/api")
    return {"message": "Sessão encerrada"}


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": user}


@router.get("/users")
def list_users(_: dict = Depends(require_admin)):
    return {"users": database.list_users()}


@router.post("/users", status_code=201)
def create_user(body: UserCreate, _: dict = Depends(require_admin)):
    email = body.email.strip().lower()
    if not database.create_user(email, body.name, body.role, hash_password(body.password)):
        raise HTTPException(status_code=409, detail="Usuário já existe")
    return {"email": email, "role": body.role}


@router.delete("/users/{email}")
def delete_user(email: str, admin: dict = Depends(require_admin)):
    email = email.strip().lower()
    if email in (admin["email"], get_settings().admin_email):
        raise HTTPException(status_code=400, detail="Este usuário não pode ser removido")
    if not database.delete_user(email):
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    return {"message": "Usuário removido"}
