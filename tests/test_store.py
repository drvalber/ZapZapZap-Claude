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
