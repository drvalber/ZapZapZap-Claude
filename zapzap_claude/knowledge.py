import re
from pathlib import Path

DISCLAIMER_SECTION = "Aviso sobre o WhatsApp"
URGENCY_SECTION = "Locais de urgência e emergência"

TEMPLATE = f"""# Base de respostas

## Secretária
(Nome e papel da secretária, quando ela assume a conversa.)

## Agendamento
(Como agendar, remarcar e cancelar consultas.)

## Planos de saúde aceitos
(Liste os planos aceitos.)

## Planos NÃO aceitos
(Liste os planos não aceitos.)

## Endereço e horários
(Endereço do consultório e horários de atendimento.)

## Tom das respostas
(Cordial, claro e breve. Sem promessas de resultado nem diagnóstico por mensagem.)

## {DISCLAIMER_SECTION}
O WhatsApp serve apenas para dúvidas pontuais e não substitui a consulta. O sigilo do WhatsApp não é o de um prontuário: tenha cuidado com o que enviar por aqui.

## {URGENCY_SECTION}
(Liste CAPS, UPA, pronto-socorro e telefones de emergência da região.)
"""


class Knowledge:
    def __init__(self, base: Path):
        self.path = Path(base) / "respostas.md"
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(TEMPLATE, encoding="utf-8")

    @property
    def text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def section(self, title: str) -> str:
        lines = self.text.splitlines()
        out, inside = [], False
        for line in lines:
            m = re.match(r"##\s+(.*?)\s*$", line)
            if m and not line.startswith("###"):
                if inside:
                    break
                inside = m.group(1) == title
                continue
            if inside:
                out.append(line)
        return "\n".join(out).strip("\n")

    @property
    def disclaimer(self) -> str:
        return self.section(DISCLAIMER_SECTION)

    @property
    def urgency_places(self) -> str:
        return self.section(URGENCY_SECTION)
