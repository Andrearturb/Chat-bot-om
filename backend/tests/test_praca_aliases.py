"""Estados e siglas no filtro de praça: RN, Maranhão, Paraíba, OCE, OMA."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models.service import Service
from app.models.upload import Upload
from app.schemas.structured_query import StructuredQueryRequest
from app.services.praca_aliases import e_apelido, expandir_pracas, pracas_de
from app.services.structured_query import execute_structured_query
from tests.store_factory import add_center

# praça -> quantidade de chamados semeados
CHAMADOS = {
    "Natal": 4,
    "RN Sul": 3,
    "Mossoró": 2,
    "Litoral Norte": 1,
    "São Luís": 5,
    "Oeste do Maranhão": 2,
    "Campina Grande": 3,
    "Leste da Paraíba": 2,
    "Paraíba": 1,
    "Oeste do Ceará": 6,
    "Litoral Sul": 7,
    "Escritório": 8,
}

# Rio Grande do Norte: Natal, RN Sul, Mossoró, Litoral Norte, Litoral Sul e Escritório.
RN_TOTAL = 4 + 3 + 2 + 1 + 7 + 8


@pytest.fixture
def db() -> Session:
    engine = create_engine("sqlite:///:memory:")
    from app.db.base import Base

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    upload = Upload(source_file_name="pracas", total_rows=sum(CHAMADOS.values()))
    session.add(upload)
    session.flush()

    ticket = 1
    for indice, (praca, quantidade) in enumerate(CHAMADOS.items(), start=1):
        add_center(session, indice, f"Loja {praca}", praca=praca)
        for _ in range(quantidade):
            session.add(
                Service(
                    upload_id=upload.id,
                    ticket=str(ticket),
                    status="Em Aberto",
                    tape_center_record_id=indice,
                    praca=praca,
                    created_on=datetime(2026, 8, 1),
                )
            )
            ticket += 1
    session.commit()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)


def total(db: Session, **state) -> int:
    request = StructuredQueryRequest(query_shape="count", state={"event": "current_status", **state})
    return execute_structured_query(db, request)["rows"][0]["total"]


def test_apelidos_reconhecidos_sem_acento_e_caixa():
    assert e_apelido("RN") and e_apelido("rio grande do norte") and e_apelido("Maranhao")
    assert e_apelido("PARAÍBA") and e_apelido("oce") and e_apelido("OMA")
    assert not e_apelido("Natal") and not e_apelido("Oeste do Ceará") and not e_apelido(None)


def test_expandir_pracas_mistura_estado_e_praca_sem_repetir():
    assert expandir_pracas(["RN", "Natal", "OCE"]) == [
        "Natal", "RN Sul", "Mossoró", "Litoral Norte", "Litoral Sul", "Escritório", "Oeste do Ceará",
    ]
    assert pracas_de("Natal") == ["Natal"]


@pytest.mark.parametrize(
    "termo, esperado",
    [
        ("RN", RN_TOTAL),
        ("Rio Grande do Norte", RN_TOTAL),
        ("rio grande do norte", RN_TOTAL),
        ("Maranhão", 5 + 2),
        ("MA", 7),
        ("Paraíba", 3 + 2 + 1),  # inclui o chamado cadastrado com praça "Paraíba"
        ("pb", 6),
        ("OCE", 6),
        ("Ceará", 6),
        ("OMA", 2),
        ("Leste", 2),
    ],
)
def test_filtro_praca_desdobra_estado_e_sigla(db, termo, esperado):
    assert total(db, praca=termo) == esperado


def test_nome_cadastrado_continua_exato(db):
    assert total(db, praca="Natal") == 4
    assert total(db, praca="Oeste do Ceará") == 6


def test_litoral_sul_e_escritorio_sao_do_rn_e_continuam_acessiveis_pelo_nome(db):
    assert total(db, praca="Litoral Sul") == 7
    assert total(db, praca="Escritório") == 8
    assert total(db, praca="RN") == total(db, praca="Natal") + 3 + 2 + 1 + 7 + 8
    todos_estados = sum(total(db, praca=uf) for uf in ("RN", "MA", "PB", "CE"))
    assert todos_estados == sum(CHAMADOS.values())


def test_location_term_tambem_desdobra(db):
    assert total(db, location_term="RN") == RN_TOTAL


def test_multi_filters_praca_aceita_estado_e_sigla(db):
    assert total(db, multi_filters={"praca": ["Maranhão", "OCE"]}) == 7 + 6


def test_exclusao_por_estado(db):
    todos = sum(CHAMADOS.values())
    assert total(db, exclusions=[{"praca": ["RN"]}]) == todos - RN_TOTAL


def test_comparacao_entre_estados_soma_as_pracas_de_cada_lado(db):
    request = StructuredQueryRequest(
        query_shape="comparison",
        state={"event": "current_status"},
        comparison={
            "dimension": "praca",
            "items": [
                {"label": "RN", "value": "RN"},
                {"label": "Maranhão", "value": "Maranhão"},
            ],
        },
    )
    result = execute_structured_query(db, request)
    assert result["rows"] == [
        {"label": "RN", "total": RN_TOTAL},
        {"label": "Maranhão", "total": 7},
    ]


def test_ranking_por_praca_dentro_de_estado(db):
    request = StructuredQueryRequest(
        query_shape="group",
        state={"event": "current_status", "praca": "RN", "group_by": "praca"},
    )
    rows = {row["praca"]: row["total"] for row in execute_structured_query(db, request)["rows"]}
    assert rows == {
        "Natal": 4, "RN Sul": 3, "Mossoró": 2, "Litoral Norte": 1, "Litoral Sul": 7, "Escritório": 8,
    }


def test_media_mensal_de_um_estado(db, monkeypatch):
    from datetime import date

    from app.services import structured_metrics

    monkeypatch.setattr(structured_metrics, "_today", lambda: date(2026, 8, 31))
    request = StructuredQueryRequest(
        query_shape="count",
        state={
            "event": "opened",
            "date_field": "created_on",
            "praca": "RN",
            "year": 2026,
            "metric": "average",
        },
    )
    result = execute_structured_query(db, request)
    assert result["metric"]["total"] == RN_TOTAL
