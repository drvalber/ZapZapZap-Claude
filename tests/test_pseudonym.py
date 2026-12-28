import json

import pytest

from zapzap_claude.models import ChatRef
from zapzap_claude.pseudonym import build_payload, fill_name, scrub


def test_payload_has_no_names_or_phones():
    refs = [ChatRef(0, "Maria Souza", "me liga 11 98888-7777", "10:00", 2, False, None),
            ChatRef(2, "Maria Souza", "oi?", "09:00", 1, False, "audio")]
    other = [ChatRef(1, "João", "ok", "08:00", None, False, None)]
    payload, mapping = build_payload([refs, other])
    assert payload[0]["id"] == "Contato 1" and mapping["Contato 1"] == refs
    assert payload[1]["id"] == "Contato 2" and mapping["Contato 2"] == other
    assert [m["conta"] for m in payload[0]["mensagens"]] == ["Conta 1", "Conta 3"]
    assert payload[0]["mensagens"][1] == {"conta": "Conta 3", "previa": "oi?",
                                          "midia": "audio", "nao_lidas": 1}
    assert payload[1]["mensagens"][0]["nao_lidas"] is None
    dumped = json.dumps(payload)
    assert "Maria" not in dumped and "98888" not in dumped and "João" not in dumped


@pytest.mark.parametrize("phone", [
    "11 98888-7777", "(11) 98888-7777", "+55 11 98888-7777", "5511988887777",
    "11.98888.7777"])
def test_scrub_phones(phone):
    assert scrub(f"liga {phone} agora") == "liga [número] agora"


def test_scrub_keeps_short_numbers():
    assert scrub("são 1234567 itens, 2024") == "são 1234567 itens, 2024"


def test_fill_name():
    assert fill_name("Olá, {nome}! Tudo bem?", "Maria Souza") == "Olá, Maria! Tudo bem?"
    assert fill_name("Olá, {nome}! Tudo bem?", "+55 11 98888-7777") == "Olá! Tudo bem?"
    assert fill_name("{nome}, tudo bem?", "+55 11 98888-7777") == "Tudo bem?"
    assert fill_name("Oi {nome}, tudo bem?", "5511988887777") == "Oi, tudo bem?"
    assert fill_name("Olá, {nome}!", "😀  ana  paula") == "Olá, ana!"
    assert fill_name("Sem nome", "Maria") == "Sem nome"


@pytest.mark.parametrize("draft,expected", [
    ("Oi {nome} tudo bem?", "Oi tudo bem?"),
    ("Bom dia {nome} como vai", "Bom dia como vai"),
    ("Olá, {nome}, tudo bem?", "Olá, tudo bem?"),
    ("Olá, {nome}! Tudo bem?", "Olá! Tudo bem?"),
    ("{nome}, tudo bem?", "Tudo bem?"),
    ("Oi {nome}, tudo bem?", "Oi, tudo bem?"),
])
def test_fill_name_phone_title_spacing(draft, expected):
    assert fill_name(draft, "+55 11 98888-7777") == expected


def test_scrub_unicode_dashes():
    assert scrub("11 98888\u20117777 e 11 98888\u20137777") == "[número] e [número]"


def test_payload_says_how_the_contact_is_saved_without_the_name():
    """O Claude não vê o nome, mas precisa saber se deve pedir nome completo."""
    import json
    people = [
        [ChatRef(0, "Maria Souza", "oi", "10:00", 1, False, None)],
        [ChatRef(0, "Maria", "oi", "10:00", 1, False, None)],
        [ChatRef(1, "+55 27 99999-0000", "oi", "10:00", 1, False, None)],
        # mesma pessoa em 2 contas: vale o nome mais completo
        [ChatRef(0, "Ana", "oi", "10:00", 1, False, None), ChatRef(1, "Ana Lima", "oi", "09:00", 1, False, None)],
    ]
    payload, _ = build_payload(people)
    assert [p["contato_salvo"] for p in payload] == ["nome_e_sobrenome", "so_um_nome", "sem_nome", "nome_e_sobrenome"]
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "Maria" not in dumped and "Souza" not in dumped and "Lima" not in dumped
