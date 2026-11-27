from zapzap_claude.knowledge import Knowledge


def test_knowledge_creates_template_and_reads_sections(tmp_path):
    k = Knowledge(tmp_path)
    assert (tmp_path / "respostas.md").exists()
    assert "consulta" in k.disclaimer.lower() and "prontuário" in k.disclaimer.lower()
    (tmp_path / "respostas.md").write_text("## Locais de urgência e emergência\nCAPS X\n## Outra\ny")
    assert k.urgency_places.strip() == "CAPS X"
    assert "## Outra" in k.text


def test_template_has_all_sections(tmp_path):
    k = Knowledge(tmp_path)
    for s in ["Secretária", "Agendamento", "Planos de saúde aceitos", "Planos NÃO aceitos",
              "Endereço e horários", "Tom das respostas", "Aviso sobre o WhatsApp",
              "Locais de urgência e emergência"]:
        assert f"## {s}" in k.text
    assert k.section("Inexistente") == ""
