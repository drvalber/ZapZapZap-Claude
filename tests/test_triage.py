from datetime import date

import pytest

from zapzap_claude.claude_client import ClaudeError
from zapzap_claude.knowledge import Knowledge
from zapzap_claude.models import ChatRef
from zapzap_claude.store import PersonalContacts
from zapzap_claude.triage import merge_people, recency_key, triage


def chat(title, account=0, time="10:00", preview="oi", is_group=False, unread=1):
    return ChatRef(account, title, preview, time, unread, is_group, None)


def res(pid, grupo="simples", rascunho="", clinica=False, resumo="r", motivo="m"):
    return {"id": pid, "grupo": grupo, "resumo": resumo, "rascunho": rascunho,
            "motivo": motivo, "clinica": clinica}


@pytest.fixture
def env(tmp_path):
    k = Knowledge(tmp_path)
    k.path.write_text(k.text + "\nTelefone: (11) 5555-1234\n", encoding="utf-8")
    return PersonalContacts(tmp_path), k


def make_run(results, spy=None):
    def run(payload, knowledge_text, *a, **kw):
        if spy is not None:
            spy.append(payload)
        return results(payload) if callable(results) else results
    return run


def test_personal_and_groups_never_reach_claude(env):
    personal, k = env
    personal.add("Mãe", None)
    spy = []
    chats = [chat("Mãe"), chat("Família", is_group=True), chat("Maria")]
    items = triage(chats, personal, k, run=make_run([res("Contato 1")], spy))
    assert len(spy) == 1 and len(spy[0]) == 1
    assert [i.ref.title for i in items] == ["Maria", "Mãe"]
    mae = items[1]
    assert (mae.group, mae.personal, mae.summary, mae.draft) == ("manual", True, "pessoal", "")


def test_personal_on_any_account_makes_whole_person_manual(env):
    personal, k = env
    personal.add("Ana", None)
    spy = []
    items = triage([chat("Ana", 0), chat("ana ", 1, "Ontem")], personal, k, run=make_run([], spy))
    assert spy == []
    assert len(items) == 1 and items[0].personal and items[0].group == "manual"


def test_empty_list_does_not_call_run(env):
    personal, k = env
    def boom(*a, **kw):
        raise AssertionError
    assert triage([], personal, k, run=boom) == []


def test_clinical_never_simples(env):
    personal, k = env
    items = triage([chat("Maria")], personal, k,
                   run=make_run([res("Contato 1", "simples", "Ok", clinica=True)]))
    assert items[0].group == "rascunho" and items[0].clinical


def test_invented_phone_demotes(env):
    personal, k = env
    items = triage([chat("Maria")], personal, k,
                   run=make_run([res("Contato 1", "simples", "Ligue 11 3333-4444")]))
    assert items[0].group == "rascunho"
    assert items[0].note == "informação não está no arquivo"


def test_known_phone_stays_simples(env):
    personal, k = env
    items = triage([chat("Maria")], personal, k,
                   run=make_run([res("Contato 1", "simples", "Ligue 11 5555-1234"),]))
    assert items[0].group == "simples" and items[0].note == ""


def test_known_phone_with_country_code_difference(env):
    personal, k = env
    items = triage([chat("Maria")], personal, k,
                   run=make_run([res("Contato 1", "simples", "Ligue +55 (11) 5555-1234")]))
    assert items[0].group == "simples"


def test_order_simples_rascunho_manual(env):
    personal, k = env
    chats = [chat("A"), chat("B"), chat("C"), chat("D"), chat("E")]
    results = [res("Contato 1", "manual"), res("Contato 2", "rascunho", "x"),
               res("Contato 3", "simples", "y"), res("Contato 4", "simples", "z"),
               res("Contato 5", "rascunho", "w")]
    items = triage(chats, personal, k, run=make_run(results))
    assert [i.ref.title for i in items] == ["C", "D", "B", "E", "A"]
    assert items[-1].draft == ""


def test_aulas_come_first_and_keep_draft(env):
    personal, k = env
    chats = [chat("A"), chat("B"), chat("C")]
    results = [res("Contato 1", "simples", "y"), res("Contato 2", "manual"),
               res("Contato 3", "aulas", "Recebi o contrato, vou ler e retorno.")]
    items = triage(chats, personal, k, run=make_run(results))
    assert [i.ref.title for i in items] == ["C", "A", "B"]
    assert items[0].group == "aulas" and items[0].draft.startswith("Recebi")


def test_aulas_with_unknown_number_stays_aulas_with_note(env):
    personal, k = env
    items = triage([chat("A")], personal, k,
                   run=make_run([res("Contato 1", "aulas", "Ligue 31 99999-0000")]))
    assert items[0].group == "aulas" and items[0].note == "informação não está no arquivo"


def test_missing_item_becomes_manual(env):
    personal, k = env
    items = triage([chat("A"), chat("B")], personal, k, run=make_run([res("Contato 1", "simples", "x")]))
    b = [i for i in items if i.ref.title == "B"][0]
    assert b.group == "manual" and b.note == "Claude não classificou"


def test_unknown_and_duplicate_ids(env):
    personal, k = env
    results = [res("Contato 9", "simples", "x"), res("Contato 1", "simples", "primeiro"),
               res("Contato 1", "manual")]
    items = triage([chat("A")], personal, k, run=make_run(results))
    assert len(items) == 1 and items[0].draft == "primeiro" and items[0].group == "simples"


def test_claude_error_propagates(env):
    personal, k = env
    def bad(*a, **kw):
        raise ClaudeError("falhou")
    with pytest.raises(ClaudeError):
        triage([chat("A")], personal, k, run=bad)


def test_same_person_two_accounts_is_one_item(env):
    personal, k = env
    c1, c3 = chat("Maria", 0, "10:00"), chat("maria  ", 2, "Ontem")
    spy = []
    items = triage([c3, c1], personal, k, run=make_run([res("Contato 1", "simples", "x")], spy))
    assert len(items) == 1
    assert items[0].ref is c1 and items[0].others == [c3]
    assert len(spy[0][0]["mensagens"]) == 2


def test_merge_phone_titles_by_digits():
    a, b = chat("+55 11 99999-0000", 0), chat("5511999990000", 1)
    assert len(merge_people([a, b])) == 1


def test_recency_key_order():
    today = date(2026, 11, 27)  # sexta-feira
    keys = [recency_key(t, today) for t in ["10:00", "Ontem", "segunda-feira", "20/11/2026"]]
    assert keys == sorted(keys, reverse=True) and len(set(keys)) == 4
    assert recency_key("Segunda", today) == recency_key("segunda-feira", today)
    assert recency_key("QUI", today) > recency_key("seg", today)
    assert recency_key("sábado", today) < recency_key("domingo", today) < recency_key("segunda-feira", today)
    assert recency_key("???", today) < recency_key("20/11/2026", today)
    assert recency_key("11:00", today) > recency_key("10:00", today)


def _all_simples(payload):
    return [res(p["id"]) for p in payload]


def test_repeated_message_from_different_people_is_flagged(env):
    personal, k = env
    msg = "Olá, gostaria de marcar uma consulta para a semana que vem"
    chats = [chat("+55 11 91111-1111", preview=msg), chat("+55 21 92222-2222", account=1, preview=" olá, GOSTARIA de marcar uma consulta  para a semana que vem"),
             chat("Bia", preview="outra coisa bem diferente aqui")]
    items = {i.ref.title: i for i in triage(chats, personal, k, run=lambda p, t, *a, **kw: _all_simples(p))}
    assert items["+55 11 91111-1111"].note == "mesma mensagem que +55 21 92222-2222 (C2)"
    assert items["+55 21 92222-2222"].note == "mesma mensagem que +55 11 91111-1111 (C1)"
    assert items["Bia"].note == ""


def test_short_or_empty_repeats_not_flagged(env):
    personal, k = env
    chats = [chat("Ana", preview="Bom dia!"), chat("Caio", preview="bom dia!"),
             chat("Duda", preview=""), chat("Edu", preview="")]
    items = triage(chats, personal, k, run=lambda p, t, *a, **kw: _all_simples(p))
    assert all(i.note == "" for i in items)


def test_repeat_note_appends_to_existing_note(env):
    personal, k = env
    msg = "pode me ligar no 11 98888-7777 quando puder por favor"
    chats = [chat("Ana", preview=msg), chat("Caio", account=2, preview=msg)]

    def run(p, t, *a, **kw):
        return [res(x["id"], rascunho="ligo no 11 98888-7777") for x in p]

    items = {i.ref.title: i for i in triage(chats, personal, k, run=run)}
    assert items["Ana"].note == "informação não está no arquivo; mesma mensagem que Caio (C3)"
