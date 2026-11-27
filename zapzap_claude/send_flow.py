"""Camada de segurança entre o clique em "Enviar" e a ponte do WhatsApp Web.

Nenhum conteúdo de mensagem é registrado em log nem gravado em disco aqui.
"""
import re
from dataclasses import dataclass
from datetime import date

from .knowledge import Knowledge
from .models import ChatRef, TriageItem
from .pseudonym import fill_name
from .store import DisclaimerLog, PersonalContacts
from .wa.bridge import SCAN_TIMEOUT_MS, BridgeError, WABridge

LAST_N = 5
_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")
CHANGED = "conversa mudou: refaça a sugestão"
UNCONFIRMED = "envio não confirmado"
# Motivos de recusa do openChat (bridge.js) -> mensagem ao usuário. Nesses casos nada foi clicado.
OPEN_REASONS = {
    "not_found": "contato não encontrado na lista",
    "ambiguous": "há mais de um contato com esse nome; responda manualmente",
}
OPEN_FAILED = "não consegui abrir a conversa; responda manualmente"


@dataclass
class Refused:
    reason: str
    retriage: bool = False


@dataclass
class Prepared:
    text: str
    phone: str | None
    has_disclaimer: bool
    # Estado da última mensagem na preparação (usado para detectar mudança antes de enviar).
    last_seen: tuple[tuple, ...] | None = None
    disclaimer_text: str = ""


def _norm(s: str) -> str:
    return " ".join((s or "").split()).casefold()


def _strip_ellipsis(s: str) -> str:
    for tail in ("…", "..."):
        if s.endswith(tail):
            return s[: -len(tail)].rstrip()
    return s


def _hhmm(t) -> str | None:
    m = _HHMM.match((t or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _matches_preview(item: TriageItem, last: dict) -> bool:
    """Confere positivamente que a última mensagem é a que foi triada."""
    ref_time, msg_time = _hhmm(item.ref.time), _hhmm(last.get("time"))
    if ref_time and msg_time and ref_time != msg_time:  # só compara quando ambos são HH:MM
        return False
    text = _norm(last.get("text") or "")
    if not text:  # mídia sem texto: só aceita se a triagem também viu mídia
        return bool(item.ref.media and last.get("media"))
    prev = _strip_ellipsis(_norm(item.ref.preview))
    return bool(prev) and text.startswith(prev)


def _snap(m: dict) -> tuple:
    return (bool(m.get("fromMe")), m.get("text") or "", m.get("time") or "", m.get("media"))


def _mark_unread(bridge: WABridge, title: str) -> None:
    try:
        bridge.wait("markUnread", title, timeout_ms=SCAN_TIMEOUT_MS)
    except BridgeError:
        pass


def _comm(e: BridgeError) -> str:
    return f"erro de comunicação com o WhatsApp: {e}"


def _check_state(bridge: WABridge, item: TriageItem, expect_phone: str | None,
                 expect_last: tuple | None) -> tuple[Refused | None, str | None, tuple | None]:
    """Confere cabeçalho e última mensagem. Devolve (recusa, telefone, snapshot)."""
    title = item.ref.title
    cur = bridge.wait("currentChat") or {}
    if cur.get("title") != title:
        return Refused("a conversa aberta não é a esperada", retriage=True), None, None
    phone = cur.get("phone")
    if expect_phone and phone and phone != expect_phone:
        return Refused("a conversa aberta não é a esperada", retriage=True), phone, None
    msgs = list(bridge.wait("lastMessages", LAST_N) or [])
    if not msgs:
        return Refused(CHANGED, retriage=True), phone, None
    last = msgs[-1]
    if last.get("fromMe"):
        return Refused(CHANGED, retriage=True), phone, None
    snap = tuple(_snap(m) for m in msgs)
    if expect_last is not None:
        if snap != expect_last:
            return Refused(CHANGED, retriage=True), phone, snap
    elif not _matches_preview(item, last):
        return Refused(CHANGED, retriage=True), phone, snap
    return None, phone, snap


def prepare(item: TriageItem, bridge, personal: PersonalContacts, disclaimers: DisclaimerLog,
            knowledge: Knowledge, today: date) -> Prepared | Refused:
    # `bridge` pode ser a lista de pontes (índice = conta) ou uma única ponte.
    b = bridge[item.ref.account] if isinstance(bridge, list) else bridge
    title = item.ref.title
    try:
        # openChat pode clicar na linha antes de confirmar: em erro, já pode ter marcado como lida
        res = b.wait("openChat", title, timeout_ms=SCAN_TIMEOUT_MS) or {}
        if not res.get("ok"):
            reason = res.get("reason")
            if reason in OPEN_REASONS:  # recusou antes de clicar: a conversa continua como estava
                return Refused(OPEN_REASONS[reason])
            _mark_unread(b, title)
            return Refused(OPEN_FAILED)
        refused, phone, snap = _check_state(b, item, None, None)
        if refused:
            _mark_unread(b, title)
            return refused
        if personal.is_personal(title, phone):
            _mark_unread(b, title)
            return Refused("contato pessoal")
        text = fill_name(item.draft, title)
        has = False
        if item.clinical and disclaimers.due(disclaimers.key(phone, title), today):
            text += "\n\n" + knowledge.disclaimer
            has = True
        return Prepared(text, phone, has, snap, knowledge.disclaimer if has else "")
    except BridgeError as e:
        _mark_unread(b, title)
        return Refused(_comm(e))


def send(prepared: Prepared, final_text: str, item: TriageItem, bridges: list[WABridge],
         disclaimers: DisclaimerLog, today: date) -> Refused | None:
    b = bridges[item.ref.account]
    title = item.ref.title
    try:
        refused, _, _ = _check_state(b, item, prepared.phone, prepared.last_seen)
    except BridgeError as e:
        _mark_unread(b, title)
        return Refused(_comm(e))
    if refused:
        _mark_unread(b, title)
        return refused
    try:
        res = b.wait("sendText", final_text) or {}
    except BridgeError as e:
        _mark_unread(b, title)
        return Refused(_comm(e) + "; a caixa de texto pode conter texto parcial, confira antes de tentar de novo")
    if not res.get("ok"):
        _mark_unread(b, title)
        if res.get("error") == UNCONFIRMED:
            # o clique em Enviar aconteceu mas a mensagem não apareceu: pode ou não ter saído
            return Refused(f"{UNCONFIRMED}: confira na conversa se a mensagem saiu antes de tentar de "
                           "novo; a caixa de texto pode ainda conter o texto")
        return Refused(f"não enviado: {res.get('error')}; a caixa de texto da conversa pode conter "
                       "texto parcial, confira e limpe antes de tentar de novo")
    if prepared.has_disclaimer and prepared.disclaimer_text and prepared.disclaimer_text in final_text:
        disclaimers.record(disclaimers.key(prepared.phone, title), today)
    return None


def close_others(item: TriageItem, bridges: list[WABridge], phone: str | None) -> list[str]:
    notes: list[str] = []
    for other in item.others:
        note = f"Conta {other.account + 1}: não confirmei que é a mesma pessoa; deixei não lida"
        b = bridges[other.account]
        try:
            res = b.wait("openChat", other.title, timeout_ms=SCAN_TIMEOUT_MS) or {}
            if not res.get("ok"):
                if res.get("reason") not in OPEN_REASONS:
                    _mark_unread(b, other.title)
                notes.append(note)
                continue
            cur = b.wait("currentChat") or {}
            ophone = cur.get("phone")
            if phone and ophone and ophone == phone and cur.get("title") == other.title:
                continue
            _mark_unread(b, other.title)
            notes.append(note)
        except BridgeError:
            _mark_unread(b, other.title)
            notes.append(note)
    return notes


def skip(item: TriageItem, bridges: list[WABridge]) -> None:
    _mark_unread(bridges[item.ref.account], item.ref.title)
