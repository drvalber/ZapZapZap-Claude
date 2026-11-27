import json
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
    def __init__(self, base: Path):
        self._path = Path(base) / "contatos_pessoais.json"

    def _read(self) -> dict:
        d = _load(self._path, {})
        return {"phones": list(d.get("phones", [])), "titles": list(d.get("titles", []))}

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
        _save(self._path, d)

    def remove(self, title: str, phone: str | None) -> None:
        d = self._read()
        d["phones"] = [p for p in d["phones"] if p != phone]
        d["titles"] = [t for t in d["titles"] if _norm(t) != _norm(title)]
        _save(self._path, d)


class DisclaimerLog:
    def __init__(self, base: Path):
        self._path = Path(base) / "avisos.json"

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
