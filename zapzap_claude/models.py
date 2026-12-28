from dataclasses import dataclass, field
from typing import Literal

Group = Literal["aulas", "simples", "rascunho", "manual"]


@dataclass
class ChatRef:
    account: int
    title: str
    preview: str
    time: str
    unread: int | None  # None = marcada manualmente como não lida
    is_group: bool
    media: str | None  # audio | imagem | video | documento | figurinha | None


@dataclass
class TriageItem:
    ref: ChatRef  # conversa mais recente da pessoa (a resposta sai por ela)
    group: Group
    summary: str
    draft: str
    reason: str
    clinical: bool
    personal: bool
    note: str = ""
    others: list[ChatRef] = field(default_factory=list)  # não lidas da pessoa em outras contas
