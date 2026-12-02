import hashlib
import hmac
import json
import os
import secrets
from datetime import date
from pathlib import Path

DISCLAIMER_DAYS = 30


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _norm(s: str) -> str:
    return s.strip().casefold()


class PersonalContacts:
    """Contatos pessoais por título e/ou telefone. `pairs` guarda qual telefone foi gravado junto
    com qual título, para que desmarcar o título tire também o telefone."""

    def __init__(self, base: Path):
        self._path = Path(base) / "contatos_pessoais.json"

    def _read(self) -> dict:
        d = _load(self._path, {})
        return {"phones": list(d.get("phones", [])), "titles": list(d.get("titles", [])),
                "pairs": [p for p in d.get("pairs", []) if isinstance(p, dict)]}

    def is_personal(self, title: str, phone: str | None) -> bool:
        d = self._read()
        if phone and phone in d["phones"]:
            return True
        return _norm(title) in {_norm(t) for t in d["titles"]}

    def add(self, title: str, phone: str | None) -> None:
        d = self._read()
        if phone and phone not in d["phones"]:
            d["phones"].append(phone)
        if title and _norm(title) not in {_norm(t) for t in d["titles"]}:
            d["titles"].append(title)
        if title and phone:
            d["pairs"].append({"title": title, "phone": phone})
        _save(self._path, d)

    def remove(self, title: str, phone: str | None) -> None:
        d = self._read()
        drop = {phone} if phone else set()
        drop |= {p.get("phone") for p in d["pairs"] if _norm(p.get("title") or "") == _norm(title)}
        d["phones"] = [p for p in d["phones"] if p not in drop]
        d["titles"] = [t for t in d["titles"] if _norm(t) != _norm(title)]
        d["pairs"] = [p for p in d["pairs"]
                      if _norm(p.get("title") or "") != _norm(title) and p.get("phone") not in drop]
        _save(self._path, d)


class NotesStore:
    """Bloco de notas do painel: um texto livre em notas.txt, só para o dono (0600).
    Nunca vai para log, Claude ou WhatsApp."""

    def __init__(self, base: Path):
        self._path = Path(base) / "notas.txt"

    def load(self) -> str:
        try:
            return self._path.read_bytes().decode("utf-8", errors="replace")
        except FileNotFoundError:
            return ""

    def save(self, text: str) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".txt.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(text.encode("utf-8"))
        try:
            os.chmod(tmp, 0o600)
        except OSError:  # sistemas sem permissões POSIX
            pass
        tmp.replace(self._path)


def _secret(base: Path) -> bytes:
    """Segredo local de 32 bytes (segredo.key, 0600), criado no primeiro uso."""
    path = Path(base) / "segredo.key"
    try:
        data = path.read_bytes()
        if len(data) == 32:
            return data
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    data = secrets.token_bytes(32)
    tmp = path.with_suffix(".key.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    try:
        os.chmod(tmp, 0o600)
    except OSError:  # sistemas sem permissões POSIX
        pass
    tmp.replace(path)
    return data


class DisclaimerLog:
    """Datas dos avisos por telefone; sem telefone, por HMAC do título (nunca o nome em claro)."""

    def __init__(self, base: Path):
        self._base = Path(base)
        self._path = self._base / "avisos.json"

    def key(self, phone: str | None, title: str) -> str:
        if phone:
            return phone
        norm = " ".join((title or "").split()).casefold()
        mac = hmac.new(_secret(self._base), norm.encode("utf-8"), hashlib.sha256).hexdigest()
        return "h:" + mac

    def due(self, phone: str, today: date) -> bool:
        last = _load(self._path, {}).get(phone)
        if last is None:
            return True
        return (today - date.fromisoformat(last)).days >= DISCLAIMER_DAYS

    def record(self, phone: str, today: date) -> None:
        d = _load(self._path, {})
        d[phone] = today.isoformat()
        _save(self._path, d)


class AppConfig:
    DEFAULT_NAMES = ["Conta 1", "Conta 2", "Conta 3"]

    def __init__(self, base: Path):
        self._path = Path(base) / "config.json"

    @property
    def account_names(self) -> list[str]:
        names = _load(self._path, {}).get("account_names", [])
        return [names[i] if i < len(names) and names[i] else d
                for i, d in enumerate(self.DEFAULT_NAMES)]

    def set_account_name(self, i: int, name: str) -> None:
        if not 0 <= i < len(self.DEFAULT_NAMES):
            raise IndexError(i)
        cfg = _load(self._path, {})
        names = self.account_names
        names[i] = name
        cfg["account_names"] = names
        _save(self._path, cfg)

    @property
    def silenced_accounts(self) -> list[int]:
        """Contas cujas notificações chegam sem som."""
        v = _load(self._path, {}).get("silenced_accounts", [])
        n = len(self.DEFAULT_NAMES)
        return sorted({x for x in v if type(x) is int and 0 <= x < n}) if isinstance(v, list) else []

    def set_silenced(self, i: int, on: bool) -> None:
        if not 0 <= i < len(self.DEFAULT_NAMES):
            raise IndexError(i)
        cfg = _load(self._path, {})
        s = set(self.silenced_accounts)
        s.add(i) if on else s.discard(i)
        cfg["silenced_accounts"] = sorted(s)
        _save(self._path, cfg)

    @property
    def panel_sizes(self) -> list[int] | None:
        """Alturas de fila / item / notas no painel, ou None (usa o padrão)."""
        v = _load(self._path, {}).get("panel_sizes")
        if isinstance(v, list) and len(v) == 3 and all(type(x) is int and x >= 0 for x in v):
            return v
        return None

    def set_panel_sizes(self, sizes: list[int]) -> None:
        cfg = _load(self._path, {})
        cfg["panel_sizes"] = [int(x) for x in sizes]
        _save(self._path, cfg)
