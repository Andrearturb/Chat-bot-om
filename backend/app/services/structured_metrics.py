"""Métricas em cima do conjunto filtrado do chat: média por período, percentual e tempo médio.

A contagem simples continua em structured_query. Aqui o número é calculado no banco (ou, no
caso da média por período, dividido por unidades de tempo contadas de forma exata), nunca
estimado pelo modelo.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, asc, desc, extract, func, select
from sqlalchemy.orm import Session

from app.schemas.structured_query import StructuredQueryRequest, StructuredQueryState
from app.services import structured_query as sq

DEFAULT_METRIC_UNIT = "month"
DEFAULT_DAYS_TO = "completion_date"
METRIC_UNITS = ("day", "week", "month", "year")
# O que pode sair do denominador de um percentual: uma dimensão, ou "total" (tudo menos o período).
PERCENT_OF_VALUES = {"total", "status", "sla_late", *sq.TEXT_FIELDS, "location_term"}
# Filtros que descrevem uma característica do chamado, não onde ele está: "qual % dos chamados
# de Natal estão concluídos?" tem a característica "concluído" e o escopo "Natal".
CHARACTERISTIC_FIELDS = ("status", "statuses", "sla_late", "missing_field", "present_field")
SCOPE_FIELDS = (*sq.TEXT_FIELDS, "location_term")


def _today() -> date:
    return date.today()


def validate_metric(query_shape: str, state: StructuredQueryState) -> None:
    metric = state.metric
    if metric is None:
        if state.metric_unit is not None or state.percent_of is not None or state.days_to is not None:
            raise sq.StructuredQueryError(
                "metric_unit/percent_of/days_to exigem metric (average, percent ou avg_days)."
            )
        return

    if query_shape not in {"count", "group", "ranking"}:
        raise sq.StructuredQueryError("metric só pode ser usada com count, group ou ranking.")
    if state.metric_unit is not None and metric != "average":
        raise sq.StructuredQueryError("metric_unit só vale para metric=average.")
    if state.percent_of is not None:
        if metric != "percent":
            raise sq.StructuredQueryError("percent_of só vale para metric=percent.")
        if state.percent_of not in PERCENT_OF_VALUES:
            raise sq.StructuredQueryError(f"percent_of inválido: {state.percent_of}.")
    if state.days_to is not None and metric != "avg_days":
        raise sq.StructuredQueryError("days_to só vale para metric=avg_days.")
    if metric in {"average", "avg_days"} and state.group_by in sq.TIME_GROUPS:
        raise sq.StructuredQueryError(
            f"metric={metric} não combina com agrupamento por mês ou ano."
        )


# --------------------------------------------------------------------------- média por período


def _period_bounds(
    db: Session, state: StructuredQueryState, scope_predicate: Any | None
) -> tuple[date, date] | None:
    """Primeiro e último dia do período da pergunta.

    Ano/mês e start/end_date definem o período; o lado que a pergunta deixa em aberto vem do
    primeiro/último chamado do conjunto filtrado. O fim nunca passa de hoje: "em 2026" no meio
    do ano divide pelos meses que já passaram, não por doze.
    """
    column = sq.DATE_FIELDS[state.date_field or sq.DEFAULT_TIME_GROUP_DATE_FIELD]
    start: date | None = None
    end: date | None = None

    if state.year is not None:
        start = date(state.year, state.month or 1, 1)
        end = (
            sq._next_month(state.year, state.month) - timedelta(days=1)
            if state.month
            else date(state.year, 12, 31)
        )
    if state.start_date is not None:
        given = sq._parse_date(state.start_date, "start_date")
        start = max(start, given) if start else given
    if state.end_date is not None:
        given = sq._parse_date(state.end_date, "end_date")
        end = min(end, given) if end else given

    if start is None or end is None:
        predicates = sq._build_predicates(state)
        if scope_predicate is not None:
            predicates.append(scope_predicate)
        predicates.append(column.is_not(None))
        first, last = db.execute(
            sq._with_center(select(func.min(column), func.max(column))).where(and_(*predicates))
        ).one()
        if first is None or last is None:
            return None
        start = start or _as_date(first)
        end = end or _as_date(last)

    end = min(end, _today())
    return (start, end) if end >= start else None


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)).date()


def months_in_period(start: date, end: date) -> float:
    """Meses do período; mês parcial conta pela fração de dias coberta (jan inteiro = 1,0)."""
    total = 0.0
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        days_in_month = calendar.monthrange(cursor.year, cursor.month)[1]
        month_end = date(cursor.year, cursor.month, days_in_month)
        covered = (min(end, month_end) - max(start, cursor)).days + 1
        total += covered / days_in_month
        cursor = sq._next_month(cursor.year, cursor.month)
    return total


def units_in_period(start: date, end: date, unit: str) -> float:
    days = (end - start).days + 1
    if unit == "day":
        return float(days)
    if unit == "week":
        return days / 7
    months = months_in_period(start, end)
    return months / 12 if unit == "year" else months


def _apply_average(
    db: Session,
    request: StructuredQueryRequest,
    response: dict[str, Any],
    scope_predicate: Any | None,
) -> dict[str, Any]:
    state = request.state
    unit = state.metric_unit or DEFAULT_METRIC_UNIT
    bounds = _period_bounds(db, state, scope_predicate)
    units = units_in_period(*bounds, unit) if bounds else None

    for row in response["rows"]:
        total = row.get("total") or 0
        row["average"] = round(total / units, 1) if units else None

    total = response["rows"][0].get("total") if request.query_shape == "count" else None
    response["columns"] = [*response["columns"], "average"]
    response["metric"] = {
        "kind": "average",
        "unit": unit,
        "units": round(units, 2) if units else None,
        "period_start": bounds[0].isoformat() if bounds else None,
        "period_end": bounds[1].isoformat() if bounds else None,
        "total": total,
        "average": response["rows"][0]["average"] if request.query_shape == "count" else None,
    }
    return response


# --------------------------------------------------------------------------- percentual


def percent_base_state(state: StructuredQueryState) -> tuple[StructuredQueryState, list[str]]:
    """Estado do denominador: o conjunto da pergunta sem o que ela quer comparar.

    percent_of explícito manda ("total" tira todos os filtros menos o período). Sem ele: se há
    uma característica (concluído, atrasado, sem fornecedor…), ela sai e o escopo fica; senão,
    saem os filtros de dimensão e o denominador é o total do período.
    """
    update: dict[str, Any] = {"metric": None, "percent_of": None}
    relaxed: list[str] = []

    def drop(*fields: str) -> None:
        for field in fields:
            value = getattr(state, field)
            if value not in (None, []):
                update[field] = None
                relaxed.append(field)

    multi = state.multi_filters
    target = state.percent_of
    if target == "total":
        drop(*SCOPE_FIELDS, *CHARACTERISTIC_FIELDS)
        scope_all = True
    elif target == "status":
        drop("status", "statuses")
        scope_all = False
    elif target == "sla_late":
        drop("sla_late")
        scope_all = False
    elif target is not None:
        drop(target)
        scope_all = False
        if multi is not None and getattr(multi, target, None):
            update["multi_filters"] = multi.model_copy(update={target: None})
    elif any(getattr(state, field) not in (None, []) for field in CHARACTERISTIC_FIELDS):
        drop(*CHARACTERISTIC_FIELDS)
        scope_all = False
    else:
        drop(*SCOPE_FIELDS)
        scope_all = True

    if scope_all and multi is not None:
        update["multi_filters"] = None
        relaxed.append("multi_filters")

    return state.model_copy(update=update), relaxed


def _count(
    db: Session,
    state: StructuredQueryState,
    scope_predicate: Any | None,
    extra: Any | None = None,
) -> int:
    predicates = sq._build_predicates(state)
    if scope_predicate is not None:
        predicates.append(scope_predicate)
    if extra is not None:
        predicates.append(extra)
    statement = sq._with_center(select(func.count().label("total")))
    if predicates:
        statement = statement.where(and_(*predicates))
    return int(db.execute(statement).scalar_one() or 0)


def _percent(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 1) if denominator else None


def _apply_percent(
    db: Session,
    request: StructuredQueryRequest,
    response: dict[str, Any],
    scope_predicate: Any | None,
) -> dict[str, Any]:
    state = request.state

    if request.query_shape == "count":
        base, relaxed = percent_base_state(state)
        numerator = response["rows"][0]["total"]
        denominator = _count(db, base, scope_predicate)
        percent = _percent(numerator, denominator)
        response["rows"][0]["percent"] = percent
        response["columns"] = [*response["columns"], "percent"]
        response["metric"] = {
            "kind": "percent",
            "numerator": numerator,
            "denominator": denominator,
            "percent": percent,
            "relaxed": relaxed,
        }
        return response

    # group/ranking: cada linha é a participação no total do conjunto filtrado. Agrupado por
    # mês/ano, só entram chamados que têm a data do evento (os mesmos das linhas).
    extra = None
    if state.group_by in sq.TIME_GROUPS:
        extra = sq.DATE_FIELDS[state.date_field or sq.DEFAULT_TIME_GROUP_DATE_FIELD].is_not(None)
    denominator = _count(db, state, scope_predicate, extra)
    for row in response["rows"]:
        row["percent"] = _percent(row.get("total") or 0, denominator)
    response["columns"] = [*response["columns"], "percent"]
    response["metric"] = {"kind": "percent", "denominator": denominator, "relaxed": []}
    return response


# --------------------------------------------------------------------------- tempo médio


def _days_between(start_column: Any, end_column: Any, dialect: str) -> Any:
    if dialect == "sqlite":
        return func.julianday(end_column) - func.julianday(start_column)
    return extract("epoch", end_column - start_column) / 86400.0


def _apply_avg_days(
    db: Session,
    request: StructuredQueryRequest,
    response: dict[str, Any],
    scope_predicate: Any | None,
) -> dict[str, Any]:
    state = request.state
    days_to = state.days_to or DEFAULT_DAYS_TO
    start_column = sq.DATE_FIELDS["created_on"]
    end_column = sq.DATE_FIELDS[days_to]
    days = _days_between(start_column, end_column, db.get_bind().dialect.name)

    predicates = sq._build_predicates(state)
    if scope_predicate is not None:
        predicates.append(scope_predicate)
    # Só entra quem tem as duas pontas, na ordem certa.
    predicates.extend((start_column.is_not(None), end_column.is_not(None), end_column >= start_column))

    if request.query_shape == "count":
        statement = select(func.avg(days).label("avg_days"), func.count().label("total"))
    else:
        group_column = sq.GROUP_FIELDS[state.group_by]
        if request.query_shape == "ranking" and state.group_by in sq.TEXT_FIELDS:
            predicates.append(group_column.is_not(None))
            predicates.append(func.trim(group_column) != "")
        order = asc("avg_days") if state.ranking_order == "asc" else desc("avg_days")
        statement = (
            select(
                group_column.label(state.group_by),
                func.avg(days).label("avg_days"),
                func.count().label("total"),
            )
            .group_by(group_column)
            .order_by(order, asc(group_column))
        )
        if request.query_shape == "ranking":
            statement = statement.limit(state.limit)
        elif state.limit is not None:
            statement = statement.limit(state.limit)

    statement = sq._with_center(statement).where(and_(*predicates))
    result = db.execute(statement)
    rows = []
    for raw in result.mappings().all():
        row = dict(raw)
        row["avg_days"] = round(float(row["avg_days"]), 1) if row["avg_days"] is not None else None
        row["total"] = int(row["total"] or 0)
        rows.append(row)

    response["columns"] = list(result.keys())
    response["rows"] = rows
    response["row_count"] = len(rows)
    first = rows[0] if rows and request.query_shape == "count" else None
    response["metric"] = {
        "kind": "avg_days",
        "days_to": days_to,
        "average": first["avg_days"] if first else None,
        "sample": first["total"] if first else None,
    }
    return response


def apply_metric(
    db: Session,
    request: StructuredQueryRequest,
    response: dict[str, Any],
    scope_predicate: Any | None = None,
) -> dict[str, Any]:
    """Enriquece (ou, no tempo médio, refaz) o resultado de count/group/ranking."""
    metric = request.state.metric
    if metric == "average":
        return _apply_average(db, request, response, scope_predicate)
    if metric == "percent":
        return _apply_percent(db, request, response, scope_predicate)
    if metric == "avg_days":
        return _apply_avg_days(db, request, response, scope_predicate)
    return response
