import pytest

from zapzap_claude.wa.bridge import BridgeError


def test_state_ready(bridge):
    assert bridge.wait("state") == "ready"


def test_list_unread_reads_badges(bridge):
    items = bridge.wait("listUnread")
    by = {i["title"]: i for i in items}
    assert set(by) == {"Maria", "+55 11 98888-7777", "Família", "Pedro"}
    assert by["Maria"]["unread"] == 2 and by["+55 11 98888-7777"]["unread"] is None
    assert by["Família"]["isGroup"] and by["Pedro"]["media"] == "audio"
    assert by["Maria"]["preview"] == "Vocês atendem Unimed?"
    assert by["Maria"]["time"] == "10:32"
    assert by["Maria"]["isGroup"] is False and by["Maria"]["media"] is None


def test_list_unread_scrolls_virtualised_list_and_restores_scroll(bridge):
    # lista virtualizada: Pedro (13a linha) nao existe no DOM ate rolar
    assert bridge.wait_js("document.querySelectorAll('[role=listitem]').length") <= 3
    assert bridge.wait_js("document.querySelector('[data-chat=pedro]')") is None
    bridge.wait_js("document.getElementById('pane-side').scrollTop = 200; 1")
    items = bridge.wait("listUnread")
    assert "Pedro" in {i["title"] for i in items}
    assert bridge.wait_js("document.getElementById('pane-side').scrollTop") == 200


def test_list_unread_never_opens_chats(bridge):
    bridge.wait("listUnread")
    assert bridge.wait_js("clicks.length") == 0
    assert bridge.wait_js("document.querySelector('#main header').innerHTML") == ""


def test_list_unread_keeps_homonyms_separate(bridge_dup):
    items = [i for i in bridge_dup.wait("listUnread") if i["title"] == "Carlos"]
    assert sorted(i["unread"] for i in items) == [1, 4]


def test_title_count_scans_whole_list_and_restores_scroll(bridge_dup):
    bridge_dup.wait_js("document.getElementById('pane-side').scrollTop = 60; 1")
    assert bridge_dup.wait("titleCount", "Carlos") == 2
    assert bridge_dup.wait("titleCount", "Pedro") == 1  # fora da janela renderizada
    assert bridge_dup.wait_js("document.getElementById('pane-side').scrollTop") == 60


def test_open_chat_refuses_ambiguous_title(bridge_dup):
    assert bridge_dup.wait("openChat", "Carlos") == {"ok": False, "reason": "ambiguous"}
    assert bridge_dup.wait_js("clicks.length") == 0


def test_open_chat_scrolls_to_offscreen_row(bridge):
    assert bridge.wait("openChat", "Pedro")["ok"] is True
    assert bridge.wait_js("clicks") == ["pedro"]


def test_async_rerender_never_returns_stale_phone(bridge_async):
    assert bridge_async.wait("openChat", "Maria")["ok"] is True
    assert bridge_async.wait("currentChat")["phone"] == "5511977776666"
    # cabecalho troca na hora; mensagens de Maria ficam ~300ms no DOM
    assert bridge_async.wait("openChat", "Família")["ok"] is True
    assert bridge_async.wait("currentChat") == {"title": "Família", "phone": None}
    texts = [m["text"] for m in bridge_async.wait("lastMessages", 10)]
    assert "Vocês atendem Unimed?" not in texts


def test_last_messages_zero_returns_empty(bridge):
    bridge.wait("openChat", "Maria")
    assert bridge.wait("lastMessages", 0) == []


def test_title_count(bridge):
    assert bridge.wait("titleCount", "Maria") == 1
    assert bridge.wait("titleCount", "Mar") == 0
    assert bridge.wait("titleCount", "Ninguem") == 0


def test_open_unknown_chat_returns_not_found(bridge):
    assert bridge.wait("openChat", "Ninguem") == {"ok": False, "reason": "not_found"}


def test_current_chat_phone_from_data_id(bridge):
    assert bridge.wait("openChat", "Maria")["ok"] is True
    assert bridge.wait("currentChat") == {"title": "Maria", "phone": "5511977776666"}


def test_current_chat_group_has_no_phone(bridge):
    assert bridge.wait("openChat", "Família")["ok"] is True
    assert bridge.wait("currentChat") == {"title": "Família", "phone": None}


def test_last_messages(bridge):
    bridge.wait("openChat", "Maria")
    msgs = bridge.wait("lastMessages", 3)
    assert msgs == [
        {"fromMe": True, "text": "Tudo sim! Em que posso ajudar?", "time": "10:31", "media": None},
        {"fromMe": False, "text": "Vocês atendem Unimed?", "time": "10:32", "media": None},
        {"fromMe": False, "text": "", "time": "", "media": "imagem"},
    ]


def test_call_with_callback(bridge, qtbot):
    got = []
    bridge.call("titleCount", "Maria", callback=got.append)
    qtbot.waitUntil(lambda: got == [1], timeout=5000)


def test_js_error_raises_bridge_error(bridge):
    with pytest.raises(BridgeError):
        bridge.wait("naoExiste")


def test_wait_timeout_raises_bridge_error(bridge):
    # openChat aguarda o cabecalho; a funcao 'sleep' de teste nao existe em producao,
    # entao simulamos uma Promise pendente via funcao registrada na pagina.
    bridge.wait_js("window.__zzc.hang = () => new Promise(() => {}); 1")
    with pytest.raises(BridgeError, match="timeout"):
        bridge.wait("hang", timeout_ms=300)


# ---- Task 6: envio e remarcar como nao lida ----

def test_multiline_is_one_message(bridge):
    assert bridge.wait("openChat", "Maria")["ok"] is True
    assert bridge.wait("sendText", "Olá!\nLinha 2\r\n\nLinha 4")["ok"] is True
    assert bridge.wait_js("window.__sent") == ["Olá!\nLinha 2\n\nLinha 4"]
    assert bridge.wait_js("window.__composeText()") == ""


def test_single_line_send(bridge):
    bridge.wait("openChat", "Maria")
    assert bridge.wait("sendText", "Atendemos sim.") == {"ok": True}
    assert bridge.wait_js("window.__sent") == ["Atendemos sim."]
    last = bridge.wait("lastMessages", 1)[-1]
    assert last["fromMe"] is True and last["text"] == "Atendemos sim."


def test_send_unconfirmed_when_click_ignored(bridge):
    bridge.wait("openChat", "Maria")
    bridge.wait_js("window.__ignoreSendClick = true; 1")
    clicks0 = bridge.wait_js("window.__sendClicks")
    res = bridge.wait("sendText", "Atendemos sim.")
    assert res == {"ok": False, "error": "envio não confirmado"}
    assert bridge.wait_js("window.__sendClicks") == clicks0 + 1  # nunca clica duas vezes
    assert bridge.wait_js("window.__sent") == []


def test_send_unconfirmed_when_bubble_missing(bridge):
    bridge.wait("openChat", "Maria")
    bridge.wait_js("window.__noBubble = true; 1")
    res = bridge.wait("sendText", "Atendemos sim.")
    assert res == {"ok": False, "error": "envio não confirmado"}
    assert bridge.wait_js("window.__sendClicks") == 1


def test_send_unconfirmed_when_bubble_text_differs(bridge):
    bridge.wait("openChat", "Maria")
    bridge.wait_js("window.__bubbleText = 'outra coisa'; 1")
    assert bridge.wait("sendText", "Atendemos sim.") == {"ok": False, "error": "envio não confirmado"}


def test_concurrent_list_walks_are_serialised(bridge, qtbot):
    # sem a trava, o segundo percurso da lista falharia (bridge.js recusa percursos sobrepostos)
    got, errs = {}, []
    bridge.wait_js("document.getElementById('pane-side').scrollTop = 120; 1")
    for key, fn, args in (("list", "listUnread", ()), ("count", "titleCount", ("Pedro",)),
                          ("mark", "markUnread", ("João",)), ("open", "openChat", ("Pedro",))):
        bridge.call(fn, *args, callback=lambda v, k=key: got.__setitem__(k, v), errback=errs.append)
    qtbot.waitUntil(lambda: len(got) + len(errs) == 4, timeout=20000)
    assert errs == []
    assert "Pedro" in {i["title"] for i in got["list"]}
    assert got["count"] == 1 and got["mark"] is True and got["open"] == {"ok": True}


def test_current_chat_flags_lid(bridge):
    assert bridge.wait("openChat", "Lia")["ok"] is True
    assert bridge.wait("currentChat") == {"title": "Lia", "phone": None, "lid": True}


def test_does_not_overwrite_user_text(bridge):
    bridge.wait("openChat", "Maria")
    bridge.wait_js("window.__setCompose('rascunho meu'); 1")
    res = bridge.wait("sendText", "resposta")
    assert res == {"ok": False, "error": "caixa de texto já tem conteúdo"}
    assert bridge.wait_js("window.__sent") == []
    assert bridge.wait_js("window.__composeText()") == "rascunho meu"


def test_send_without_compose_box_reports_error(bridge):
    bridge.wait_js("document.querySelector('footer').remove(); 1")
    res = bridge.wait("sendText", "oi")
    assert res["ok"] is False and res["error"]
    assert bridge.wait_js("window.__sent") == []


def test_send_without_send_button_reports_error(bridge):
    bridge.wait("openChat", "Maria")
    bridge.wait_js("window.__noSendButton = true; 1")
    res = bridge.wait("sendText", "oi")
    assert res["ok"] is False and res["error"]
    assert bridge.wait_js("window.__sent") == []


def test_send_does_not_open_chats(bridge):
    bridge.wait("sendText", "oi")
    assert bridge.wait_js("clicks") == []


def test_mark_unread(bridge):
    assert bridge.wait("markUnread", "João") is True
    items = {i["title"]: i for i in bridge.wait("listUnread")}
    assert "João" in items and items["João"]["unread"] is None
    assert bridge.wait_js("clicks") == []  # nao abriu a conversa


def test_mark_unread_refuses_ambiguous_and_missing(bridge_dup):
    assert bridge_dup.wait("markUnread", "Carlos") is False
    assert bridge_dup.wait("markUnread", "Ninguem") is False
    assert bridge_dup.wait_js("window.__menuOpened") in (0, None)


def test_list_unread_current_whatsapp_format(bridge_novo):
    """Formato observado numa conta real em 2026: grupo sem icone (prefixo "Remetente: ")
    e midia como <svg><title>; a previa nunca deve ser o nome do remetente do grupo."""
    by = {i["title"]: i for i in bridge_novo.wait("listUnread")}
    assert set(by) == {"Maria", "+55 11 98888-7777", "Família", "Pedro"}
    assert by["Família"]["isGroup"] is True
    assert by["Família"]["preview"] == "Quem leva o bolo?"
    assert by["Maria"]["isGroup"] is False
    assert by["Pedro"]["media"] == "audio"
    assert by["Maria"]["unread"] == 2 and by["Família"]["unread"] == 3
