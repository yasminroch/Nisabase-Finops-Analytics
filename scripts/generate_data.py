"""Gera a base de demonstração, 100% fictícia.

O script não lê nenhum dado real: tudo sai de um gerador pseudoaleatório com semente
fixa. Por isso não existe caminho de volta para pessoas, contratos ou valores reais.

Uso: python scripts/generate_data.py backend/data
"""
import csv
import random
import sys
from datetime import date, timedelta
from pathlib import Path

rng = random.Random(20260101)
START, END = date(2025, 1, 1), date(2026, 6, 30)
TOTAL_USERS = 420

DEPARTMENTS = {
    "Atendimento": 22, "Vendas": 20, "Tecnologia": 18, "Produto": 9, "Marketing": 9,
    "Financeiro": 8, "Operações": 8, "Pessoas": 4, "Jurídico": 2,
}
LEVELS = ["Analista Júnior", "Analista Pleno", "Analista Sênior", "Especialista", "Coordenação"]


def moment(day: date) -> str:
    return f"{day} {rng.randint(8, 18):02d}:{rng.randint(0, 59):02d}:00"


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)

    with open(target / "costs.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["date", "amount"])
        for i in range(18):
            day = date(2025 + i // 12, i % 12 + 1, 10)
            writer.writerow([day, round(3000 + 60 * i + rng.uniform(-350, 350), 2)])

    names = list(DEPARTMENTS)
    centers = {d: [f"CC-{i + 1}{n:02d}" for n in range(1, 4)] for i, d in enumerate(names)}
    owners = {cc: f"Gestor {i:02d}" for i, cc in enumerate(sum(centers.values(), []), 1)}
    span = (END - START).days

    with (
        open(target / "users.csv", "w", newline="", encoding="utf-8") as uf,
        open(target / "activity_daily.csv", "w", newline="", encoding="utf-8") as af,
    ):
        users = csv.writer(uf, lineterminator="\n")
        activity = csv.writer(af, lineterminator="\n")
        users.writerow([
            "metabase_user_id", "is_active", "is_admin", "metabase_group", "department",
            "job_title", "cost_center", "owner", "last_login", "joined_at", "deactivated_at",
        ])
        activity.writerow([
            "date", "metabase_user_id", "is_active",
            "viewed_card", "viewed_dashboard", "viewed_collection",
        ])
        for user_id in range(1, TOTAL_USERS + 1):
            department = rng.choices(names, DEPARTMENTS.values())[0]
            center = rng.choice(centers[department])
            joined = START + timedelta(days=rng.randint(-300, span - 30))
            left = None
            if rng.random() < 0.35:
                first = max(joined, START) + timedelta(days=20)
                left = first + timedelta(days=rng.randint(0, max((END - first).days, 0)))
            engagement = 0 if rng.random() < 0.06 else rng.betavariate(2, 3)

            last_seen, day = None, max(joined, START)
            while day <= (left or END):
                chance = engagement * (1 if day.weekday() < 5 else 0.08)
                if rng.random() < chance:
                    last_seen = day
                    activity.writerow([
                        day, user_id, 1,
                        int(rng.random() < 0.55), int(rng.random() < 0.8),
                        int(rng.random() < 0.25),
                    ])
                day += timedelta(days=1)

            users.writerow([
                user_id, str(left is None).lower(), str(rng.random() < 0.02).lower(),
                f"Grupo {department}", department, rng.choice(LEVELS), center, owners[center],
                moment(last_seen) if last_seen else "", moment(joined),
                moment(left) if left else "",
            ])


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "backend/data"))
