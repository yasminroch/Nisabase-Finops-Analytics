from fastapi import APIRouter, Depends

from ..models.schemas import ChatRequest, ChatResponse
from ..security import chat_user, current_user
from ..services import database, llm_service
from ..services.duckdb_service import QueryRejected, get_db_service

router = APIRouter(prefix="/api/ai", tags=["ai"])


def _as_text(columns: list[str], rows: list[list]) -> str:
    shown = rows if len(rows) <= 20 else rows[:10]
    lines = [" | ".join(columns)] + [" | ".join(str(cell) for cell in row) for row in shown]
    if len(shown) < len(rows):
        lines.insert(0, f"Total de {len(rows)} linhas. Primeiras {len(shown)}:")
    return "\n".join(lines)


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, user: dict = Depends(chat_user)):
    db = get_db_service()
    email = user["email"]
    database.save_message(email, "user", request.question)

    result = llm_service.process_message(request.question, db.schema_for_llm())
    sql, answer, data = result["sql"], result["answer"], None
    if sql:
        try:
            columns, rows, _ = db.query(sql)
            answer = llm_service.explain_data(request.question, _as_text(columns, rows))
            data = {"columns": columns, "rows": rows[:50]}
        except QueryRejected as exc:
            answer = f"Não consegui consultar os dados: {exc} Pode reformular a pergunta?"

    database.save_message(email, "assistant", answer, sql)
    return ChatResponse(answer=answer, sql=sql, data=data)


@router.get("/history")
def get_history(user: dict = Depends(current_user)):
    return {"messages": database.get_chat_history(user["email"])}


@router.delete("/history")
def delete_history(user: dict = Depends(current_user)):
    database.clear_chat_history(user["email"])
    return {"message": "Histórico limpo"}


@router.get("/insights")
def get_insights(_: dict = Depends(chat_user)):
    db = get_db_service()
    costs = db.records(
        "SELECT STRFTIME(data_parsed, '%Y-%m') AS mes, valor_clean AS custo FROM contract_costs "
        "WHERE valor_clean > 0 ORDER BY data_parsed DESC LIMIT 6"
    )
    users = db.records(
        "SELECT COUNT(*) AS total, COUNT(*) FILTER (is_active = 'true') AS ativos FROM dim_users"
    )
    return {"insights": llm_service.generate_insights(f"Custos: {costs}\nUsuários: {users}")}
