from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.clinica.agenda import _remarcar, marcar
from apps.clinica.factories import AdminFactory, PacienteEquipeFactory
from apps.clinica.models import Agendamento, RemarcacaoAgendamento, StatusPaciente


@pytest.fixture
def cenario(settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    equipe = PacienteEquipeFactory()
    dia = timezone.localdate() + timedelta(days=1)
    return AdminFactory(), equipe, dia


def url_agenda(dia):
    return reverse("web-agenda", query={"dia": dia.isoformat()})


def payload(vinculo, inicio="09:00", fim="09:30"):
    return {
        "paciente": vinculo.paciente_id,
        "profissional": vinculo.profissional_id,
        "inicio": inicio,
        "fim": fim,
    }


@pytest.mark.django_db
def test_marca_consulta_e_cancela_sem_apagar(client, cenario):
    admin, equipe, dia = cenario
    client.force_login(admin)
    assert b"Abrir agenda de atendimentos" in client.get(reverse("web-inicio")).content

    url = url_agenda(dia)
    resposta = client.post(url, payload(equipe), follow=True)
    assert resposta.redirect_chain == [(url, 302)]
    assert "Atendimento marcado." in resposta.content.decode()
    assert "no-store" in resposta["Cache-Control"]
    item = Agendamento.objects.get()
    assert item.criado_por == admin
    assert timezone.localtime(item.inicio).time() == time(9)
    assert item.paciente.numero_prontuario in resposta.content.decode()
    assert not client.get(url_agenda(dia + timedelta(days=1))).context["agendamentos"].exists()
    cancelar = reverse("web-agenda-cancelar", args=[item.pk])
    assert client.get(cancelar).status_code == 405
    dados_cancelamento = {"versao": item.atualizado_em.isoformat()}
    assert client.post(cancelar, dados_cancelamento, follow=True).redirect_chain == [(url, 302)]
    item.refresh_from_db()
    assert item.cancelado_por == admin
    assert "Cancelado" in client.get(url).content.decode()

    segundo_admin = AdminFactory()
    client.force_login(segundo_admin)
    cancelado_em = item.cancelado_em
    client.post(cancelar, dados_cancelamento)
    item.refresh_from_db()
    assert (item.cancelado_por, item.cancelado_em) == (admin, cancelado_em)

    # O intervalo liberado pode ser reservado de novo, sem apagar o anterior.
    assert client.post(url, payload(equipe)).status_code == 302
    assert Agendamento.objects.count() == 2


@pytest.mark.django_db
def test_intervalos_conflitam_so_para_mesmo_paciente_ou_profissional(client, cenario):
    admin, equipe, dia = cenario
    client.force_login(admin)
    mesmo_paciente = PacienteEquipeFactory(paciente=equipe.paciente)
    mesmo_profissional = PacienteEquipeFactory(profissional=equipe.profissional)
    outro = PacienteEquipeFactory()
    url = url_agenda(dia)
    assert client.post(url, payload(equipe)).status_code == 302
    for vinculo in (mesmo_paciente, mesmo_profissional):
        resposta = client.post(url, payload(vinculo, inicio="09:15", fim="09:45"))
        assert resposta.status_code == 400
        assert "horário reservado" in resposta.content.decode()
    assert client.post(url, payload(outro, inicio="09:15", fim="09:45")).status_code == 302
    assert client.post(url, payload(equipe, inicio="09:30", fim="10:00")).status_code == 302
    assert Agendamento.objects.count() == 3


@pytest.mark.django_db
def test_nao_marca_para_vinculo_inativo_ou_horario_invalido(client, cenario):
    admin, equipe, dia = cenario
    client.force_login(admin)
    url = url_agenda(dia)
    assert client.post(url, payload(equipe, fim="08:59")).status_code == 400
    assert client.post(url, payload(equipe, fim="09:00")).status_code == 400
    assert client.post(url_agenda(dia - timedelta(days=2)), payload(equipe)).status_code == 400
    assert client.post(reverse("web-agenda"), payload(equipe)).status_code == 400
    assert client.get(reverse("web-agenda"), {"dia": "inválido"}).status_code == 400
    equipe.ativo = False
    equipe.save(update_fields=["ativo"])
    resposta = client.post(url, payload(equipe))
    assert resposta.status_code == 400
    assert "profissional da equipe" in resposta.content.decode()
    equipe.ativo = True
    equipe.save(update_fields=["ativo"])
    equipe.paciente.status = StatusPaciente.PAUSADO
    equipe.paciente.save(update_fields=["status"])
    assert client.post(url, payload(equipe)).status_code == 400
    assert not Agendamento.objects.exists()


@pytest.mark.django_db
def test_profissional_consulta_apenas_proprios_horarios_com_vinculo_ativo(client, cenario):
    admin, equipe, dia = cenario
    outro = PacienteEquipeFactory()
    PacienteEquipeFactory(profissional=equipe.profissional, paciente=outro.paciente)
    url = url_agenda(dia)
    client.force_login(admin)
    assert client.post(url, payload(equipe)).status_code == 302
    assert client.post(url, payload(outro)).status_code == 302
    cancelar = reverse(
        "web-agenda-cancelar", args=[Agendamento.objects.get(paciente=equipe.paciente).pk]
    )

    client.force_login(equipe.profissional)
    pagina = client.get(url)
    assert pagina.status_code == 200
    assert equipe.paciente.numero_prontuario in pagina.content.decode()
    assert outro.paciente.numero_prontuario not in pagina.content.decode()
    assert "Marcar atendimento" not in pagina.content.decode()
    assert client.post(url, payload(equipe)).status_code == 403
    assert client.post(cancelar).status_code == 403

    equipe.ativo = False
    equipe.save(update_fields=["ativo"])
    assert equipe.paciente.numero_prontuario not in client.get(url).content.decode()


@pytest.mark.django_db
def test_ti_anonimo_ambiente_nao_dev_e_csrf(client, settings, cenario):
    admin, equipe, dia = cenario
    url = url_agenda(dia)
    assert client.get(url).url.startswith(reverse("web-entrar") + "?")
    ti = get_user_model().objects.create_superuser("ti-teste")
    client.force_login(ti)
    assert client.get(url).status_code == 403
    assert client.post(url, payload(equipe)).status_code == 403
    restrito = Client(enforce_csrf_checks=True)
    restrito.force_login(admin)
    assert restrito.post(url, payload(equipe)).status_code == 403
    settings.DEBUG = False
    client.force_login(admin)
    assert client.get(url).status_code == 404
    assert client.post(url, payload(equipe)).status_code == 404
    assert b"Abrir agenda de atendimentos" not in client.get(reverse("web-inicio")).content


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("compartilhado", ["paciente", "profissional"])
def test_marcacoes_simultaneas_nao_duplicam_horario(cenario, compartilhado):
    if connection.vendor != "postgresql":
        pytest.skip("Bloqueio de linha verificado em PostgreSQL")
    admin, equipe, dia = cenario
    outra = PacienteEquipeFactory(**{compartilhado: getattr(equipe, compartilhado)})
    inicio = timezone.make_aware(datetime.combine(dia, time(9)))
    barreira = Barrier(2)

    def tentar(vinculo):
        try:
            barreira.wait(timeout=10)
            marcar(
                paciente=vinculo.paciente,
                profissional=vinculo.profissional,
                inicio=inicio,
                fim=inicio + timedelta(minutes=30),
                criado_por=admin,
            )
            return "gravou"
        except ValidationError as erro:
            assert "horário reservado" in erro.messages[0]
            return "conflito"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(tentar, [equipe, outra])) == ["conflito", "gravou"]
    assert Agendamento.objects.count() == 1


def url_filtrada(dia, vinculo):
    return reverse(
        "web-agenda",
        query={"dia": dia.isoformat(), "filtro_profissional": vinculo.profissional_id},
    )


@pytest.mark.django_db
def test_filtro_admin_preserva_profissional_na_navegacao_e_no_cancelamento(client, cenario):
    admin, equipe, dia = cenario
    outra_equipe = PacienteEquipeFactory()
    client.force_login(admin)
    url = url_filtrada(dia, equipe)
    assert client.post(url, payload(equipe)).url == url
    # Se foi selecionado outro profissional ao marcar, o novo agendamento aparece.
    assert client.post(url, payload(outra_equipe)).url == url_filtrada(dia, outra_equipe)

    pagina = client.get(url)
    assert list(pagina.context["agendamentos"].values_list("paciente_id", flat=True)) == [
        equipe.paciente_id
    ]
    assert pagina.context["form"].initial["profissional"] == equipe.profissional_id
    navegacao = pagina.context["navegacao"]
    assert navegacao["anterior"] == url_filtrada(dia - timedelta(days=1), equipe)
    assert navegacao["hoje"] == url_filtrada(timezone.localdate(), equipe)
    assert navegacao["proximo"] == url_filtrada(dia + timedelta(days=1), equipe)

    item = Agendamento.objects.get(paciente=equipe.paciente)
    cancelar = reverse(
        "web-agenda-cancelar",
        args=[item.pk],
        query={"filtro_profissional": equipe.profissional_id},
    )
    assert client.post(cancelar, {"versao": item.atualizado_em.isoformat()}).url == url
    item.refresh_from_db()
    assert item.cancelado_por == admin


@pytest.mark.django_db
def test_filtro_e_apenas_admin_e_datas_limite_nao_geram_links_invalidos(client, cenario):
    admin, equipe, dia = cenario
    outra_equipe = PacienteEquipeFactory()
    client.force_login(admin)
    assert client.post(url_agenda(dia), payload(equipe)).status_code == 302
    assert client.post(url_agenda(dia), payload(outra_equipe)).status_code == 302
    invalido = reverse(
        "web-agenda", query={"dia": dia.isoformat(), "filtro_profissional": admin.pk}
    )
    assert client.get(invalido).status_code == 400
    assert (
        client.get(reverse("web-agenda", query={"dia": "2000-01-01"})).context["navegacao"][
            "anterior"
        ]
        is None
    )
    assert (
        client.get(reverse("web-agenda", query={"dia": "2099-12-31"})).context["navegacao"][
            "proximo"
        ]
        is None
    )

    client.force_login(equipe.profissional)
    pagina = client.get(url_filtrada(dia, outra_equipe))
    assert pagina.status_code == 200
    assert "filtro_profissional" not in pagina.context["filtros"].fields
    assert list(pagina.context["agendamentos"].values_list("paciente_id", flat=True)) == [
        equipe.paciente_id
    ]


@pytest.mark.django_db
def test_remarcacao_em_conflito_mantem_reserva_e_sucesso_preserva_historico(client, cenario):
    admin, equipe, dia = cenario
    outra = PacienteEquipeFactory(profissional=equipe.profissional)
    novo_dia = dia + timedelta(days=1)
    autor_remarcacao = AdminFactory()
    client.force_login(admin)
    assert client.post(url_agenda(dia), payload(equipe)).status_code == 302
    assert client.post(url_agenda(novo_dia), payload(outra)).status_code == 302
    item = Agendamento.objects.get(paciente=equipe.paciente)
    data_antiga = (item.inicio, item.fim)
    url = reverse(
        "web-agenda-remarcar",
        args=[item.pk],
        query={"filtro_profissional": equipe.profissional_id},
    )
    client.force_login(autor_remarcacao)
    versao = client.get(url).context["form"].initial["versao"]
    novo_horario = {
        "dia": novo_dia.isoformat(),
        "inicio": "09:00",
        "fim": "09:30",
        "versao": versao,
    }

    resposta = client.post(url, novo_horario)
    assert resposta.status_code == 400
    assert "horário reservado" in resposta.content.decode()
    item.refresh_from_db()
    assert (item.inicio, item.fim) == data_antiga
    assert not RemarcacaoAgendamento.objects.exists()

    novo_horario.update(inicio="09:30", fim="10:00")
    resposta = client.post(url, novo_horario)
    assert resposta.url == url_filtrada(novo_dia, equipe)
    item.refresh_from_db()
    assert item.criado_por == admin and item.cancelado_em is None
    assert (timezone.localdate(item.inicio), timezone.localtime(item.inicio).time()) == (
        novo_dia,
        time(9, 30),
    )
    mudanca = RemarcacaoAgendamento.objects.get(agendamento=item)
    assert (mudanca.inicio_anterior, mudanca.fim_anterior) == data_antiga
    assert (mudanca.novo_inicio, mudanca.novo_fim) == (item.inicio, item.fim)
    assert mudanca.autor == autor_remarcacao
    assert Agendamento.objects.count() == 2
    assert autor_remarcacao.get_full_name() in client.get(url).content.decode()

    # Uma segunda aba com a versão antiga não sobrescreve a remarcação.
    resposta = client.post(url, {**novo_horario, "inicio": "10:00", "fim": "10:30"})
    assert resposta.status_code == 409
    assert RemarcacaoAgendamento.objects.count() == 1
    item.refresh_from_db()
    assert item.inicio == mudanca.novo_inicio

    client.force_login(equipe.profissional)
    assert client.get(url).status_code == 403
    assert client.post(url, novo_horario).status_code == 403
    assert not client.get(url_agenda(dia)).context["agendamentos"].exists()
    assert client.get(url_agenda(novo_dia)).context["agendamentos"].filter(pk=item.pk).exists()


@pytest.mark.django_db
def test_cancelado_e_vinculo_inativo_nao_podem_ser_remarcados(client, cenario):
    admin, equipe, dia = cenario
    client.force_login(admin)
    client.post(url_agenda(dia), payload(equipe))
    item = Agendamento.objects.get()
    url = reverse("web-agenda-remarcar", args=[item.pk])
    dados = {
        "dia": dia.isoformat(),
        "inicio": "10:00",
        "fim": "10:30",
        "versao": item.atualizado_em.isoformat(),
    }
    equipe.ativo = False
    equipe.save(update_fields=["ativo"])
    assert client.post(url, dados).status_code == 400
    client.post(reverse("web-agenda-cancelar", args=[item.pk]), {"versao": dados["versao"]})
    assert client.post(url, dados).status_code == 409
    assert client.get(url).context["form"] is None
    assert not RemarcacaoAgendamento.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_marcacao_e_remarcacao_simultaneas_disputam_o_mesmo_horario(cenario):
    if connection.vendor != "postgresql":
        pytest.skip("Bloqueio de linha verificado em PostgreSQL")
    admin, equipe, dia = cenario
    outra = PacienteEquipeFactory(profissional=equipe.profissional)
    inicio = timezone.make_aware(datetime.combine(dia, time(9)))
    novo_inicio = inicio + timedelta(hours=1)
    novo_fim = novo_inicio + timedelta(minutes=30)
    item = marcar(
        paciente=equipe.paciente,
        profissional=equipe.profissional,
        inicio=inicio,
        fim=inicio + timedelta(minutes=30),
        criado_por=admin,
    )
    barreira = Barrier(2)

    def executar(mover):
        try:
            barreira.wait(timeout=10)
            if mover:
                _remarcar(
                    item=item,
                    inicio=novo_inicio,
                    fim=novo_fim,
                    versao=item.atualizado_em,
                    autor=admin,
                )
                return "remarcou"
            marcar(
                paciente=outra.paciente,
                profissional=equipe.profissional,
                inicio=novo_inicio,
                fim=novo_fim,
                criado_por=admin,
            )
            return "marcou"
        except ValidationError as erro:
            assert "horário reservado" in erro.messages[0]
            return "conflito"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        mudanca, marcacao = list(pool.map(executar, [True, False]))
    assert (mudanca, marcacao) in {("remarcou", "conflito"), ("conflito", "marcou")}
    assert (
        Agendamento.objects.filter(inicio=novo_inicio, profissional=equipe.profissional).count()
        == 1
    )
    item.refresh_from_db()
    assert item.inicio == (novo_inicio if mudanca == "remarcou" else inicio)
    assert RemarcacaoAgendamento.objects.count() == int(mudanca == "remarcou")


@pytest.mark.django_db
def test_cancelamento_em_pagina_antiga_nao_cancela_horario_remarcado(client, cenario):
    admin, equipe, dia = cenario
    client.force_login(admin)
    assert client.post(url_agenda(dia), payload(equipe)).status_code == 302
    item = Agendamento.objects.get(paciente=equipe.paciente)
    primeiro_horario = item.atualizado_em.isoformat()
    cancelar = reverse("web-agenda-cancelar", args=[item.pk])

    assert client.post(cancelar, {}).status_code == 400
    assert client.post(cancelar, {"versao": "inválida"}).status_code == 400
    assert (
        client.post(
            reverse("web-agenda-remarcar", args=[item.pk]),
            {"dia": dia.isoformat(), "inicio": "10:00", "fim": "10:30", "versao": primeiro_horario},
        ).status_code
        == 302
    )

    resposta = client.post(cancelar, {"versao": primeiro_horario}, follow=True)
    assert "Confira o horário atual antes de cancelar." in resposta.content.decode()
    item.refresh_from_db()
    assert item.cancelado_em is None
    assert timezone.localtime(item.inicio).time() == time(10)

    assert client.post(cancelar, {"versao": item.atualizado_em.isoformat()}).status_code == 302
    item.refresh_from_db()
    assert item.cancelado_por == admin
