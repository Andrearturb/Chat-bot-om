"""Estados e siglas que o usuário usa no lugar do nome cadastrado da praça.

"Praças do Rio Grande do Norte" não é uma praça: é o conjunto Natal, RN Sul, Mossoró, Litoral
Norte, Litoral Sul e Escritório. "OCE" e "OMA" são siglas de Oeste do Ceará e Oeste do Maranhão. O filtro de praça troca
esses termos pelos nomes cadastrados antes de montar o SQL; nomes que já são praça passam direto.

A lista é fixa de propósito: é a regra de negócio informada pela operação e precisa dar o mesmo
resultado sempre. Uma praça nova entra aqui. Escritório e Litoral Sul pertencem ao Rio Grande
do Norte (confirmado pela operação).
"""

from __future__ import annotations

import unicodedata

NATAL = "Natal"
RN_SUL = "RN Sul"
MOSSORO = "Mossoró"
LITORAL_NORTE = "Litoral Norte"
LITORAL_SUL = "Litoral Sul"
ESCRITORIO = "Escritório"
SAO_LUIS = "São Luís"
OESTE_MARANHAO = "Oeste do Maranhão"
CAMPINA_GRANDE = "Campina Grande"
LESTE_PARAIBA = "Leste da Paraíba"
OESTE_CEARA = "Oeste do Ceará"

# "Paraíba" aparece também como praça cadastrada (há chamado com esse nome), então entra na lista
# do estado: perguntar pela Paraíba tem que contar esse chamado junto com Campina Grande e Leste.
PARAIBA_LITERAL = "Paraíba"

ESTADOS: dict[str, tuple[str, ...]] = {
    "Rio Grande do Norte": (NATAL, RN_SUL, MOSSORO, LITORAL_NORTE, LITORAL_SUL, ESCRITORIO),
    "Maranhão": (SAO_LUIS, OESTE_MARANHAO),
    "Paraíba": (CAMPINA_GRANDE, LESTE_PARAIBA, PARAIBA_LITERAL),
    "Ceará": (OESTE_CEARA,),
}

# Artigo do estado, para a resposta dizer "nas praças do Maranhão" / "da Paraíba".
_ARTIGO_ESTADO = {
    "Rio Grande do Norte": "do",
    "Maranhão": "do",
    "Paraíba": "da",
    "Ceará": "do",
}

# Termo (sem acento, minúsculo) -> praças. "Maranhão" e "Paraíba" são estados e valem o conjunto.
_APELIDOS_ESTADO: dict[str, str] = {
    "rn": "Rio Grande do Norte",
    "rio grande do norte": "Rio Grande do Norte",
    "ma": "Maranhão",
    "maranhao": "Maranhão",
    "pb": "Paraíba",
    "paraiba": "Paraíba",
    "ce": "Ceará",
    "ceara": "Ceará",
}

# Siglas e abreviações de uma praça só.
_APELIDOS_PRACA: dict[str, str] = {
    "oce": OESTE_CEARA,
    "oma": OESTE_MARANHAO,
    "leste": LESTE_PARAIBA,
}


def _dobrar(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).strip().casefold()


def e_apelido(value: str | None) -> bool:
    """True se o texto é um estado ou sigla que se desdobra em praças cadastradas."""
    if not value:
        return False
    chave = _dobrar(value)
    return chave in _APELIDOS_ESTADO or chave in _APELIDOS_PRACA


def pracas_de(value: str) -> list[str]:
    """Praças que o termo designa; um nome que não é apelido volta como veio."""
    chave = _dobrar(value)
    if chave in _APELIDOS_ESTADO:
        return list(ESTADOS[_APELIDOS_ESTADO[chave]])
    if chave in _APELIDOS_PRACA:
        return [_APELIDOS_PRACA[chave]]
    return [value]


def expandir_pracas(values: list[str]) -> list[str]:
    """Troca cada estado ou sigla pelas praças dele, sem repetir nem reordenar o resto."""
    resultado: list[str] = []
    for value in values:
        for praca in pracas_de(value):
            if praca not in resultado:
                resultado.append(praca)
    return resultado


def descrever(value: str | None) -> dict[str, object] | None:
    """Como a resposta explica o desdobramento: nome do estado, artigo e praças consideradas.

    Sigla de uma praça só ("OCE") devolve o nome cadastrado e sem artigo; quem não é estado nem
    sigla devolve None.
    """
    if not value or not e_apelido(value):
        return None
    chave = _dobrar(value)
    if chave in _APELIDOS_ESTADO:
        estado = _APELIDOS_ESTADO[chave]
        return {"nome": estado, "artigo": _ARTIGO_ESTADO[estado], "pracas": list(ESTADOS[estado])}
    praca = _APELIDOS_PRACA[chave]
    return {"nome": praca, "artigo": None, "pracas": [praca]}
