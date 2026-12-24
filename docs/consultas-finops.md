# Consultas de FinOps

Consultas prontas para o **Editor SQL** da Nisabase. Todas rodam sobre a base fictícia do repositório.

**Critério de licença ativa:** o usuário conta em um mês se já estava cadastrado e ainda não havia sido desativado no último dia daquele mês, tenha usado a ferramenta ou não. É o critério usual em contratos cobrados por usuário habilitado.

## Licenças ativas por mês

```sql
SELECT c.data_parsed::DATE AS mes, COUNT(*) AS licencas_ativas
FROM contract_costs c
JOIN dim_users u ON u.joined_at <= LAST_DAY(c.data_parsed)
  AND (u.deactivated_at IS NULL OR u.deactivated_at > LAST_DAY(c.data_parsed))
GROUP BY 1 ORDER BY 1
```

## Custo por licença ativa

```sql
SELECT c.data_parsed::DATE AS mes,
       ROUND(ANY_VALUE(c.valor_clean) / COUNT(*), 2) AS custo_por_licenca
FROM contract_costs c
JOIN dim_users u ON u.joined_at <= LAST_DAY(c.data_parsed)
  AND (u.deactivated_at IS NULL OR u.deactivated_at > LAST_DAY(c.data_parsed))
GROUP BY 1 ORDER BY 1
```

## Custo acumulado

```sql
SELECT data_parsed::DATE AS mes,
       ROUND(SUM(valor_clean) OVER (ORDER BY data_parsed), 2) AS custo_acumulado
FROM contract_costs ORDER BY 1
```

## Rateio por responsável do centro de custo

Divide o custo de cada mês igualmente entre as licenças ativas naquele mês e soma por responsável.

```sql
WITH base AS (
  SELECT c.data_parsed, c.valor_clean, u.owner,
         COUNT(*) OVER (PARTITION BY c.data_parsed) AS licencas
  FROM contract_costs c
  JOIN dim_users u ON u.joined_at <= LAST_DAY(c.data_parsed)
    AND (u.deactivated_at IS NULL OR u.deactivated_at > LAST_DAY(c.data_parsed))
)
SELECT owner, ROUND(SUM(valor_clean / licencas), 2) AS custo_rateado
FROM base GROUP BY 1 ORDER BY 2 DESC
```

## Licenças sem uso nos últimos 30 dias

```sql
SELECT u.department, COUNT(*) AS licencas_sem_uso
FROM dim_users u
WHERE u.is_active = 'true'
  AND NOT EXISTS (
    SELECT 1 FROM user_activity a
    WHERE a.metabase_user_id = u.metabase_user_id
      AND a.date_parsed > (SELECT MAX(date_parsed) FROM user_activity) - INTERVAL 30 DAY
  )
GROUP BY 1 ORDER BY 2 DESC
```

## Limites do modelo

O rateio usa o valor de cada mês como ele aparece na base. Contratos anuais, licenças adicionais proporcionais e cobranças que chegam no mês seguinte ao uso exigem distribuir o valor pelo período de vigência antes de ratear.
