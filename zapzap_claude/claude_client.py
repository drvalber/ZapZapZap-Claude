"""Chama o Claude Code instalado como subprocesso isolado (sem ferramentas, MCP, skills ou CLAUDE.md)."""
import json
import subprocess
import tempfile
from importlib import resources

_ITEM = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "grupo": {"type": "string", "enum": ["aulas", "simples", "rascunho", "manual"]},
        "resumo": {"type": "string"},
        "rascunho": {"type": "string"},
        "motivo": {"type": "string"},
        "clinica": {"type": "boolean"},
    },
    "required": ["id", "grupo", "resumo", "rascunho", "motivo", "clinica"],
    "additionalProperties": False,
}
TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {"itens": {"type": "array", "items": _ITEM}},
    "required": ["itens"],
    "additionalProperties": False,
}


class ClaudeError(Exception):
    """Mensagem legível para mostrar ao usuário."""


def load_system_prompt() -> str:
    return resources.files("zapzap_claude").joinpath("prompt_triagem.md").read_text(encoding="utf-8")


def build_command(system_prompt: str) -> list[str]:
    return ["claude", "-p", "--output-format", "json", "--json-schema", json.dumps(TRIAGE_SCHEMA),
            "--tools", "", "--strict-mcp-config", "--setting-sources", "",
            "--disable-slash-commands", "--no-session-persistence",
            "--system-prompt", system_prompt]


def _validate(itens) -> list[dict]:
    if not isinstance(itens, list):
        raise ClaudeError("Resposta do Claude fora do formato esperado.")
    spec = _ITEM["properties"]
    for it in itens:
        if not isinstance(it, dict) or set(it) != set(spec):
            raise ClaudeError("Resposta do Claude fora do formato esperado.")
        for key, rule in spec.items():
            ok = isinstance(it[key], bool) if rule["type"] == "boolean" else isinstance(it[key], str)
            if not ok or ("enum" in rule and it[key] not in rule["enum"]):
                raise ClaudeError("Resposta do Claude fora do formato esperado.")
    return itens


def parse_output(stdout: str) -> list[dict]:
    try:
        env = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        raise ClaudeError("Resposta do Claude Code não é JSON válido.") from None
    if not isinstance(env, dict):
        raise ClaudeError("Resposta do Claude Code não é JSON válido.")
    if env.get("is_error"):
        raise ClaudeError(f"Claude Code retornou erro: {str(env.get('result') or 'desconhecido')[:200]}")
    data = env.get("structured_output")
    if data is None:
        try:
            data = json.loads(env.get("result") or "")
        except (json.JSONDecodeError, TypeError):
            raise ClaudeError("Resposta do Claude fora do formato esperado.") from None
    if not isinstance(data, dict):
        raise ClaudeError("Resposta do Claude fora do formato esperado.")
    return _validate(data.get("itens"))


def run_triage(payload: list[dict], knowledge_text: str, timeout_s: int = 180) -> list[dict]:
    message = (
        "# BASE DE RESPOSTAS\n\n" + knowledge_text +
        "\n\n# LISTA DE CONVERSAS (JSON)\n\n" + json.dumps(payload, ensure_ascii=False, indent=1)
    )
    cmd = build_command(load_system_prompt())
    try:
        with tempfile.TemporaryDirectory() as cwd:
            proc = subprocess.run(cmd, input=message, capture_output=True, text=True,
                                  cwd=cwd, timeout=timeout_s)
    except FileNotFoundError:
        raise ClaudeError("Claude Code não encontrado. Instale-o e entre na sua conta.") from None
    except subprocess.TimeoutExpired:
        raise ClaudeError(f"O Claude demorou mais de {timeout_s}s para responder.") from None
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[:200]
        raise ClaudeError(f"Claude Code não está logado ou falhou: {detail}")
    return parse_output(proc.stdout)
