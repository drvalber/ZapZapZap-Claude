"""Pseudônimos para o Claude: nomes e telefones nunca saem do app."""
import re

from .models import ChatRef

# 8+ dígitos, com espaços, traços, pontos, parênteses ou + entre eles
_PHONE = re.compile(r"(?<!\d)[+(]?\d(?:[\s\-().‑–]*\d){7,}")
_NOME = re.compile(r"(,?)[ \t]*\{nome\}[ \t]*(,?)")
_PHONE_TITLE = re.compile(r"[\d\s+\-().]+")


def scrub(text: str) -> str:
    return _PHONE.sub("[número]", text)


def build_payload(people: list[list[ChatRef]]) -> tuple[list[dict], dict[str, list[ChatRef]]]:
    payload: list[dict] = []
    mapping: dict[str, list[ChatRef]] = {}
    for n, refs in enumerate(people, start=1):
        pid = f"Contato {n}"
        mapping[pid] = refs
        payload.append({
            "id": pid,
            "mensagens": [
                {"conta": f"Conta {r.account + 1}", "previa": scrub(r.preview),
                 "midia": r.media, "nao_lidas": r.unread}
                for r in refs
            ],
        })
    return payload, mapping


def _first_name(title: str) -> str | None:
    for word in title.split():
        if any(c.isalpha() for c in word):
            letters = "".join(c for c in word if c.isalnum() or c in "-'’")
            return letters or None
    return None


def fill_name(draft: str, title: str) -> str:
    if "{nome}" not in draft:
        return draft
    stripped = title.strip()
    if not stripped or _PHONE_TITLE.fullmatch(stripped):
        name = None
    else:
        name = _first_name(stripped)
    if name:
        return draft.replace("{nome}", name)

    def drop(m: re.Match) -> str:
        trail = m.group(2)
        rest = m.string[m.end():]
        if m.start() == 0:
            return ""
        if trail:  # "Oi {nome}, tudo" -> "Oi, tudo"; "Olá, {nome}, tudo" -> "Olá, tudo"
            return ","
        # "Olá, {nome}!" -> "Olá!"; "Oi {nome} tudo" -> "Oi tudo"
        return "" if not rest or rest[0] in "!?.;:" else " "

    out = _NOME.sub(drop, draft).strip()
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"\s+([!?.,;])", r"\1", out)
    return out[:1].upper() + out[1:]
