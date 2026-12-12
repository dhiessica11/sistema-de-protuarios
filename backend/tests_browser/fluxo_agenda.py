"""Teste optativo da agenda, sem dados reais de pacientes."""

import os
from datetime import timedelta

from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from apps.clinica.factories import AdminFactory, PacienteEquipeFactory
from apps.clinica.models import Agendamento, ResultadoAgendamento


def entrar(page, base, conta):
    page.goto(f"{base}/entrar/")
    page.get_by_label("Usuário").fill(conta.username)
    page.get_by_label("Senha").fill("senha-de-teste-12chars")
    page.get_by_role("button", name="Entrar").click()
    page.get_by_role("link", name="Abrir agenda de atendimentos").click()


def test_marcar_consultar_e_cancelar_no_navegador(live_server, settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory(username="admin-agenda")
    vinculo = PacienteEquipeFactory(paciente__nome_civil="Paciente Fictício da Agenda")
    dia = (timezone.localdate() + timedelta(days=1)).isoformat()
    prontuario = vinculo.paciente.numero_prontuario

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            entrar(page, live_server.url, admin)
            page.get_by_label("Data da agenda").fill(dia)
            page.get_by_role("button", name="Consultar dia").click()
            page.get_by_label("Paciente fictício").select_option(str(vinculo.paciente_id))
            page.get_by_label("Profissional:", exact=True).select_option(
                str(vinculo.profissional_id)
            )
            page.get_by_label("Início:", exact=True).fill("09:00")
            page.get_by_label("Fim:", exact=True).fill("09:30")
            page.get_by_role("button", name="Marcar atendimento").click()
            expect(page.get_by_role("status")).to_have_text("Atendimento marcado.")
            expect(page.get_by_role("article")).to_contain_text(prontuario)

            leitura = browser.new_page()
            leitura.set_default_timeout(6000)
            entrar(leitura, live_server.url, vinculo.profissional)
            leitura.get_by_label("Data da agenda").fill(dia)
            leitura.get_by_role("button", name="Consultar dia").click()
            expect(leitura.get_by_role("article")).to_contain_text("09:00–09:30")
            expect(leitura.get_by_role("button", name="Marcar atendimento")).to_have_count(0)

            page.get_by_role("button", name=f"Cancelar horário das 09:00 de {prontuario}").click()
            expect(page.get_by_role("status")).to_have_text("Atendimento cancelado.")
            leitura.reload()
            expect(leitura.get_by_role("article")).to_contain_text("Cancelado")
        finally:
            browser.close()


def test_filtro_admin_e_navegacao_por_dia_no_celular(live_server, settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory(username="admin-filtro")
    equipe = PacienteEquipeFactory(paciente__nome_civil="Primeiro paciente fictício")
    outra = PacienteEquipeFactory(paciente__nome_civil="Segundo paciente fictício")
    dia = timezone.localdate() + timedelta(days=1)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            entrar(page, live_server.url, admin)
            page.get_by_label("Data da agenda").fill(dia.isoformat())
            page.get_by_role("button", name="Consultar dia").click()

            for vinculo in [equipe, outra]:
                page.get_by_label("Paciente fictício").select_option(str(vinculo.paciente_id))
                page.get_by_label("Profissional:", exact=True).select_option(
                    str(vinculo.profissional_id)
                )
                page.get_by_label("Início:", exact=True).fill("09:00")
                page.get_by_label("Fim:", exact=True).fill("09:30")
                page.get_by_role("button", name="Marcar atendimento").click()
                expect(page.get_by_role("status")).to_have_text("Atendimento marcado.")

            expect(page.get_by_role("article")).to_have_count(2)
            resumo = page.get_by_role("region", name="Resumo do dia")
            expect(resumo.locator("dl > div").first).to_have_text("Marcado2")
            seletor = page.get_by_label("Filtrar por profissional")
            seletor.select_option(str(outra.profissional_id))
            page.get_by_role("button", name="Consultar dia").click()
            expect(page.get_by_role("article")).to_have_count(1)
            expect(page.get_by_role("article")).to_contain_text(outra.paciente.numero_prontuario)
            expect(resumo.locator("dl > div").first).to_have_text("Marcado1")
            situacao = page.get_by_label("Filtrar por situação")
            situacao.select_option("falta")
            page.get_by_role("button", name="Consultar dia").click()
            expect(page.get_by_role("article")).to_have_count(0)
            expect(resumo.locator("dl > div").first).to_have_text("Marcado1")
            situacao.select_option("marcado")
            page.get_by_role("button", name="Consultar dia").click()
            expect(page.get_by_role("article")).to_have_count(1)

            page.get_by_role("link", name="Próximo dia").click()
            expect(situacao).to_have_value("marcado")
            expect(resumo.locator("dl > div").first).to_have_text("Marcado0")
            expect(page.get_by_label("Data da agenda")).to_have_value(
                (dia + timedelta(days=1)).isoformat()
            )
            expect(seletor).to_have_value(str(outra.profissional_id))
            expect(page.get_by_role("article")).to_have_count(0)
            page.get_by_role("link", name="Dia anterior").click()
            expect(page.get_by_role("article")).to_contain_text(outra.paciente.numero_prontuario)
            page.get_by_role("link", name="Hoje", exact=True).click()
            expect(page.get_by_label("Data da agenda")).to_have_value(
                timezone.localdate().isoformat()
            )
            expect(seletor).to_have_value(str(outra.profissional_id))
        finally:
            browser.close()


def test_remarcar_sem_perder_horario_em_conflito(live_server, settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory(username="admin-remarcar")
    equipe = PacienteEquipeFactory(paciente__nome_civil="Paciente fictício que será remarcado")
    outra = PacienteEquipeFactory(profissional=equipe.profissional)
    dia = timezone.localdate() + timedelta(days=1)
    prontuario = equipe.paciente.numero_prontuario

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            contexto = browser.new_context(viewport={"width": 390, "height": 844})
            page = contexto.new_page()
            page.set_default_timeout(6000)
            entrar(page, live_server.url, admin)
            page.get_by_label("Data da agenda").fill(dia.isoformat())
            page.get_by_role("button", name="Consultar dia").click()
            for vinculo, inicio, fim in [(equipe, "09:00", "09:30"), (outra, "10:00", "10:30")]:
                page.get_by_label("Paciente fictício").select_option(str(vinculo.paciente_id))
                page.get_by_label("Profissional:", exact=True).select_option(
                    str(vinculo.profissional_id)
                )
                page.get_by_label("Início:", exact=True).fill(inicio)
                page.get_by_label("Fim:", exact=True).fill(fim)
                page.get_by_role("button", name="Marcar atendimento").click()
                expect(page.get_by_role("status")).to_have_text("Atendimento marcado.")

            aba_antiga = contexto.new_page()
            aba_antiga.set_default_timeout(6000)
            aba_antiga.goto(page.url)
            cancelar_antigo = aba_antiga.get_by_role(
                "button", name=f"Cancelar horário das 09:00 de {prontuario}"
            )
            expect(cancelar_antigo).to_be_visible()
            page.get_by_role("link", name=f"Remarcar horário das 09:00 de {prontuario}").click()
            page.get_by_label("Início:", exact=True).fill("10:00")
            page.get_by_label("Fim:", exact=True).fill("10:30")
            page.get_by_role("button", name="Confirmar remarcação").click()
            expect(page.get_by_text("horário reservado", exact=False)).to_be_visible()
            expect(page.get_by_text("09:00–09:30", exact=False)).to_be_visible()

            page.get_by_label("Início:", exact=True).fill("10:30")
            page.get_by_label("Fim:", exact=True).fill("11:00")
            page.get_by_role("button", name="Confirmar remarcação").click()
            expect(page.get_by_role("status")).to_have_text("Atendimento remarcado.")
            page.get_by_role("link", name=f"Remarcar horário das 10:30 de {prontuario}").click()
            expect(page.get_by_role("article")).to_contain_text("09:00–09:30")
            expect(page.get_by_role("article")).to_contain_text("10:30–11:00")
            cancelar_antigo.click()
            expect(aba_antiga.get_by_role("status")).to_contain_text("Confira o horário atual")
            expect(aba_antiga.get_by_role("article").filter(has_text=prontuario)).to_contain_text(
                "10:30–11:00 · Marcado"
            )

        finally:
            browser.close()


def test_registrar_e_corrigir_presenca_no_navegador(live_server, settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory(username="admin-presenca")
    vinculo = PacienteEquipeFactory()
    fim = timezone.now() - timedelta(days=1)
    inicio = fim - timedelta(minutes=30)
    item = Agendamento.objects.create(
        paciente=vinculo.paciente,
        profissional=vinculo.profissional,
        inicio=inicio,
        fim=fim,
        criado_por=admin,
    )
    dia = timezone.localdate(inicio).isoformat()
    numero = vinculo.paciente.numero_prontuario
    link = f"Presença ou falta das {timezone.localtime(item.inicio):%H:%M} de {numero}"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            entrar(page, live_server.url, admin)
            page.get_by_label("Data da agenda").fill(dia)
            page.get_by_role("button", name="Consultar dia").click()
            expect(page.get_by_role("article")).to_contain_text("Sem resultado")
            page.get_by_role("link", name=link).click()
            page.get_by_label("Resultado do atendimento").select_option("falta")
            page.get_by_role("button", name="Salvar resultado").click()
            expect(page.get_by_role("status")).to_have_text("Resultado do atendimento salvo.")
            page.get_by_role("link", name=link).click()
            expect(page.get_by_role("article")).to_contain_text("Sem resultado → Falta")
            page.get_by_label("Resultado do atendimento").select_option("presenca")
            page.get_by_role("button", name="Salvar resultado").click()
            page.get_by_role("link", name=link).click()
            expect(page.get_by_role("heading", name="Resultado atual: Presença")).to_be_visible()
            expect(page.get_by_role("article").first).to_contain_text("Falta → Presença")
        finally:
            browser.close()


def test_admin_consulta_quatro_faltas_seguidas_no_navegador(live_server, settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory(username="admin-faltas")
    vinculo = PacienteEquipeFactory()
    agora = timezone.now()
    for dias in range(1, 5):
        fim = agora - timedelta(days=dias)
        Agendamento.objects.create(
            paciente=vinculo.paciente,
            profissional=vinculo.profissional,
            criado_por=admin,
            inicio=fim - timedelta(minutes=30),
            fim=fim,
            resultado=ResultadoAgendamento.FALTA,
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("PRONTUARIO_CHROMIUM_EXECUTAVEL")
        )
        try:
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(6000)
            entrar(page, live_server.url, admin)
            page.get_by_role("link", name="Faltas para revisão").click()
            expect(page.get_by_role("heading", name="Faltas para revisão")).to_be_visible()
            expect(page.get_by_role("article")).to_contain_text(vinculo.paciente.numero_prontuario)
            expect(page.get_by_role("article")).to_contain_text("Última falta confirmada")
            page.get_by_role("link", name="Voltar à agenda").click()
            expect(page.get_by_role("heading", name="Agenda de atendimentos")).to_be_visible()
        finally:
            browser.close()
