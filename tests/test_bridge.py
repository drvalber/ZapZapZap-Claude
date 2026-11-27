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


def test_list_unread_scrolls_and_never_opens_chats(bridge):
    # o pane tem 150px e as linhas 60px: Pedro (5a) so aparece rolando
    assert bridge.wait_js("document.getElementById('pane-side').scrollHeight > "
                          "document.getElementById('pane-side').clientHeight")
    bridge.wait("listUnread")
    assert bridge.wait_js("clicks.length") == 0
    assert bridge.wait_js("document.querySelector('#main header')") is None
    assert bridge.wait_js("document.getElementById('pane-side').scrollTop") == 0


def test_title_count(bridge):
    assert bridge.wait("titleCount", "Maria") == 1
    assert bridge.wait("titleCount", "Mar") == 0
    assert bridge.wait("titleCount", "Ninguem") == 0


def test_open_unknown_chat_returns_false(bridge):
    assert bridge.wait("openChat", "Ninguem") is False


def test_current_chat_phone_from_data_id(bridge):
    assert bridge.wait("openChat", "Maria")
    assert bridge.wait("currentChat") == {"title": "Maria", "phone": "5511977776666"}


def test_current_chat_group_has_no_phone(bridge):
    assert bridge.wait("openChat", "Família")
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
