from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.clinica.factories import AdminFactory, FonoFactory, PacienteEquipeFactory
from apps.clinica.models import (
    Agendamento,
    ResultadoAgendamento,
    StatusPaciente,
    TipoUsuario,
    Usuario,
)

pytestmark = pytest.mark.django_db
FALTA = ResultadoAgendamento.FALTA
PRESENCA = ResultadoAgendamento.PRESENCA
PENDENTE = ResultadoAgendamento.PENDENTE


@pytest.fixture
def admin(settings):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    return AdminFactory()


def gravar(admin, resultados, *, status=StatusPaciente.ATIVO, futuro=False):
    equipe = PacienteEquipeFactory(paciente__status=status)
    agora = timezone.now()
    for indice, resultado in enumerate(resultados):
        fim = agora - timedelta(days=len(resultados) - indice)
        cancelado = resultado is None
        Agendamento.objects.create(
            paciente=equipe.paciente,
            profissional=equipe.profissional,
            criado_por=admin,
            inicio=fim - timedelta(minutes=30),
            fim=fim,
            resultado=PENDENTE if cancelado else resultado,
            cancelado_em=fim - timedelta(hours=1) if cancelado else None,
            cancelado_por=admin if cancelado else None,
        )
    if futuro:
        Agendamento.objects.create(
            paciente=equipe.paciente,
            profissional=equipe.profissional,
            criado_por=admin,
            inicio=agora + timedelta(days=1),
            fim=agora + timedelta(days=1, minutes=30),
        )
    return equipe.paciente


def test_sinaliza_as_faltas_confirmadas_sem_alterar_status(client, admin):
    elegivel = gravar(admin, [FALTA] * 4, futuro=True)
    longa = gravar(admin, [FALTA] * 6)
    com_cancelamento = gravar(admin, [FALTA, FALTA, None, FALTA, FALTA])
    tres = gravar(admin, [FALTA] * 3)
    cancelado_nao_conta = gravar(admin, [FALTA, FALTA, FALTA, None])
    intercaladas = gravar(admin, [FALTA, FALTA, PRESENCA, FALTA, FALTA])
    pendente = gravar(admin, [FALTA, FALTA, FALTA, FALTA, PENDENTE])
    encerrado = gravar(admin, [FALTA] * 4, status=StatusPaciente.ENCERRADO)

    url = reverse("web-agenda-faltas")
    client.force_login(admin)
    resposta = client.get(url)
    assert resposta.status_code == 200
    assert "no-store" in resposta["Cache-Control"]
    assert {p.pk for p in resposta.context["pagina"]} == {
        elegivel.pk,
        longa.pk,
        com_cancelamento.pk,
    }
    texto = resposta.content.decode()
    for paciente in (tres, cancelado_nao_conta, intercaladas, pendente, encerrado):
        assert paciente.numero_prontuario not in texto
    elegivel.refresh_from_db()
    assert elegivel.status == StatusPaciente.ATIVO
    assert client.post(url).status_code == 405


def test_revisao_e_exclusiva_da_administracao_em_desenvolvimento(client, admin, settings):
    url = reverse("web-agenda-faltas")
    assert client.get(url).status_code == 302
    fono = FonoFactory()
    PacienteEquipeFactory(profissional=fono)
    client.force_login(fono)
    assert client.get(url).status_code == 403
    assert "Faltas para revisão" not in client.get(reverse("web-agenda")).content.decode()
    ti = Usuario.objects.create_superuser(username="ti-faltas", tipo=TipoUsuario.TI)
    client.force_login(ti)
    assert client.get(url).status_code == 403
    client.force_login(admin)
    assert "Faltas para revisão" in client.get(reverse("web-agenda")).content.decode()
    settings.DEBUG = False
    assert client.get(url).status_code == 404
