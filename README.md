<p align="center">
  <img src="frontend/public/favicon.svg" alt="Símbolo da Nisabase: a deusa suméria Nisaba, de perfil, com uma tabuleta" width="140">
</p>

<h1 align="center">Nisabase</h1>

**Nisabase** é uma alternativa interna ao Metabase, reúne painel executivo de custos e licenças, editor SQL e um chat com IA que consulta os dados em linguagem natural.

> **Todos os dados deste repositório são fictícios.** Eles saem de [`scripts/generate_data.py`](scripts/generate_data.py), que não lê nenhuma base real. Pessoas, departamentos, centros de custo e valores não correspondem a nenhuma empresa.

## Arquitetura

```
Navegador ──HTTPS──▶ Aplicação (FastAPI + frontend React)
                       ├── DuckDB em memória  → dados analíticos (CSVs fictícios)
                       ├── PostgreSQL         → usuários, histórico de chat, registro de uploads
                       └── Gemini             → chat (opcional)
```

Frontend e API são um único serviço, na mesma origem. Isso dispensa CORS e permite uma sessão que o JavaScript não consegue ler.

| Pasta | Conteúdo |
|---|---|
| `backend/app` | API, autenticação e validação de SQL |
| `backend/data` | Base fictícia: `costs.csv`, `users.csv`, `activity_daily.csv` |
| `backend/tests` | Testes de segurança e da API |
| `frontend` | React + Vite |
| `render.yaml` | Deploy no Render: aplicação e banco |

## Rodar localmente

Requer Docker.

```bash
cp .env.example .env        # preencha os valores; openssl rand -hex 32 gera segredos
docker compose up --build
```

Acesse http://localhost:8000 com o `ADMIN_EMAIL` e o `ADMIN_PASSWORD` do seu `.env`. Não existe senha padrão.

## Deploy no Render

1. No Render, escolha **New → Blueprint** e selecione este repositório.
2. Preencha `ADMIN_EMAIL` e `GEMINI_API_KEY` quando for pedido. O Render cria o banco, faz a conexão e gera `JWT_SECRET` e `ADMIN_PASSWORD`.
3. Depois do deploy, copie a senha em **finops-analytics → Environment → ADMIN_PASSWORD**.

Limites do plano gratuito usado no `render.yaml`:

- só um PostgreSQL gratuito por workspace; se já houver um, a criação falha até ele ser removido;
- o banco gratuito **expira 30 dias** após a criação;
- a aplicação dorme após 15 minutos sem uso e leva cerca de um minuto para voltar.

## Variáveis de ambiente

| Variável | Obrigatória | Descrição |
|---|---|---|
| `DATABASE_URL` | sim | Conexão com o PostgreSQL |
| `JWT_SECRET` | sim | Assina as sessões; mínimo de 32 caracteres |
| `ADMIN_EMAIL` | sim | Login do administrador |
| `ADMIN_PASSWORD` | sim | Mínimo de 12 caracteres; trocar aqui e reiniciar troca a senha |
| `GEMINI_API_KEY` | não | Sem ela, o chat responde só perguntas pré-definidas |
| `GEMINI_MODEL` | não | Padrão: `gemini-3.8-flash` |
| `GEMINI_FALLBACK_MODEL` | não | Usado se o principal falhar ou demorar; padrão: `gemini-3.5-flash-lite` |
| `SESSION_MINUTES` | não | Duração da sessão; padrão: 120 |

Sem as obrigatórias, a aplicação não inicia.

## Segurança

| Risco | Proteção |
|---|---|
| Acesso sem login | Todas as rotas de dados exigem sessão, e um teste falha se surgir uma rota não classificada |
| Roubo de sessão | Cookie `HttpOnly`, `Secure` e `SameSite=Strict`; expira em 2 horas |
| Acesso de quem saiu | O usuário é conferido no banco a cada requisição |
| Senhas | Argon2 no banco; limite de tentativas por conta e por IP |
| Cadastro indevido | Só administradores criam usuários |
| SQL malicioso, do usuário ou da IA | Aceita um único `SELECT` sobre tabelas conhecidas; o DuckDB roda sem acesso a arquivos ou rede, com limites de tempo, memória, linhas e consultas simultâneas |
| Ataques via navegador | CSP, HSTS, bloqueio de iframe e proteção contra CSRF |
| Upload | Só administradores, até 5 MB; nunca substitui as tabelas originais |
| Vazamento pelo git | `.gitignore` bloqueia `.env` e qualquer planilha além da base fictícia |
| Contêiner | Usuário sem privilégios; banco sem acesso externo |

Pontos de atenção:

- **O chat envia ao Google** a pergunta, o esquema das tabelas e uma amostra do resultado (até 20 linhas). Não envie dados pessoais por upload enquanto o chat estiver ativo.
- Arquivos enviados ficam só em memória e somem quando a aplicação reinicia.
- Os limites de uso também ficam em memória, então valem para uma única instância.

### Criar outro usuário

Ainda não há tela para isso. Conectado como administrador, rode no console do navegador:

```js
await fetch('/api/auth/users', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'fetch' },
  body: JSON.stringify({ email: 'pessoa@exemplo.com', name: 'Pessoa', role: 'viewer', password: 'uma-senha-longa' }),
}).then(r => r.json())
```

## Testes

Os testes apagam usuários: use sempre um PostgreSQL descartável.

```bash
docker network create finops-test
docker run -d --rm --name finops-test-pg --network finops-test -e POSTGRES_PASSWORD=t postgres:18-alpine
docker run --rm --network finops-test -v "$PWD/backend:/w" -w /w -e PYTHONPATH=/w \
  -e DATABASE_URL=postgresql://postgres:t@finops-test-pg/postgres python:3.13-slim \
  sh -c "pip install -q -r requirements-dev.txt && python -m pytest -q"
docker rm -f finops-test-pg && docker network rm finops-test
```
