from datetime import timedelta

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.clinica.factories import AdminFactory, PacienteEquipeFactory
from apps.clinica.models import (
    Agendamento,
    RegistroComparecimento,
    ResultadoAgendamento,
    TipoUsuario,
    Usuario,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def horario(settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    admin = AdminFactory()
    equipe = PacienteEquipeFactory()
    fim = timezone.now() - timedelta(days=1)
    return Agendamento.objects.create(
        paciente=equipe.paciente,
        profissional=equipe.profissional,
        criado_por=admin,
        inicio=fim - timedelta(minutes=30),
        fim=fim,
    )


def _url(horario):
    return reverse("web-agenda-resultado", args=[horario.pk])


def _post(client, horario, resultado):
    return client.post(
        _url(horario), {"resultado": resultado, "versao": horario.atualizado_em.isoformat()}
    )


def test_registra_e_corrige_resultado_com_historico(client, horario):
    admin = horario.criado_por
    client.force_login(admin)
    url_dia = reverse("web-agenda", query={"dia": timezone.localdate(horario.inicio).isoformat()})
    pagina = client.get(_url(horario))
    assert pagina.status_code == 200
    assert "no-store" in pagina["Cache-Control"]
    assert "Sem resultado" in client.get(url_dia).content.decode()
    assert not RegistroComparecimento.objects.exists()
    assert _post(client, horario, ResultadoAgendamento.PENDENTE).status_code == 400
    assert not RegistroComparecimento.objects.exists()

    assert _post(client, horario, ResultadoAgendamento.FALTA).url == url_dia
    obsoleto = _post(client, horario, ResultadoAgendamento.PRESENCA)
    assert obsoleto.status_code == 409
    horario.refresh_from_db()
    assert horario.resultado == ResultadoAgendamento.FALTA

    outro_admin = AdminFactory()
    client.force_login(outro_admin)
    assert _post(client, horario, ResultadoAgendamento.PRESENCA).status_code == 302
    horario.refresh_from_db()
    assert horario.resultado == ResultadoAgendamento.PRESENCA
    assert horario.criado_por == admin
    assert list(
        horario.resultados_registrados.order_by("registrado_em").values_list(
            "anterior", "novo", "autor_id"
        )
    ) == [
        (ResultadoAgendamento.PENDENTE, ResultadoAgendamento.FALTA, admin.pk),
        (ResultadoAgendamento.FALTA, ResultadoAgendamento.PRESENCA, outro_admin.pk),
    ]
    assert _post(client, horario, ResultadoAgendamento.PENDENTE).status_code == 302
    horario.refresh_from_db()
    assert horario.resultado == ResultadoAgendamento.PENDENTE
    assert horario.resultados_registrados.count() == 3


def test_resultado_nao_e_disponivel_antes_do_fim_ou_se_cancelado(client, horario):
    client.force_login(horario.criado_por)
    horario.fim = timezone.now() + timedelta(minutes=10)
    horario.save(update_fields=["fim", "atualizado_em"])
    assert _post(client, horario, ResultadoAgendamento.FALTA).status_code == 409
    assert client.get(_url(horario)).context["form"] is None
    horario.fim = timezone.now() - timedelta(minutes=10)
    horario.cancelado_em = timezone.now()
    horario.cancelado_por = horario.criado_por
    horario.save(update_fields=["fim", "cancelado_em", "cancelado_por", "atualizado_em"])
    assert _post(client, horario, ResultadoAgendamento.PRESENCA).status_code == 409
    assert not RegistroComparecimento.objects.exists()


def test_resultado_confirmado_nao_e_apagado_por_cancelamento(client, horario):
    client.force_login(horario.criado_por)
    assert _post(client, horario, ResultadoAgendamento.PRESENCA).status_code == 302
    horario.refresh_from_db()
    r = client.post(
        reverse("web-agenda-cancelar", args=[horario.pk]),
        {"versao": horario.atualizado_em.isoformat()},
        follow=True,
    )
    assert "não pode ser cancelado" in r.content.decode()
    horario.refresh_from_db()
    assert horario.cancelado_em is None
    assert horario.resultado == ResultadoAgendamento.PRESENCA
    assert horario.resultados_registrados.count() == 1


def test_perfil_clinico_so_le_resultado_proprio_ti_sem_acesso_e_producao_bloqueada(
    client, horario, settings
):
    client.force_login(horario.criado_por)
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(horario.criado_por)
    assert _post(csrf, horario, ResultadoAgendamento.FALTA).status_code == 403
    assert _post(client, horario, ResultadoAgendamento.FALTA).status_code == 302
    client.force_login(horario.profissional)
    url_dia = reverse("web-agenda", query={"dia": timezone.localdate(horario.inicio).isoformat()})
    pagina = client.get(url_dia)
    ((horario, _),) = pagina.context["horarios"]
    assert horario.resultado == ResultadoAgendamento.FALTA
    assert "Presença ou falta" not in pagina.content.decode()
    assert client.get(_url(horario)).status_code == 403
    assert _post(client, horario, ResultadoAgendamento.PRESENCA).status_code == 403
    ti = Usuario.objects.create_user(username="ti-presenca", tipo=TipoUsuario.TI)
    client.force_login(ti)
    assert client.get(_url(horario)).status_code == 403
    settings.DEBUG = False
    client.force_login(horario.criado_por)
    assert client.get(_url(horario)).status_code == 404
