"""Roteiro de navegador optativo; executado somente com dados sintéticos de pytest."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright

from apps.clinica.factories import FonoFactory, PacienteEquipeFactory, PacienteFactory

PRIMEIRA_DATA = "2026-01-10"
SEGUNDA_DATA = "2026-01-11"
FIM = "2026-01-31"


@pytest.fixture
def fluxo_fono(live_server, settings):
    settings.WEB_CONSULTA_HABILITADA = True
    profissional = FonoFactory(username="fono-browser")
    crianca, outra = PacienteFactory.create_batch(2)
    PacienteEquipeFactory(paciente=crianca, profissional=profissional)
    PacienteEquipeFactory(paciente=outra, profissional=profissional)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            page = browser.new_page()
            page.set_default_timeout(5000)
            page.goto(f"{live_server.url}/entrar/")
            page.get_by_label("Usuário").fill(profissional.username)
            page.get_by_label("Senha").fill("senha-de-teste-12chars")
            page.get_by_role("button", name="Entrar").click()
            selecionar(page, crianca)
            yield page, crianca, outra
        finally:
            browser.close()


def selecionar(page, paciente):
    page.get_by_role("button", name=f"Prontuário {paciente.numero_prontuario}").click()
    expect(page.locator("#nome-paciente")).to_have_text(paciente.nome_civil)


def criar_avaliacao(page):
    page.get_by_label("Protocolo ou tipo de avaliação").fill("Protocolo fictício")
    page.get_by_label("Data da avaliação").fill(PRIMEIRA_DATA)
    page.get_by_label("Dificuldades observadas").fill("Dificuldade fictícia")
    page.get_by_role("button", name="Salvar avaliação").click()
    expect(page.locator("#historico-avaliacoes")).to_contain_text("Dificuldade fictícia")


def criar_plano(page):
    page.get_by_label("Texto revisado do objetivo ou justificativa").fill("Objetivo fictício")
    page.get_by_role("button", name="Aprovar objetivo").click()
    page.get_by_role("checkbox", name="Objetivo fictício").check()
    page.get_by_label("Meta: Objetivo fictício").fill("Meta fictícia")
    page.locator("#inicio-plano").fill(PRIMEIRA_DATA)
    page.locator("#fim-plano").fill(FIM)
    page.get_by_role("button", name="Salvar plano de teste").click()
    expect(page.locator("#historico-planos")).to_contain_text("Meta fictícia")


def criar_sessao(page, objetivo, atividade, data, tentativas):
    page.get_by_label("Data da sessão").fill(data)
    page.get_by_label("Atividade").fill(atividade)
    page.locator("#objetivo-sessao").select_option(objetivo)
    for i, codigo in enumerate(tentativas):
        page.get_by_role("button", name="Adicionar tentativa").click()
        page.get_by_label("Resultado da tentativa").nth(i).select_option(codigo)
    page.get_by_role("button", name="Salvar sessão de teste").click()
    expect(page.locator("#historico-sessoes")).to_contain_text(atividade)


def consultar_evolucao(page, objetivo):
    page.locator("#objetivo-evolucao").select_option(objetivo)
    page.locator("#inicio-evolucao").fill(PRIMEIRA_DATA)
    page.locator("#fim-evolucao").fill(FIM)
    page.get_by_role("button", name="Ver evolução").click()
    return page.locator("#resultado-evolucao")


def test_fluxo_fono_com_correcao_e_nova_sessao(fluxo_fono):
    page, _, _ = fluxo_fono
    criar_avaliacao(page)
    criar_plano(page)
    objetivo = page.locator("#objetivo-sessao option").nth(1).get_attribute("value")
    assert objetivo
    criar_sessao(page, objetivo, "Sessão inicial fictícia", PRIMEIRA_DATA, ["I", "E", "G"])
    resultado = consultar_evolucao(page, objetivo)
    expect(resultado).to_contain_text("1 sessão(ões) · 3 tentativa(s)")
    expect(resultado).to_contain_text("Independentes: 1 de 3 (33.33%)")

    page.get_by_role("button", name="Corrigir sessão").click()
    page.get_by_label("Atividade").fill("Sessão corrigida fictícia")
    page.get_by_label("Resultado da tentativa").nth(1).select_option("I")
    page.get_by_role("button", name="Salvar sessão de teste").click()
    expect(page.locator("#historico-sessoes")).to_contain_text("Sessão corrigida fictícia")
    expect(page.locator("#historico-sessoes")).to_contain_text("excluída da evolução")
    resultado = consultar_evolucao(page, objetivo)
    expect(resultado).to_contain_text("1 sessão(ões) · 3 tentativa(s)")
    expect(resultado).to_contain_text("Independentes: 2 de 3 (66.67%)")

    criar_sessao(page, objetivo, "Nova sessão fictícia", SEGUNDA_DATA, ["I"])
    resultado = consultar_evolucao(page, objetivo)
    expect(resultado).to_contain_text("1 sessão(ões) · 1 tentativa(s)")
    expect(resultado).to_contain_text("Independentes: 1 de 1 (100%)")


def test_cancelar_correcao_e_trocar_paciente_limpa_edicao(fluxo_fono):
    page, crianca, outra = fluxo_fono
    criar_avaliacao(page)
    criar_plano(page)
    objetivo = page.locator("#objetivo-sessao option").nth(1).get_attribute("value")
    assert objetivo
    criar_sessao(page, objetivo, "Sessão fictícia", PRIMEIRA_DATA, ["I"])
    for tipo, rotulo in (
        ("avaliacao", "avaliação"),
        ("plano", "plano"),
        ("sessao", "sessão"),
    ):
        page.get_by_role("button", name=f"Corrigir {rotulo}").click()
        assert page.locator(f"#corrige-{tipo}").input_value()
        page.locator(f"#cancelar-{tipo}").click()
        expect(page.locator(f"#corrige-{tipo}")).to_have_value("")
        page.get_by_role("button", name=f"Corrigir {rotulo}").click()
        selecionar(page, outra)
        expect(page.locator(f"#corrige-{tipo}")).to_have_value("")
        selecionar(page, crianca)
