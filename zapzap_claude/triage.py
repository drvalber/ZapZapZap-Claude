"""Orquestração da triagem: fusão de pessoas, chamada ao Claude e regras de segurança pós-Claude."""
import re
import unicodedata
from datetime import date

from .claude_client import run_triage
from .knowledge import Knowledge
from .models import ChatRef, TriageItem
from .pseudonym import build_payload
from .store import PersonalContacts

_PHONE_TITLE = re.compile(r"[\d\s+\-().]+")
_LONG_DIGITS = re.compile(r"\d(?:[\s\-().]*\d){7,}")
_WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
_ORDER = {"aulas": 0, "simples": 1, "rascunho": 2, "manual": 3}


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def _title_key(title: str) -> str:
    t = " ".join(title.split()).casefold()
    if t and _PHONE_TITLE.fullmatch(t):
        return "".join(c for c in t if c.isdigit())
    return t


def _weekday_index(text: str) -> int | None:
    t = _strip_accents(text.casefold()).strip().rstrip(".")
    t = re.sub(r"[-\s]*feira$", "", t)
    if len(t) < 3:
        return None
    for i, name in enumerate(_WEEKDAYS):
        if _strip_accents(name).startswith(t):
            return i
    return None


def recency_key(time: str, today: date | None = None) -> tuple:
    """Maior = mais recente. Formato desconhecido = o mais antigo."""
    today = today or date.today()
    t = time.strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", t)
    if m:
        return (4, int(m.group(1)) * 60 + int(m.group(2)))
    if t.casefold() == "ontem":
        return (3, 0)
    wd = _weekday_index(t)
    if wd is not None:
        ago = (today.weekday() - wd) % 7 or 7
        return (2, -ago)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", t)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        try:
            return (1, date(y, mo, d).toordinal())
        except ValueError:
            pass
    return (0, 0)


def merge_people(chats: list[ChatRef]) -> list[list[ChatRef]]:
    """Agrupa conversas da mesma pessoa (título normalizado); cada grupo do mais recente ao mais antigo.
    Pessoas na ordem da primeira aparição na lista."""
    groups: dict[str, list[ChatRef]] = {}
    for c in chats:
        groups.setdefault(_title_key(c.title), []).append(c)
    return [sorted(g, key=lambda c: recency_key(c.time), reverse=True) for g in groups.values()]


def _digit_runs(text: str) -> list[str]:
    return ["".join(c for c in m.group() if c.isdigit()) for m in _LONG_DIGITS.finditer(text)]


def _has_unknown_number(draft: str, knowledge_text: str) -> bool:
    known = _digit_runs(knowledge_text)
    return any(not any(d in k or k in d for k in known) for d in _digit_runs(draft))


REPEAT_MIN_CHARS = 20  # textos curtos ("Bom dia!") se repetem entre pessoas diferentes


def _repeat_key(preview: str) -> str:
    return " ".join(preview.split()).casefold()


def flag_repeats(items: list[TriageItem]) -> None:
    """Itens diferentes com a mesma última mensagem (ex.: a mesma pessoa em dois números
    desconhecidos) ganham uma nota apontando o outro. Nunca junta nem descarta itens."""
    by_key: dict[str, list[TriageItem]] = {}
    for it in items:
        if it.personal:
            continue
        key = _repeat_key(it.ref.preview)
        if len(key) >= REPEAT_MIN_CHARS:
            by_key.setdefault(key, []).append(it)
    for same in by_key.values():
        for it in same:
            others = ", ".join(f"{o.ref.title} (C{o.ref.account + 1})" for o in same if o is not it)
            if others:
                note = f"mesma mensagem que {others}"
                it.note = f"{it.note}; {note}" if it.note else note


def triage(chats: list[ChatRef], personal: PersonalContacts, knowledge: Knowledge,
           run=run_triage) -> list[TriageItem]:
    people = merge_people([c for c in chats if not c.is_group])
    slots: list[TriageItem | list[ChatRef]] = []
    to_claude: list[list[ChatRef]] = []
    for refs in people:
        if any(personal.is_personal(r.title, None) for r in refs):
            slots.append(TriageItem(refs[0], "manual", "pessoal", "", "", False, True, others=refs[1:]))
        else:
            slots.append(refs)
            to_claude.append(refs)

    answers: dict[str, dict] = {}
    mapping: dict[str, list[ChatRef]] = {}
    if to_claude:
        payload, mapping = build_payload(to_claude)
        for r in run(payload, knowledge.text):
            pid = r.get("id")
            if pid in mapping and pid not in answers:
                answers[pid] = r
    id_of = {id(refs): pid for pid, refs in mapping.items()}

    items: list[TriageItem] = []
    for slot in slots:
        if isinstance(slot, TriageItem):
            items.append(slot)
            continue
        r = answers.get(id_of[id(slot)])
        if r is None:
            items.append(TriageItem(slot[0], "manual", "", "", "", False, False,
                                    note="Claude não classificou", others=slot[1:]))
            continue
        group = r.get("grupo") if r.get("grupo") in _ORDER else "manual"
        clinical = bool(r.get("clinica"))
        draft = r.get("rascunho") or ""
        note = ""
        if clinical and group == "simples":
            group = "rascunho"
        if group != "manual" and _has_unknown_number(draft, knowledge.text):
            if group == "simples":
                group = "rascunho"
            note = "informação não está no arquivo"
        if group == "manual":
            draft = ""
        items.append(TriageItem(slot[0], group, r.get("resumo", ""), draft, r.get("motivo", ""),
                                clinical, False, note=note, others=slot[1:]))
    flag_repeats(items)
    return sorted(items, key=lambda i: _ORDER[i.group])  # estável: mantém a ordem do WhatsApp
