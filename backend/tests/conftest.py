import os

os.environ.setdefault("JWT_SECRET", "segredo-apenas-para-testes-" + "x" * 20)
os.environ["ADMIN_EMAIL"] = "admin@example.com"
os.environ["ADMIN_PASSWORD"] = "senha-de-teste-123"
os.environ["COOKIE_SECURE"] = "false"
os.environ["GEMINI_API_KEY"] = ""
os.environ.setdefault("DATABASE_URL", "postgresql://sem-banco")
os.environ.setdefault("DATA_PATH", os.path.join(os.path.dirname(__file__), "..", "data"))
os.environ["QUERY_TIMEOUT_SECONDS"] = "2"
