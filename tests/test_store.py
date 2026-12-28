from datetime import date

from zapzap_claude.store import AppConfig, DisclaimerLog, PersonalContacts


def test_personal_by_phone_or_title(tmp_path):
    p = PersonalContacts(tmp_path)
    p.add("Mãe", "5511999990000")
    assert p.is_personal("Outro nome", "5511999990000")
    assert p.is_personal("Mãe", None)
    assert PersonalContacts(tmp_path).is_personal("Mãe", None)  # persistiu


def test_personal_remove(tmp_path):
    p = PersonalContacts(tmp_path)
    p.add("Mãe", "5511999990000")
    p.remove("Mãe", "5511999990000")
    assert not p.is_personal("Mãe", "5511999990000")
    assert not PersonalContacts(tmp_path).is_personal("Mãe", None)


def test_disclaimer_due_after_30_days(tmp_path):
    d = DisclaimerLog(tmp_path)
    d.record("55119", date(2026, 11, 1))
    assert not d.due("55119", date(2026, 11, 30))
    assert d.due("55119", date(2026, 12, 1))
    assert d.due("outro", date(2026, 11, 2))
    assert not DisclaimerLog(tmp_path).due("55119", date(2026, 11, 2))  # persistiu


def test_config_defaults_and_rename(tmp_path):
    c = AppConfig(tmp_path)
    assert c.account_names == ["Conta 1", "Conta 2", "Conta 3"]
    c.set_account_name(1, "Consultório")
    assert AppConfig(tmp_path).account_names == ["Conta 1", "Consultório", "Conta 3"]


def test_personal_remove_takes_paired_phone(tmp_path):
    from zapzap_claude.store import PersonalContacts
    pc = PersonalContacts(tmp_path)
    pc.add("Ana", "5511999")
    pc.add("Bia", "5511888")
    pc.remove("ana", None)
    assert not pc.is_personal("Ana", None)
    assert not pc.is_personal("x", "5511999")
    assert pc.is_personal("Bia", None) and pc.is_personal("x", "5511888")


def test_notes_roundtrip_utf8_and_0600(tmp_path):
    import os
    from zapzap_claude.store import NotesStore
    f = tmp_path / "notas.txt"
    f.write_text("velho", encoding="utf-8")
    os.chmod(f, 0o644)
    ns = NotesStore(tmp_path)
    ns.save("ligar sexta ✓ 😀\nlinha 2")
    assert NotesStore(tmp_path).load() == "ligar sexta ✓ 😀\nlinha 2"
    assert f.stat().st_mode & 0o777 == 0o600


def test_notes_missing_or_bad_bytes(tmp_path):
    from zapzap_claude.store import NotesStore
    assert NotesStore(tmp_path).load() == ""
    (tmp_path / "notas.txt").write_bytes(b"ok \xff")
    assert NotesStore(tmp_path).load().startswith("ok ")


def test_panel_sizes(tmp_path):
    import json
    from zapzap_claude.store import AppConfig
    c = AppConfig(tmp_path)
    assert c.panel_sizes is None
    c.set_panel_sizes([1, 2, 3])
    assert AppConfig(tmp_path).panel_sizes == [1, 2, 3]
    for bad in ("x", [1, 2], [1, "a", 3]):
        (tmp_path / "config.json").write_text(json.dumps({"panel_sizes": bad}))
        assert AppConfig(tmp_path).panel_sizes is None
