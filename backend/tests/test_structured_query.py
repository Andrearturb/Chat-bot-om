from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.service import Service
from app.models.upload import Upload
from app.schemas.structured_query import StructuredQueryRequest
from app.services.structured_query import (
    StructuredQueryError,
    build_structured_query,
    execute_structured_query,
)
from tests.store_factory import add_center


@pytest.fixture
def structured_db() -> Session:
    engine = create_engine("sqlite:///:memory:")
    from app.db.base import Base

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    upload = Upload(source_file_name="structured-test", total_rows=5)
    session.add(upload)
    session.flush()

    rows = [
        dict(ticket="1001", status="Em atendimento", store_name="Loja A", praca="Natal", category="Elétrica", subcategory="Luz", service_description="Troca de luminária", analyst_responsible="Ana", supplier="Acme", requester="Rui", created_on=datetime(2026, 8, 1), completion_date=None, visit_date=datetime(2026, 8, 2)),
        dict(ticket="1002", status="Em Aberto", store_name="Loja A", praca="Natal", category="Elétrica", subcategory="Tomada", analyst_responsible="Ana", supplier=None, requester="Rui", created_on=datetime(2026, 8, 10), completion_date=None, visit_date=None),
        dict(ticket="1003", status="Concluído", store_name="Loja B", praca="Trairi", category="Civil", subcategory="Pintura", analyst_responsible="Bia", supplier="Beta", requester="Lia", created_on=datetime(2026, 8, 20), completion_date=datetime(2026, 8, 21), visit_date=datetime(2026, 8, 22)),
        dict(ticket="1004", status="Em atendimento", store_name="Trairi Central", praca="Fortaleza", category="Elétrica", subcategory="Luz", analyst_responsible="Bia", supplier=None, requester="Rui", created_on=datetime(2026, 7, 31), completion_date=None, visit_date=datetime(2026, 8, 5)),
        dict(ticket="1005", status="Pendente de aprovação", store_name="Loja C", praca="Natal", category=None, subcategory=None, analyst_responsible=None, supplier="Acme", requester="Lia", created_on=datetime(2026, 9, 1), completion_date=None, visit_date=None),
    ]
    center_ids = {}
    for row in rows:
        name = row.pop("store_name")
        if name not in center_ids:
            center_ids[name] = len(center_ids) + 1
            add_center(session, center_ids[name], name, praca=row["praca"])
        session.add(Service(upload_id=upload.id, tape_center_record_id=center_ids[name], **row))
    session.commit()

    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def request(query_shape: str, **state) -> StructuredQueryRequest:
    return StructuredQueryRequest(query_shape=query_shape, state=state)


def test_count_sem_filtros(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status"))
    assert result["rows"] == [{"total": 5}]


def test_count_praca_e_status(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", praca="Natal", statuses=["Em atendimento"]))
    assert result["rows"] == [{"total": 1}]


def test_list_praca_statuses_multiplos(structured_db):
    result = execute_structured_query(structured_db, request("list", event="current_status", praca="Natal", statuses=["Em Aberto", "Em atendimento"]))
    assert [row["ticket"] for row in result["rows"]] == ["1001", "1002"]
    assert result["columns"] == [
        "ticket",
        "status",
        "created_on",
        "store_name",
        "praca",
        "category",
        "subcategory",
        "service_description",
        "completion_date",
        "visit_date",
        "analyst_responsible",
        "supplier",
        "requester",
    ]
    assert result["rows"][0]["service_description"] == "Troca de luminária"
    assert all("service_description" in row for row in result["rows"])


def test_location_term_aplica_store_ou_praca(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", location_term="Trairi"))
    assert result["rows"] == [{"total": 1}]


def test_filtros_textuais_e_classificacao(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", store_name="loja a", analyst_responsible="ana", supplier="acme", requester="rui", category="elétrica", subcategory="luz"))
    assert result["rows"] == [{"total": 1}]


def test_missing_field_supplier(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", missing_field="supplier"))
    assert result["rows"] == [{"total": 2}]


@pytest.fixture
def fornecedor_db() -> Session:
    """Fornecedor cadastrado como 'CNPJ - Nome', igual à base real — não como só o nome."""
    engine = create_engine("sqlite:///:memory:")
    from app.db.base import Base

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    upload = Upload(source_file_name="fornecedor-test", total_rows=2)
    session.add(upload)
    session.flush()
    add_center(session, 1, "Loja A", praca="Natal")
    session.add_all([
        Service(upload_id=upload.id, ticket="2001", status="Em Aberto", tape_center_record_id=1, praca="Natal",
                category="Civil", supplier="54.311.132/0001-63 - ALESSANDRO DA SILVA SANTANA",
                created_on=datetime(2026, 9, 1)),
        Service(upload_id=upload.id, ticket="2002", status="Em Aberto", tape_center_record_id=1, praca="Natal",
                category="Civil", supplier="11.222.333/0001-44 - BETA SERVIÇOS LTDA",
                created_on=datetime(2026, 9, 2)),
    ])
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def test_fornecedor_com_cnpj_encontra_pelo_nome(fornecedor_db):
    """A IA extrai só o nome da mensagem do usuário; o cadastro guarda 'CNPJ - Nome'."""
    result = execute_structured_query(
        fornecedor_db, request("count", event="current_status", supplier="Alessandro da Silva Santana"))
    assert result["rows"] == [{"total": 1}]


def test_fornecedor_por_trecho_nao_casa_com_outro_fornecedor(fornecedor_db):
    """Substring não pode virar correspondência cruzada entre fornecedores diferentes."""
    result = execute_structured_query(
        fornecedor_db, request("count", event="current_status", supplier="Beta"))
    assert result["rows"] == [{"total": 1}]
    result = execute_structured_query(
        fornecedor_db, request("list", event="current_status", supplier="Beta"))
    assert [row["ticket"] for row in result["rows"]] == ["2002"]


@pytest.mark.parametrize(
    ("event", "date_field"),
    [("opened", "created_on"), ("completed", "completion_date"), ("visited", "visit_date")],
)
def test_eventos_por_mes(structured_db, event, date_field):
    result = execute_structured_query(structured_db, request("count", event=event, date_field=date_field, year=2026, month=8))
    assert result["rows"] == [{"total": 3 if event == "opened" else 1 if event == "completed" else 3}]


def test_current_status_com_coorte_historica(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", date_field="created_on", year=2026, month=8, statuses=["Em atendimento"]))
    assert result["rows"] == [{"total": 1}]


def test_group_por_store_e_category(structured_db):
    store_result = execute_structured_query(structured_db, request("group", event="current_status", group_by="store_name"))
    category_result = execute_structured_query(structured_db, request("group", event="current_status", group_by="category"))
    assert store_result["rows"][0] == {"store_name": "Loja A", "total": 2}
    assert category_result["rows"][0] == {"category": "Elétrica", "total": 3}


def test_ranking_com_limite(structured_db):
    result = execute_structured_query(structured_db, request("ranking", event="current_status", statuses=["Em atendimento"], group_by="store_name", limit=5))
    assert result["rows"] == [{"store_name": "Loja A", "total": 1}, {"store_name": "Trairi Central", "total": 1}]


def test_year_sem_month_e_datas_inclusivas(structured_db):
    year_result = execute_structured_query(structured_db, request("count", event="opened", date_field="created_on", year=2026))
    range_result = execute_structured_query(structured_db, request("count", event="opened", date_field="created_on", start_date="2026-08-10", end_date="2026-08-20"))
    assert year_result["rows"] == [{"total": 5}]
    assert range_result["rows"] == [{"total": 2}]


def test_status_legado_quando_statuses_nulo(structured_db):
    result = execute_structured_query(structured_db, request("count", event="current_status", status="Concluído", statuses=None))
    assert result["rows"] == [{"total": 1}]


@pytest.mark.parametrize(
    "payload",
    [
        request("group", group_by=None),
        request("ranking", group_by="store_name", limit=None),
        request("count", missing_field="password"),
        request("count", group_by="services"),
        request("count", event="opened", date_field="completion_date", year=2026),
    ],
)
def test_estado_incompativel_rejeitado(payload):
    with pytest.raises(StructuredQueryError):
        build_structured_query(payload)


def test_status_invalido_rejeitado():
    with pytest.raises(StructuredQueryError, match="statuses inválidos"):
        build_structured_query(request("count", statuses=["Aberto OR 1=1"]))


def test_date_field_invalido_rejeitado_no_schema():
    with pytest.raises(ValueError):
        request("count", date_field="synced_at", year=2026)


def test_valor_com_apostrofo_e_injecao_sao_parametrizados(structured_db):
    payload = request("count", praca="Natal' OR 1=1 --")
    statement, _ = build_structured_query(payload)
    compiled = statement.compile(structured_db.get_bind())
    assert "Natal' OR 1=1 --" not in str(compiled)
    assert execute_structured_query(structured_db, payload)["rows"] == [{"total": 0}]


def test_list_tem_limite_de_seguranca(structured_db):
    result = execute_structured_query(structured_db, request("list"))
    assert result["truncated"] is False
    assert result["row_count"] == 5


def test_list_limit_e_mais_recentes(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            list_limit=3,
            sort_by="created_on",
            sort_order="desc",
        ),
    )

    assert [row["ticket"] for row in result["rows"]] == ["1005", "1003", "1002"]
    assert result["row_count"] == 3
    assert result["total_count"] == 5
    assert result["list_limit"] == 3
    assert result["sort_by"] == "created_on"
    assert result["sort_order"] == "desc"
    assert result["truncated"] is False


def test_list_limit_e_mais_antigos(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            list_limit=2,
            sort_by="created_on",
            sort_order="asc",
        ),
    )

    assert [row["ticket"] for row in result["rows"]] == ["1004", "1001"]
    assert result["row_count"] == 2
    assert result["total_count"] == 5
    assert result["truncated"] is False


def test_list_sort_por_data_de_conclusao(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="completed",
            date_field="completion_date",
            year=2026,
            list_limit=1,
            sort_by="completion_date",
            sort_order="desc",
        ),
    )

    assert [row["ticket"] for row in result["rows"]] == ["1003"]
    assert result["total_count"] == 1


def test_list_options_rejeitadas_fora_de_list():
    with pytest.raises(StructuredQueryError, match="só podem ser usados"):
        build_structured_query(
            request(
                "count",
                list_limit=10,
                sort_by="created_on",
                sort_order="desc",
            )
        )


def test_sort_order_exige_sort_by():
    with pytest.raises(StructuredQueryError, match="sort_order exige sort_by"):
        build_structured_query(request("list", sort_order="desc"))


def test_sort_by_exige_sort_order():
    with pytest.raises(StructuredQueryError, match="sort_by exige sort_order"):
        build_structured_query(request("list", sort_by="created_on"))


def comparison_request(dimension: str, items: list[dict], **state) -> StructuredQueryRequest:
    return StructuredQueryRequest(
        query_shape="comparison",
        state=state,
        comparison={"dimension": dimension, "items": items},
    )


def test_comparison_periodos_calcula_diferenca_e_percentual(structured_db):
    result = execute_structured_query(
        structured_db,
        comparison_request(
            "period",
            [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            event="opened",
            date_field="created_on",
        ),
    )

    assert result["rows"] == [
        {"label": "Julho de 2026", "total": 1},
        {"label": "Agosto de 2026", "total": 3},
    ]
    assert result["comparison"] == {
        "dimension": "period",
        "base_label": "Julho de 2026",
        "target_label": "Agosto de 2026",
        "difference": 2,
        "percentage_change": 200.0,
        "direction": "increase",
    }


def test_comparison_pracas_preserva_filtro_comum_de_status(structured_db):
    result = execute_structured_query(
        structured_db,
        comparison_request(
            "praca",
            [
                {"label": "Natal", "value": "Natal"},
                {"label": "Fortaleza", "value": "Fortaleza"},
            ],
            event="current_status",
            statuses=["Em atendimento"],
        ),
    )

    assert result["rows"] == [
        {"label": "Natal", "total": 1},
        {"label": "Fortaleza", "total": 1},
    ]
    assert result["comparison"]["difference"] == 0
    assert result["comparison"]["percentage_change"] == 0.0
    assert result["comparison"]["direction"] == "stable"


def test_comparison_statuses_forca_status_atual(structured_db):
    result = execute_structured_query(
        structured_db,
        comparison_request(
            "status",
            [
                {"label": "Em Aberto", "value": "Em Aberto"},
                {"label": "Concluído", "value": "Concluído"},
            ],
        ),
    )

    assert result["rows"] == [
        {"label": "Em Aberto", "total": 1},
        {"label": "Concluído", "total": 1},
    ]


def test_comparison_percentual_nulo_quando_base_zero(structured_db):
    result = execute_structured_query(
        structured_db,
        comparison_request(
            "praca",
            [
                {"label": "Inexistente", "value": "Inexistente"},
                {"label": "Natal", "value": "Natal"},
            ],
            event="current_status",
        ),
    )

    assert result["comparison"]["difference"] == 3
    assert result["comparison"]["percentage_change"] is None
    assert result["comparison"]["direction"] == "increase"


def test_comparison_periodo_exige_date_field():
    payload = comparison_request(
        "period",
        [
            {"year": 2026, "month": 7},
            {"year": 2026, "month": 8},
        ],
    )

    with pytest.raises(StructuredQueryError, match="exige date_field"):
        execute_structured_query(None, payload)


def test_comparison_exige_exatamente_dois_itens_no_schema():
    with pytest.raises(ValueError):
        comparison_request(
            "praca",
            [{"label": "Natal", "value": "Natal"}],
            event="current_status",
        )


def test_comparison_breakdown_por_loja_ordena_maiores_reducoes(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_by": "store_name",
            "breakdown_order": "decrease",
            "breakdown_limit": 5,
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["comparison"]["breakdown_by"] == "store_name"
    assert result["comparison"]["breakdown_order"] == "decrease"
    assert result["breakdown"] == [
        {
            "label": "Trairi Central",
            "base_total": 1,
            "target_total": 0,
            "difference": -1,
            "percentage_change": -100.0,
            "direction": "decrease",
        }
    ]


def test_comparison_breakdown_maior_variacao_com_limite(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_by": "store_name",
            "breakdown_order": "absolute_change",
            "breakdown_limit": 1,
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["breakdown"] == [
        {
            "label": "Loja A",
            "base_total": 0,
            "target_total": 2,
            "difference": 2,
            "percentage_change": None,
            "direction": "increase",
        }
    ]


def test_comparison_breakdown_rejeita_mesma_dimensao(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "current_status"},
        comparison={
            "dimension": "praca",
            "items": [
                {"label": "Natal", "value": "Natal"},
                {"label": "Fortaleza", "value": "Fortaleza"},
            ],
            "breakdown_by": "praca",
            "breakdown_order": "absolute_change",
        },
    )

    with pytest.raises(StructuredQueryError, match="não pode repetir"):
        execute_structured_query(structured_db, payload)


def test_comparison_breakdown_order_exige_breakdown_by(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_order": "decrease",
        },
    )

    with pytest.raises(StructuredQueryError, match="exigem comparison.breakdown_by"):
        execute_structured_query(structured_db, payload)


def test_comparison_drivers_padrao_decompoe_categoria_e_loja(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "analysis_mode": "drivers",
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["comparison"]["analysis_mode"] == "drivers"
    assert result["comparison"]["driver_dimensions"] == ["category", "store_name"]
    assert result["comparison"]["driver_limit"] == 3

    analysis = result["driver_analysis"]
    assert analysis["mode"] == "drivers"
    assert analysis["net_difference"] == 2
    assert analysis["direction"] == "increase"

    category = analysis["dimensions"][0]
    assert category["dimension"] == "category"
    assert category["gross_driver_change"] == 2
    assert category["gross_offset_change"] == 0
    assert category["top_drivers"] == [
        {
            "label": "Civil",
            "base_total": 0,
            "target_total": 1,
            "difference": 1,
            "percentage_change": None,
            "direction": "increase",
            "contribution_pct": 50.0,
        },
        {
            "label": "Elétrica",
            "base_total": 1,
            "target_total": 2,
            "difference": 1,
            "percentage_change": 100.0,
            "direction": "increase",
            "contribution_pct": 50.0,
        },
    ]

    store = analysis["dimensions"][1]
    assert store["dimension"] == "store_name"
    assert store["gross_driver_change"] == 3
    assert store["gross_offset_change"] == 1
    assert store["top_drivers"][0]["label"] == "Loja A"
    assert store["top_drivers"][0]["difference"] == 2
    assert store["top_drivers"][0]["contribution_pct"] == 100.0
    assert store["offsets"] == [
        {
            "label": "Trairi Central",
            "base_total": 1,
            "target_total": 0,
            "difference": -1,
            "percentage_change": -100.0,
            "direction": "decrease",
            "contribution_pct": -50.0,
        }
    ]


def test_comparison_drivers_respeita_dimensao_e_limite(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "analysis_mode": "drivers",
            "driver_dimensions": ["store_name"],
            "driver_limit": 1,
        },
    )

    result = execute_structured_query(structured_db, payload)
    analysis = result["driver_analysis"]

    assert result["comparison"]["driver_dimensions"] == ["store_name"]
    assert result["comparison"]["driver_limit"] == 1
    assert len(analysis["dimensions"]) == 1
    assert len(analysis["dimensions"][0]["top_drivers"]) == 1
    assert len(analysis["dimensions"][0]["offsets"]) == 1


def test_comparison_drivers_estavel_mostra_movimentos_sem_contribuicao(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "current_status", "statuses": ["Em atendimento"]},
        comparison={
            "dimension": "praca",
            "items": [
                {"label": "Natal", "value": "Natal"},
                {"label": "Fortaleza", "value": "Fortaleza"},
            ],
            "analysis_mode": "drivers",
            "driver_dimensions": ["store_name"],
        },
    )

    result = execute_structured_query(structured_db, payload)
    analysis = result["driver_analysis"]

    assert analysis["net_difference"] == 0
    assert analysis["direction"] == "stable"
    assert all(
        row["contribution_pct"] is None
        for row in analysis["dimensions"][0]["top_drivers"]
    )


def test_comparison_drivers_rejeita_breakdown_simultaneo(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_by": "category",
            "analysis_mode": "drivers",
            "driver_dimensions": ["category"],
        },
    )

    with pytest.raises(StructuredQueryError, match="não deve ser combinado"):
        execute_structured_query(structured_db, payload)


def test_multi_filters_store_name_funciona_com_or(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            multi_filters={"store_name": ["Loja A", "Loja B"]},
        ),
    )

    assert [row["ticket"] for row in result["rows"]] == ["1001", "1002", "1003"]


def test_multi_filters_combinam_dimensoes_com_and(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            multi_filters={
                "category": ["Elétrica", "Civil"],
                "supplier": ["Acme", "Beta"],
            },
        ),
    )

    assert [row["ticket"] for row in result["rows"]] == ["1001", "1003"]


def test_contextual_selection_top_driver_vira_filtro_multiplo(structured_db):
    payload = StructuredQueryRequest(
        query_shape="list",
        state={"event": "opened", "date_field": "created_on"},
        selection_context={
            "source": "previous_comparison",
            "mode": "top_drivers",
            "dimension": "store_name",
            "limit": 1,
            "source_state": {"event": "opened", "date_field": "created_on"},
            "source_comparison": {
                "dimension": "period",
                "items": [
                    {"label": "Julho de 2026", "year": 2026, "month": 7},
                    {"label": "Agosto de 2026", "year": 2026, "month": 8},
                ],
                "analysis_mode": "drivers",
                "driver_dimensions": ["store_name"],
                "driver_limit": 1,
            },
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert [row["ticket"] for row in result["rows"]] == ["1001", "1002"]
    assert result["resolved_selection"] == {
        "source": "previous_comparison",
        "mode": "top_drivers",
        "dimension": "store_name",
        "values": ["Loja A"],
        "inherited_comparison_scope": True,
    }


def test_contextual_selection_offsets_preserva_escopo_da_comparacao(structured_db):
    payload = StructuredQueryRequest(
        query_shape="list",
        state={"event": "opened", "date_field": "created_on"},
        selection_context={
            "source": "previous_comparison",
            "mode": "offsets",
            "dimension": "store_name",
            "limit": 1,
            "source_state": {"event": "opened", "date_field": "created_on"},
            "source_comparison": {
                "dimension": "period",
                "items": [
                    {"label": "Julho de 2026", "year": 2026, "month": 7},
                    {"label": "Agosto de 2026", "year": 2026, "month": 8},
                ],
                "analysis_mode": "drivers",
                "driver_dimensions": ["store_name"],
                "driver_limit": 1,
            },
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert [row["ticket"] for row in result["rows"]] == ["1004"]
    assert result["resolved_selection"]["values"] == ["Trairi Central"]


def test_contextual_selection_breakdown_reutiliza_resultado_anterior(structured_db):
    payload = StructuredQueryRequest(
        query_shape="count",
        state={"event": "opened", "date_field": "created_on"},
        selection_context={
            "source": "previous_comparison",
            "mode": "breakdown",
            "dimension": "store_name",
            "limit": 1,
            "source_state": {"event": "opened", "date_field": "created_on"},
            "source_comparison": {
                "dimension": "period",
                "items": [
                    {"label": "Julho de 2026", "year": 2026, "month": 7},
                    {"label": "Agosto de 2026", "year": 2026, "month": 8},
                ],
                "breakdown_by": "store_name",
                "breakdown_order": "decrease",
                "breakdown_limit": 1,
            },
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["rows"] == [{"total": 1}]
    assert result["resolved_selection"]["values"] == ["Trairi Central"]


def test_contextual_selection_comparison_items(structured_db):
    payload = StructuredQueryRequest(
        query_shape="count",
        state={"event": "current_status"},
        selection_context={
            "source": "previous_comparison",
            "mode": "comparison_items",
            "dimension": "praca",
            "source_state": {"event": "current_status"},
            "source_comparison": {
                "dimension": "praca",
                "items": [
                    {"label": "Natal", "value": "Natal"},
                    {"label": "Fortaleza", "value": "Fortaleza"},
                ],
            },
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["rows"] == [{"total": 4}]
    assert result["resolved_selection"]["values"] == ["Natal", "Fortaleza"]


def test_drilldown_explicit_category_filter_with_store_breakdown(structured_db):
    """Preserva a comparação e aprofunda uma categoria por loja."""
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={
            "event": "opened",
            "date_field": "created_on",
            "category": "Elétrica",
        },
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_by": "store_name",
            "breakdown_order": "increase",
            "breakdown_limit": 5,
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["rows"] == [
        {"label": "Julho de 2026", "total": 1},
        {"label": "Agosto de 2026", "total": 2},
    ]
    assert result["comparison"]["breakdown_by"] == "store_name"
    assert result["comparison"]["breakdown_order"] == "increase"
    assert result["breakdown"] == [
        {
            "label": "Loja A",
            "base_total": 0,
            "target_total": 2,
            "difference": 2,
            "percentage_change": None,
            "direction": "increase",
        }
    ]


def test_drilldown_contextual_top_category_then_breakdown_by_store(structured_db):
    """Permite usar a primeira categoria driver como filtro e aprofundar por loja."""
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on"},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
            "breakdown_by": "store_name",
            "breakdown_order": "increase",
            "breakdown_limit": 5,
        },
        selection_context={
            "source": "previous_comparison",
            "mode": "top_drivers",
            "dimension": "category",
            "limit": 1,
            "source_state": {"event": "opened", "date_field": "created_on"},
            "source_comparison": {
                "dimension": "period",
                "items": [
                    {"label": "Julho de 2026", "year": 2026, "month": 7},
                    {"label": "Agosto de 2026", "year": 2026, "month": 8},
                ],
                "analysis_mode": "drivers",
                "driver_dimensions": ["category"],
                "driver_limit": 3,
            },
        },
    )

    result = execute_structured_query(structured_db, payload)

    assert result["resolved_selection"]["dimension"] == "category"
    assert result["resolved_selection"]["values"] == ["Civil"]
    assert result["rows"] == [
        {"label": "Julho de 2026", "total": 0},
        {"label": "Agosto de 2026", "total": 1},
    ]
    assert result["breakdown"] == [
        {
            "label": "Loja B",
            "base_total": 0,
            "target_total": 1,
            "difference": 1,
            "percentage_change": None,
            "direction": "increase",
        }
    ]


# ── Exclusões ("exceto os de …") ─────────────────────────────────────────────
# Um chamado é excluído quando casa TODAS as dimensões de ALGUM grupo.
# Chamado com campo vazio nunca é excluído por engano.


def _tickets(result) -> list[str]:
    return [row["ticket"] for row in result["rows"]]


def test_exclusao_simples_mantem_chamado_com_campo_vazio(structured_db):
    result = execute_structured_query(
        structured_db,
        request("list", event="current_status", exclusions=[{"subcategory": ["Luz"]}]),
    )

    # 1005 não tem subcategoria: continua na lista.
    assert _tickets(result) == ["1002", "1003", "1005"]


def test_exclusao_composta_remove_so_a_intersecao(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            exclusions=[{"subcategory": ["Luz"], "praca": ["Natal"]}],
        ),
    )

    # Só 1001 é "Luz" E "Natal"; 1004 é "Luz" de Fortaleza e fica.
    assert _tickets(result) == ["1002", "1003", "1004", "1005"]


def test_varios_grupos_de_exclusao_somam(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            exclusions=[{"subcategory": ["Luz"]}, {"praca": ["Trairi"]}],
        ),
    )

    assert _tickets(result) == ["1002", "1005"]


def test_exclusao_combina_com_filtros_positivos(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            praca="Natal",
            statuses=["Em Aberto", "Em atendimento"],
            exclusions=[{"subcategory": ["Luz"]}],
        ),
    )

    assert _tickets(result) == ["1002"]


def test_exclusao_vale_para_contagem(structured_db):
    result = execute_structured_query(
        structured_db,
        request("count", event="current_status", exclusions=[{"category": ["Elétrica"]}]),
    )

    assert result["rows"] == [{"total": 2}]


def test_exclusao_vale_para_agrupamento(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "group",
            event="current_status",
            group_by="praca",
            exclusions=[{"category": ["Elétrica"], "praca": ["Natal"]}],
        ),
    )

    totals = {row["praca"]: row["total"] for row in result["rows"]}
    # Natal perde 1001 e 1002 (Elétrica); 1005 (sem categoria) fica.
    assert totals == {"Natal": 1, "Trairi": 1, "Fortaleza": 1}


def test_exclusao_de_fornecedor_usa_substring_como_o_filtro(structured_db):
    result = execute_structured_query(
        structured_db,
        request("list", event="current_status", exclusions=[{"supplier": ["acm"]}]),
    )

    assert _tickets(result) == ["1002", "1003", "1004"]


def test_exclusao_nao_informado_casa_vazio(structured_db):
    result = execute_structured_query(
        structured_db,
        request("list", event="current_status", exclusions=[{"supplier": ["Não informado"]}]),
    )

    assert _tickets(result) == ["1001", "1003", "1005"]


def test_incluir_e_excluir_o_mesmo_valor_da_zero_sem_erro(structured_db):
    result = execute_structured_query(
        structured_db,
        request(
            "list",
            event="current_status",
            multi_filters={"category": ["Elétrica"]},
            exclusions=[{"category": ["Elétrica"]}],
        ),
    )

    assert result["rows"] == []


def test_grupo_de_exclusao_sem_dimensao_e_rejeitado():
    with pytest.raises(ValueError, match="ao menos uma dimensão"):
        StructuredQueryRequest(
            query_shape="list",
            state={"event": "current_status", "exclusions": [{}]},
        )


def test_dimensao_desconhecida_na_exclusao_e_rejeitada():
    with pytest.raises(ValueError):
        StructuredQueryRequest(
            query_shape="list",
            state={"event": "current_status", "exclusions": [{"cor": ["azul"]}]},
        )


def test_lista_vazia_de_exclusoes_equivale_a_nenhuma(structured_db):
    result = execute_structured_query(
        structured_db,
        request("count", event="current_status", exclusions=[]),
    )

    assert result["rows"] == [{"total": 5}]


def test_exclusao_vale_para_os_itens_de_comparacao(structured_db):
    payload = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "opened", "date_field": "created_on", "exclusions": [{"praca": ["Natal"]}]},
        comparison={
            "dimension": "period",
            "items": [
                {"label": "Julho de 2026", "year": 2026, "month": 7},
                {"label": "Agosto de 2026", "year": 2026, "month": 8},
            ],
        },
    )

    result = execute_structured_query(structured_db, payload)

    totals = {row["label"]: row["total"] for row in result["rows"]}
    # Julho: 1004. Agosto: 1001, 1002 (Natal, excluídos) e 1003.
    assert totals == {"Julho de 2026": 1, "Agosto de 2026": 1}


# --- agrupamento por tempo: "quantos chamados por mês em 2026?" ---


def test_group_por_mes_em_ordem_cronologica(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="opened", date_field="created_on", year=2026, group_by="month"),
    )
    assert result["rows"] == [
        {"month": "Julho de 2026", "total": 1},
        {"month": "Agosto de 2026", "total": 3},
        {"month": "Setembro de 2026", "total": 1},
    ]
    assert result["columns"] == ["month", "total"]


def test_group_por_mes_sem_evento_usa_a_data_de_abertura(structured_db):
    result = execute_structured_query(structured_db, request("group", group_by="month"))
    assert [row["total"] for row in result["rows"]] == [1, 3, 1]


def test_group_por_mes_respeita_a_data_do_evento(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="completed", date_field="completion_date", year=2026, group_by="month"),
    )
    assert result["rows"] == [{"month": "Agosto de 2026", "total": 1}]


def test_group_por_mes_ignora_chamados_sem_a_data(structured_db):
    # Só o chamado 1003 tem conclusão; os demais não entram em nenhum mês.
    result = execute_structured_query(
        structured_db,
        request("group", date_field="completion_date", group_by="month"),
    )
    assert result["rows"] == [{"month": "Agosto de 2026", "total": 1}]


def test_group_por_mes_com_filtro_de_praca(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="current_status", praca="Natal", group_by="month"),
    )
    assert result["rows"] == [
        {"month": "Agosto de 2026", "total": 2},
        {"month": "Setembro de 2026", "total": 1},
    ]


def test_group_por_mes_com_excecao(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="current_status", group_by="month", exclusions=[{"praca": ["Natal"]}]),
    )
    assert result["rows"] == [
        {"month": "Julho de 2026", "total": 1},
        {"month": "Agosto de 2026", "total": 1},
    ]


def test_group_por_ano(structured_db):
    result = execute_structured_query(structured_db, request("group", group_by="year"))
    assert result["rows"] == [{"year": "2026", "total": 5}]


def test_ranking_por_mes_ordena_pelo_total(structured_db):
    result = execute_structured_query(
        structured_db, request("ranking", group_by="month", limit=1)
    )
    assert result["rows"] == [{"month": "Agosto de 2026", "total": 3}]


def test_group_por_mes_nao_afeta_agrupamento_de_texto(structured_db):
    result = execute_structured_query(structured_db, request("group", event="current_status", group_by="praca"))
    assert result["rows"][0] == {"praca": "Natal", "total": 3}


def test_agrupamento_por_dimensao_de_tempo_desconhecida_continua_rejeitado():
    with pytest.raises(StructuredQueryError):
        build_structured_query(request("group", group_by="week"))


# --- busca tolerante: acento, caixa e trecho -------------------------------------------


def test_praca_sem_acento_e_em_outra_caixa_acha_o_valor_cadastrado(structured_db):
    # "Elétrica" está cadastrada com acento; o usuário digita "eletrica".
    result = execute_structured_query(structured_db, request("count", category="eletrica"))
    assert result["rows"] == [{"total": 3}]


def test_categoria_casa_por_trecho(structured_db):
    # "Elét" é parte de "Elétrica": o usuário raramente digita o nome completo da categoria.
    result = execute_structured_query(structured_db, request("count", category="ELÉT"))
    assert result["rows"] == [{"total": 3}]


def test_subcategoria_casa_por_trecho_e_nao_confunde_com_outra(structured_db):
    assert execute_structured_query(structured_db, request("count", subcategory="lu"))["rows"] == [{"total": 2}]
    assert execute_structured_query(structured_db, request("count", subcategory="pint"))["rows"] == [{"total": 1}]


def test_trecho_de_categoria_tambem_vale_em_excecao(structured_db):
    result = execute_structured_query(structured_db, request("count", exclusions=[{"category": ["eletrica"]}]))
    # Sobram o Civil e o chamado sem categoria (NULL não casa o grupo, então fica).
    assert result["rows"] == [{"total": 2}]


def test_praca_continua_exata_mas_sem_acento(structured_db):
    assert execute_structured_query(structured_db, request("count", praca="natal"))["rows"] == [{"total": 3}]
    # Trecho não vale para praça: "Nat" não é Natal.
    assert execute_structured_query(structured_db, request("count", praca="Nat"))["rows"] == [{"total": 0}]


# --- consulta por número do chamado ----------------------------------------------------


def test_ticket_devolve_so_aquele_chamado(structured_db):
    result = execute_structured_query(structured_db, request("list", ticket="1003"))
    assert [r["ticket"] for r in result["rows"]] == ["1003"]


def test_ticket_inexistente_nao_devolve_nada(structured_db):
    result = execute_structured_query(structured_db, request("list", ticket="99999"))
    assert result["rows"] == []


# --- SLA --------------------------------------------------------------------------------


def _marcar_atrasados(db, *tickets):
    for service in db.query(Service).filter(Service.ticket.in_(tickets)):
        service.sla_late = "Atrasado"
    db.commit()


def test_sla_atrasado_filtra_so_os_marcados(structured_db):
    _marcar_atrasados(structured_db, "1001", "1003")
    assert execute_structured_query(structured_db, request("count", sla_late=True))["rows"] == [{"total": 2}]


def test_sla_false_traz_os_que_nao_estao_atrasados_incluindo_sem_marca(structured_db):
    _marcar_atrasados(structured_db, "1001", "1003")
    assert execute_structured_query(structured_db, request("count", sla_late=False))["rows"] == [{"total": 3}]


def test_sla_combina_com_agrupamento(structured_db):
    _marcar_atrasados(structured_db, "1001", "1002", "1003")
    result = execute_structured_query(structured_db, request("group", sla_late=True, group_by="praca"))
    assert result["rows"] == [{"praca": "Natal", "total": 2}, {"praca": "Trairi", "total": 1}]


# --- ranking sem o grupo vazio -----------------------------------------------------------


def test_ranking_de_fornecedor_nao_abre_com_chamados_sem_fornecedor(structured_db):
    result = execute_structured_query(structured_db, request("ranking", group_by="supplier", limit=3))
    assert [r["supplier"] for r in result["rows"]] == ["Acme", "Beta"]


def test_group_de_fornecedor_continua_mostrando_o_grupo_vazio(structured_db):
    result = execute_structured_query(structured_db, request("group", group_by="supplier"))
    assert {"supplier": None, "total": 2} in result["rows"]


# --- nomes por trecho, datas ausentes, ranking invertido, "o segundo" ------------------------


def test_requisitante_e_analista_casam_por_nome_parcial(structured_db):
    assert execute_structured_query(structured_db, request("count", requester="ru"))["rows"] == [{"total": 3}]
    assert execute_structured_query(structured_db, request("count", analyst_responsible="BI"))["rows"] == [{"total": 2}]


def test_chamados_sem_visita(structured_db):
    result = execute_structured_query(structured_db, request("count", missing_field="visit_date"))
    assert result["rows"] == [{"total": 2}]


def test_chamados_sem_data_de_conclusao(structured_db):
    result = execute_structured_query(structured_db, request("count", missing_field="completion_date"))
    assert result["rows"] == [{"total": 4}]


def test_missing_field_desconhecido_continua_rejeitado():
    with pytest.raises(StructuredQueryError):
        build_structured_query(request("count", missing_field="ticket"))


def test_ranking_do_menor_para_o_maior(structured_db):
    maiores = execute_structured_query(structured_db, request("ranking", group_by="praca", limit=1))
    menores = execute_structured_query(structured_db, request("ranking", group_by="praca", limit=1, ranking_order="asc"))
    assert maiores["rows"] == [{"praca": "Natal", "total": 3}]
    assert menores["rows"] == [{"praca": "Fortaleza", "total": 1}]


def test_ranking_por_mes_do_menor_para_o_maior(structured_db):
    result = execute_structured_query(
        structured_db, request("ranking", group_by="month", limit=1, ranking_order="asc")
    )
    assert result["rows"] == [{"month": "Julho de 2026", "total": 1}]


def test_list_offset_pula_as_primeiras_linhas(structured_db):
    base = dict(sort_by="ticket", sort_order="asc", list_limit=1)
    primeiro = execute_structured_query(structured_db, request("list", **base))
    segundo = execute_structured_query(structured_db, request("list", list_offset=1, **base))
    assert [r["ticket"] for r in primeiro["rows"]] == ["1001"]
    assert [r["ticket"] for r in segundo["rows"]] == ["1002"]


def test_list_offset_so_vale_em_listagem():
    with pytest.raises(StructuredQueryError):
        build_structured_query(request("count", list_offset=1))


# --- erro de digitação nos filtros -------------------------------------------------------


def test_praca_com_erro_de_digitacao_acha_a_mais_parecida(structured_db):
    assert execute_structured_query(structured_db, request("count", praca="Natall"))["rows"] == [{"total": 3}]


def test_subcategoria_com_erro_de_digitacao(structured_db):
    assert execute_structured_query(structured_db, request("count", subcategory="Tomda"))["rows"] == [{"total": 1}]


def test_erro_de_digitacao_tambem_vale_em_excecao_e_multi_filters(structured_db):
    excecao = execute_structured_query(structured_db, request("count", exclusions=[{"subcategory": ["Pintra"]}]))
    assert excecao["rows"] == [{"total": 4}]
    multi = execute_structured_query(
        structured_db, request("count", multi_filters={"praca": ["Natall", "Trairi"]})
    )
    assert multi["rows"] == [{"total": 4}]


def test_valor_sem_parecido_continua_sem_resultado_e_trecho_nao_e_corrigido(structured_db):
    assert execute_structured_query(structured_db, request("count", praca="Atlantida"))["rows"] == [{"total": 0}]
    # "lu" é trecho de "Luz": fica como está, sem ser trocado por outro valor.
    assert execute_structured_query(structured_db, request("count", subcategory="lu"))["rows"] == [{"total": 2}]


# --- campo preenchido (o contrário de "sem ...") ----------------------------------------


def test_present_field_traz_so_os_com_fornecedor(structured_db):
    assert execute_structured_query(structured_db, request("count", present_field="supplier"))["rows"] == [{"total": 3}]
    assert execute_structured_query(structured_db, request("count", missing_field="supplier"))["rows"] == [{"total": 2}]


def test_present_field_de_data(structured_db):
    assert execute_structured_query(structured_db, request("count", present_field="visit_date"))["rows"] == [{"total": 3}]


def test_present_field_desconhecido_e_rejeitado():
    with pytest.raises(StructuredQueryError):
        build_structured_query(request("count", present_field="ticket"))


# --------------------------------------------------------------------------- métricas


@pytest.fixture
def hoje_30_set(monkeypatch):
    from app.services import structured_metrics

    monkeypatch.setattr(structured_metrics, "_today", lambda: date(2026, 9, 30))


def test_media_por_mes_e_o_padrao(structured_db, hoje_30_set):
    # 2026 até hoje (30/09) = 9 meses; 5 chamados abertos / 9.
    result = execute_structured_query(
        structured_db,
        request("count", event="opened", date_field="created_on", year=2026, metric="average"),
    )
    assert result["rows"] == [{"total": 5, "average": 0.6}]
    assert result["metric"]["unit"] == "month"
    assert result["metric"]["units"] == 9.0
    assert result["metric"]["period_end"] == "2026-09-30"


def test_media_por_semana(structured_db, hoje_30_set):
    # agosto inteiro = 31 dias = 4,43 semanas; 3 chamados abertos em agosto.
    result = execute_structured_query(
        structured_db,
        request("count", event="opened", date_field="created_on", year=2026, month=8, metric="average", metric_unit="week"),
    )
    assert result["rows"][0]["total"] == 3
    assert result["rows"][0]["average"] == 0.7
    assert result["metric"]["units"] == 4.43


def test_media_por_dia_e_por_ano(structured_db, hoje_30_set):
    por_dia = execute_structured_query(
        structured_db,
        request("count", event="opened", date_field="created_on", year=2026, month=8, metric="average", metric_unit="day"),
    )
    assert por_dia["rows"][0]["average"] == 0.1  # 3 / 31
    por_ano = execute_structured_query(
        structured_db,
        request("count", event="opened", date_field="created_on", year=2026, metric="average", metric_unit="year"),
    )
    assert por_ano["metric"]["units"] == 0.75  # 9 meses


def test_media_sem_periodo_usa_do_primeiro_ao_ultimo_chamado(structured_db, hoje_30_set):
    # Natal: de 01/08 a 01/09 = 1 mês + 1/30 de mês; 3 chamados.
    result = execute_structured_query(
        structured_db, request("count", event="current_status", praca="Natal", metric="average")
    )
    assert result["metric"]["period_start"] == "2026-08-01"
    assert result["metric"]["period_end"] == "2026-09-01"
    assert result["rows"][0]["average"] == 2.9


def test_media_sem_chamados_nao_divide_por_zero(structured_db, hoje_30_set):
    result = execute_structured_query(
        structured_db, request("count", event="current_status", praca="Mossoró", metric="average")
    )
    assert result["rows"][0]["total"] == 0
    assert result["rows"][0]["average"] is None


def test_media_por_grupo(structured_db, hoje_30_set):
    result = execute_structured_query(
        structured_db,
        request("group", event="opened", date_field="created_on", year=2026, month=8, group_by="praca", metric="average", metric_unit="month"),
    )
    by_praca = {row["praca"]: row["average"] for row in result["rows"]}
    assert by_praca == {"Natal": 2.0, "Trairi": 1.0}
    assert "average" in result["columns"]


def test_meses_do_periodo_contam_fracao_do_mes_parcial():
    from app.services.structured_metrics import months_in_period, units_in_period

    assert months_in_period(date(2026, 1, 1), date(2026, 1, 31)) == 1.0
    assert months_in_period(date(2026, 1, 1), date(2026, 3, 15)) == pytest.approx(2 + 15 / 31)
    assert units_in_period(date(2026, 1, 1), date(2026, 12, 31), "year") == pytest.approx(1.0)
    assert units_in_period(date(2026, 3, 2), date(2026, 3, 8), "week") == 1.0


def test_percentual_tira_a_caracteristica_e_mantem_o_escopo(structured_db):
    # "Qual % dos chamados de Natal estão em aberto?": 1 de 3.
    result = execute_structured_query(
        structured_db,
        request("count", event="current_status", praca="Natal", statuses=["Em Aberto"], metric="percent"),
    )
    assert result["metric"]["numerator"] == 1
    assert result["metric"]["denominator"] == 3
    assert result["rows"][0]["percent"] == 33.3
    assert result["metric"]["relaxed"] == ["statuses"]


def test_percentual_de_escopo_usa_o_total_do_periodo(structured_db):
    # "Qual % dos chamados é de Natal?": 3 de 5.
    result = execute_structured_query(
        structured_db, request("count", event="current_status", praca="Natal", metric="percent")
    )
    assert (result["metric"]["numerator"], result["metric"]["denominator"]) == (3, 5)
    assert result["rows"][0]["percent"] == 60.0


def test_percentual_em_relacao_ao_total_tira_tudo_menos_o_periodo(structured_db):
    result = execute_structured_query(
        structured_db,
        request("count", event="current_status", praca="Natal", statuses=["Em Aberto"], metric="percent", percent_of="total"),
    )
    assert (result["metric"]["numerator"], result["metric"]["denominator"]) == (1, 5)


def test_percentual_em_relacao_a_uma_dimensao(structured_db):
    # Natal + Elétrica em relação a Natal: tira só a categoria.
    result = execute_structured_query(
        structured_db,
        request("count", event="current_status", praca="Natal", category="Elétrica", metric="percent", percent_of="category"),
    )
    assert (result["metric"]["numerator"], result["metric"]["denominator"]) == (2, 3)


def test_percentual_respeita_o_periodo(structured_db):
    # Em agosto, Natal tem 2 dos 3 chamados abertos.
    result = execute_structured_query(
        structured_db,
        request("count", event="opened", date_field="created_on", year=2026, month=8, praca="Natal", metric="percent"),
    )
    assert (result["metric"]["numerator"], result["metric"]["denominator"]) == (2, 3)


def test_percentual_por_grupo_soma_cem(structured_db):
    result = execute_structured_query(
        structured_db, request("group", event="current_status", group_by="praca", metric="percent")
    )
    by_praca = {row["praca"]: row["percent"] for row in result["rows"]}
    assert by_praca == {"Natal": 60.0, "Trairi": 20.0, "Fortaleza": 20.0}
    assert result["metric"]["denominator"] == 5


def test_percentual_por_mes_so_conta_quem_tem_data(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="opened", date_field="created_on", year=2026, group_by="month", metric="percent"),
    )
    assert [row["percent"] for row in result["rows"]] == [20.0, 60.0, 20.0]


def test_ranking_com_percentual_mantem_a_ordem_e_o_total_geral(structured_db):
    result = execute_structured_query(
        structured_db, request("ranking", event="current_status", group_by="praca", limit=1, metric="percent")
    )
    assert result["rows"] == [{"praca": "Natal", "total": 3, "percent": 60.0}]
    assert result["metric"]["denominator"] == 5


def test_tempo_medio_ate_a_conclusao(structured_db):
    result = execute_structured_query(
        structured_db, request("count", event="current_status", metric="avg_days")
    )
    # Só o 1003 está concluído: abriu em 20/08, concluiu em 21/08.
    assert result["metric"] == {"kind": "avg_days", "days_to": "completion_date", "average": 1.0, "sample": 1}
    assert result["rows"] == [{"avg_days": 1.0, "total": 1}]


def test_tempo_medio_ate_a_visita(structured_db):
    result = execute_structured_query(
        structured_db, request("count", event="current_status", metric="avg_days", days_to="visit_date")
    )
    # 1001: 1 dia, 1003: 2 dias, 1004: 5 dias.
    assert result["metric"]["average"] == 2.7
    assert result["metric"]["sample"] == 3


def test_tempo_medio_por_grupo_ordena_do_maior(structured_db):
    result = execute_structured_query(
        structured_db,
        request("group", event="current_status", group_by="praca", metric="avg_days", days_to="visit_date"),
    )
    assert [(row["praca"], row["avg_days"]) for row in result["rows"]] == [
        ("Fortaleza", 5.0),
        ("Trairi", 2.0),
        ("Natal", 1.0),
    ]


def test_ranking_de_tempo_medio_aceita_ordem_crescente(structured_db):
    result = execute_structured_query(
        structured_db,
        request("ranking", event="current_status", group_by="praca", limit=1, ranking_order="asc", metric="avg_days", days_to="visit_date"),
    )
    assert [row["praca"] for row in result["rows"]] == ["Natal"]


@pytest.mark.parametrize(
    "shape,state",
    [
        ("list", dict(metric="average")),
        ("count", dict(metric_unit="week")),
        ("count", dict(percent_of="total")),
        ("count", dict(days_to="visit_date")),
        ("count", dict(metric="percent", percent_of="inexistente")),
        ("count", dict(metric="average", percent_of="total")),
        ("group", dict(group_by="month", date_field="created_on", metric="average")),
    ],
)
def test_metrica_invalida_e_rejeitada(structured_db, shape, state):
    with pytest.raises(StructuredQueryError):
        execute_structured_query(structured_db, request(shape, event="current_status", **state))
