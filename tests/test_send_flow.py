from datetime import date

import pytest

from zapzap_claude.knowledge import Knowledge
from zapzap_claude.models import ChatRef, TriageItem
from zapzap_claude.send_flow import Prepared, Refused, close_others, prepare, send, skip
from zapzap_claude.store import DisclaimerLog, PersonalContacts
from zapzap_claude.wa.bridge import BridgeError

TODAY = date(2026, 11, 27)


class FakeBridge:
    def __init__(self, title="Ana", phone="5511999990000", count=1, messages=None,
                 open_ok=True, send_result=None, fail_on=None):
        self.title, self.phone, self.count = title, phone, count
        self.messages = messages if messages is not None else [
            {"fromMe": False, "text": "Oi doutor, tudo bem?", "time": "10:00", "media": None}]
        self.open_ok = open_ok
        self.send_result = send_result or {"ok": True}
        self.fail_on = fail_on
        self.current = None
        self.calls = []
        self.sent = []

    def wait(self, fn, *args, timeout_ms=15000):
        self.calls.append((fn, args))
        if fn == self.fail_on:
            raise BridgeError("boom")
        if fn == "titleCount":
            return self.count
        if fn == "openChat":
            if self.open_ok:
                self.current = args[0]
            return self.open_ok
        if fn == "currentChat":
            return {"title": self.title, "phone": self.phone}
        if fn == "lastMessages":
            return list(self.messages)
        if fn == "sendText":
            self.sent.append(args[0])
            return self.send_result
        if fn == "markUnread":
            return True
        raise AssertionError(fn)

    def names(self):
        return [c[0] for c in self.calls]


def ref(account=0, title="Ana", preview="Oi doutor", time="10:00"):
    return ChatRef(account, title, preview, time, 1, False, None)


def item(clinical=False, others=None, draft="Olá, {nome}!", **kw):
    return TriageItem(ref(**kw), "rascunho", "s", draft, "r", clinical, False, others=others or [])


@pytest.fixture
def env(tmp_path):
    k = Knowledge(tmp_path)
    return PersonalContacts(tmp_path), DisclaimerLog(tmp_path), k


def do_prepare(it, b, env):
    personal, disc, k = env
    return prepare(it, [b], personal, disc, k, TODAY)


def test_duplicate_title_refused(env):
    b = FakeBridge(count=2)
    r = do_prepare(item(), b, env)
    assert isinstance(r, Refused) and "mais de um contato" in r.reason
    assert "sendText" not in b.names() and "markUnread" not in b.names()


def test_prepare_ok(env):
    p = do_prepare(item(), FakeBridge(), env)
    assert isinstance(p, Prepared) and p.text == "Olá, Ana!" and not p.has_disclaimer


def test_personal_refused_and_unread(env):
    env[0].add("Ana", None)
    b = FakeBridge()
    r = do_prepare(item(), b, env)
    assert r.reason == "contato pessoal" and "markUnread" in b.names()


def test_new_incoming_message_refuses(env):
    b = FakeBridge(messages=[{"fromMe": False, "text": "Outra coisa", "time": "10:05", "media": None}])
    r = do_prepare(item(), b, env)
    assert isinstance(r, Refused) and r.retriage and "markUnread" in b.names()


def test_already_answered_on_phone(env):
    b = FakeBridge(messages=[{"fromMe": False, "text": "Oi doutor", "time": "10:00", "media": None},
                             {"fromMe": True, "text": "Oi!", "time": "10:02", "media": None}])
    r = do_prepare(item(), b, env)
    assert r.reason == "conversa mudou: refaça a sugestão" and r.retriage
    assert "markUnread" in b.names()


def test_disclaimer_added_once_per_30_days(env):
    b = FakeBridge()
    it = item(clinical=True)
    p = do_prepare(it, b, env)
    assert p.has_disclaimer and p.text.endswith("\n\n" + env[2].disclaimer)
    assert send(p, p.text, it, [b], env[1], TODAY) is None
    assert b.sent == [p.text]
    assert not env[1].due("5511999990000", TODAY)
    assert not do_prepare(it, FakeBridge(), env).has_disclaimer


def test_disclaimer_removed_by_user_not_recorded(env):
    b = FakeBridge()
    it = item(clinical=True)
    p = do_prepare(it, b, env)
    assert send(p, "Olá, Ana!", it, [b], env[1], TODAY) is None
    assert env[1].due("5511999990000", TODAY)


def test_phone_none_uses_title_key(env):
    b = FakeBridge(phone=None)
    it = item(clinical=True)
    p = do_prepare(it, b, env)
    assert p.has_disclaimer and p.phone is None
    assert send(p, p.text, it, [b], env[1], TODAY) is None
    assert not env[1].due("title:Ana", TODAY)


def test_send_rechecks_new_message(env):
    b = FakeBridge()
    it = item()
    p = do_prepare(it, b, env)
    b.messages.append({"fromMe": False, "text": "Urgente!", "time": "10:06", "media": None})
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert r.retriage and b.sent == [] and "markUnread" in b.names()


def test_send_rechecks_header(env):
    b = FakeBridge()
    it = item()
    p = do_prepare(it, b, env)
    b.title = "Bruno"
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert r.retriage and b.sent == []


def test_send_failure_mentions_partial_text(env):
    b = FakeBridge(send_result={"ok": False, "error": "caixa ocupada"})
    it = item(clinical=True)
    p = do_prepare(it, b, env)
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert "não enviado: caixa ocupada" in r.reason and "caixa de texto" in r.reason
    assert "markUnread" in b.names() and env[1].due("5511999990000", TODAY)


def test_bridge_error_never_escapes_and_no_retry(env):
    b = FakeBridge(fail_on="sendText")
    it = item()
    p = do_prepare(it, b, env)
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert r.reason.startswith("erro de comunicação com o WhatsApp") and b.names().count("sendText") == 1
    assert isinstance(do_prepare(it, FakeBridge(fail_on="titleCount"), env), Refused)


def test_skip_marks_unread():
    b = FakeBridge()
    o = FakeBridge()
    skip(item(others=[ref(1, "Ana")]), [b, o])
    assert ("markUnread", ("Ana",)) in b.calls and o.calls == []


def test_others_marked_read_after_send():
    a, o = FakeBridge(), FakeBridge(title="Ana2", phone="5511999990000")
    notes = close_others(item(others=[ref(1, "Ana2")]), [a, o], "5511999990000")
    assert notes == [] and "markUnread" not in o.names() and "openChat" in o.names()


def test_others_with_different_phone_stay_unread():
    o1, o2 = FakeBridge(phone="5511888880000"), FakeBridge(phone=None)
    notes = close_others(item(others=[ref(1, "X"), ref(2, "Y")]), [FakeBridge(), o1, o2], "5511999990000")
    assert notes == ["Conta 2: não confirmei que é a mesma pessoa; deixei não lida",
                     "Conta 3: não confirmei que é a mesma pessoa; deixei não lida"]
    assert "markUnread" in o1.names() and "markUnread" in o2.names()


def test_others_unknown_sent_phone():
    o = FakeBridge()
    assert len(close_others(item(others=[ref(1, "X")]), [FakeBridge(), o], None)) == 1
    assert "markUnread" in o.names()


def test_titlecount_zero_wording(env):
    r = do_prepare(item(), FakeBridge(count=0), env)
    assert r.reason == "contato não encontrado na lista"


def test_prepare_open_false_marks_unread(env):
    b = FakeBridge(open_ok=False)
    r = do_prepare(item(), b, env)
    assert isinstance(r, Refused) and ("markUnread", ("Ana",)) in b.calls


def test_prepare_open_bridgeerror_marks_unread(env):
    b = FakeBridge(fail_on="openChat")
    r = do_prepare(item(), b, env)
    assert r.reason.startswith("erro de comunicação") and ("markUnread", ("Ana",)) in b.calls


def test_media_only_new_message_refused(env):
    b = FakeBridge(messages=[{"fromMe": False, "text": "", "time": "10:05", "media": "imagem"}])
    r = do_prepare(item(), b, env)
    assert r.retriage and "markUnread" in b.names()


def test_short_prefix_new_message_refused(env):
    b = FakeBridge(messages=[{"fromMe": False, "text": "Oi", "time": "10:00", "media": None}])
    r = do_prepare(item(), b, env)
    assert r.retriage and "markUnread" in b.names()


def test_time_mismatch_refused(env):
    b = FakeBridge(messages=[{"fromMe": False, "text": "Oi doutor, tudo bem?", "time": "11:00", "media": None}])
    assert do_prepare(item(), b, env).retriage


def test_truncated_preview_passes(env):
    assert isinstance(do_prepare(item(preview="Oi doutor, tudo…"), FakeBridge(), env), Prepared)


def test_media_triaged_media_passes(env):
    it = item(preview="")
    it.ref.media = "audio"
    b = FakeBridge(messages=[{"fromMe": False, "text": "", "time": "10:00", "media": "audio"}])
    assert isinstance(do_prepare(it, b, env), Prepared)


def test_send_recheck_last_fromme(env):
    b = FakeBridge()
    it = item()
    p = do_prepare(it, b, env)
    b.messages.append({"fromMe": True, "text": "respondi", "time": "10:07", "media": None})
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert r.retriage and b.sent == [] and "markUnread" in b.names()


def test_send_earlier_message_change_detected(env):
    b = FakeBridge(messages=[{"fromMe": True, "text": "a", "time": "09:00", "media": None},
                             {"fromMe": False, "text": "Oi doutor, tudo bem?", "time": "10:00", "media": None}])
    it = item()
    p = do_prepare(it, b, env)
    b.messages[0] = {"fromMe": True, "text": "editada", "time": "09:00", "media": None}
    assert send(p, p.text, it, [b], env[1], TODAY).retriage and b.sent == []


def test_send_bridgeerror_before_sendtext_no_partial_text(env):
    b = FakeBridge()
    it = item()
    p = do_prepare(it, b, env)
    b.fail_on = "lastMessages"
    r = send(p, p.text, it, [b], env[1], TODAY)
    assert "parcial" not in r.reason and b.sent == [] and "markUnread" in b.names()


def test_close_others_open_false_marks_unread():
    o = FakeBridge(open_ok=False)
    notes = close_others(item(others=[ref(1, "X")]), [FakeBridge(), o], "5511999990000")
    assert len(notes) == 1 and ("markUnread", ("X",)) in o.calls


def test_close_others_header_mismatch():
    o = FakeBridge(title="Outro", phone="5511999990000")
    notes = close_others(item(others=[ref(1, "X")]), [FakeBridge(), o], "5511999990000")
    assert len(notes) == 1 and "markUnread" in o.names()


def test_older_chat_time_label_skips_time_check(env):
    assert isinstance(do_prepare(item(time="Ontem"), FakeBridge(), env), Prepared)


def test_time_normalized_and_mismatch(env):
    msgs = [{"fromMe": False, "text": "Oi doutor, tudo bem?", "time": "09:05", "media": None}]
    assert isinstance(do_prepare(item(time="9:05"), FakeBridge(messages=msgs), env), Prepared)
    msgs = [{"fromMe": False, "text": "Oi doutor, tudo bem?", "time": "10:05", "media": None}]
    assert do_prepare(item(time="10:00"), FakeBridge(messages=msgs), env).retriage
