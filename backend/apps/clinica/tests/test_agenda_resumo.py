from datetime import UTC, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.clinica.factories import AdminFactory, PacienteEquipeFactory
from apps.clinica.models import Agendamento, ResultadoAgendamento

pytestmark = pytest.mark.django_db


@pytest.fixture
def dia_testado(settings, monkeypatch):
    settings.DEBUG = True
    settings.WEB_CONSULTA_HABILITADA = True
    settings.AGENDA_TESTE_HABILITADA = True
    # Meio-dia no fuso da instalação (America/Cuiaba).
    agora = datetime(2026, 12, 8, 16, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: agora)
    return agora, timezone.localdate(agora)


def _horario(admin, vinculo, fim, *, resultado=ResultadoAgendamento.PENDENTE, cancelado=False):
    return Agendamento.objects.create(
        paciente=vinculo.paciente,
        profissional=vinculo.profissional,
        inicio=fim - timedelta(minutes=30),
        fim=fim,
        criado_por=admin,
        resultado=resultado,
        cancelado_em=timezone.now() if cancelado else None,
        cancelado_por=admin if cancelado else None,
    )


def _consultar(client, dia, **filtros):
    return client.get(reverse("web-agenda"), {"dia": dia.isoformat(), **filtros})


def test_resumo_distingue_falta_de_pendente_e_preserva_totais_ao_filtrar(client, dia_testado):
    agora, dia = dia_testado
    admin = AdminFactory()
    equipe = PacienteEquipeFactory()
    outra = PacienteEquipeFactory()
    sem_resultado = _horario(admin, equipe, agora)
    _horario(admin, equipe, agora + timedelta(hours=1))
    _horario(admin, equipe, agora - timedelta(hours=1), resultado=ResultadoAgendamento.PRESENCA)
    _horario(admin, equipe, agora - timedelta(hours=2), resultado=ResultadoAgendamento.FALTA)
    _horario(admin, equipe, agora - timedelta(hours=3), cancelado=True)
    _horario(admin, outra, agora - timedelta(hours=1), resultado=ResultadoAgendamento.FALTA)
    # 22h no dia selecionado, embora a data UTC já seja a do dia seguinte.
    _horario(admin, equipe, agora + timedelta(hours=10, minutes=30))
    _horario(admin, equipe, agora + timedelta(days=1))
    client.force_login(admin)

    pagina = _consultar(client, dia)
    assert pagina.status_code == 200
    assert dict(pagina.context["resumo"]) == {
        "Marcado": 2,
        "Sem resultado": 1,
        "Presença": 1,
        "Falta": 2,
        "Cancelado": 1,
    }

    filtros = {"filtro_profissional": equipe.profissional_id, "situacao": "sem-resultado"}
    filtrada = _consultar(client, dia, **filtros)
    assert dict(filtrada.context["resumo"]) == {
        **dict(pagina.context["resumo"]),
        "Falta": 1,
    }
    assert [(item.pk, status.value) for item, status in filtrada.context["horarios"]] == [
        (sem_resultado.pk, "sem-resultado")
    ]
    proximo = dia + timedelta(days=1)
    assert filtrada.context["navegacao"]["proximo"] == reverse(
        "web-agenda", query={"dia": proximo.isoformat(), **filtros}
    )
    assert pagina["Cache-Control"].find("no-store") >= 0
    assert Agendamento.objects.get(pk=sem_resultado.pk).resultado == ResultadoAgendamento.PENDENTE


def test_contagem_do_profissional_nao_revela_outro_profissional_ou_vinculo_inativo(
    client, dia_testado
):
    agora, dia = dia_testado
    admin = AdminFactory()
    equipe = PacienteEquipeFactory()
    outro = PacienteEquipeFactory(paciente=equipe.paciente)
    inativo = PacienteEquipeFactory(profissional=equipe.profissional, ativo=False)
    _horario(admin, equipe, agora, resultado=ResultadoAgendamento.PRESENCA)
    _horario(admin, outro, agora - timedelta(hours=1), resultado=ResultadoAgendamento.FALTA)
    _horario(admin, inativo, agora - timedelta(hours=2), resultado=ResultadoAgendamento.FALTA)
    client.force_login(equipe.profissional)

    pagina = _consultar(client, dia, filtro_profissional=outro.profissional_id, situacao="falta")
    assert pagina.status_code == 200
    assert dict(pagina.context["resumo"]) == {
        "Marcado": 0,
        "Sem resultado": 0,
        "Presença": 1,
        "Falta": 0,
        "Cancelado": 0,
    }
    assert pagina.context["horarios"] == []
    assert "Nenhum atendimento nesta situação" in pagina.content.decode()

    invalida = _consultar(client, dia, situacao="inexistente")
    assert invalida.status_code == 400
    assert invalida.context["resumo"] == []
    assert invalida.context["horarios"] == []
