"""Sinalização administrativa da agenda de testes, sem ação sobre o prontuário."""

from django.core.paginator import Paginator
from django.db.models import OuterRef, Subquery
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .agenda import _autorizar
from .models import Agendamento, Paciente, ResultadoAgendamento, StatusPaciente

FALTAS_PARA_REVISAO = 4


def _pacientes_para_revisar(agora):
    # Não filtre por falta aqui: presença e ausência de resultado interrompem a sequência.
    ultimos = Agendamento.objects.filter(
        paciente_id=OuterRef("pk"), cancelado_em__isnull=True, fim__lte=agora
    ).order_by("-inicio", "-pk")
    resultados = {
        f"resultado_{i}": Subquery(ultimos.values("resultado")[i : i + 1])
        for i in range(FALTAS_PARA_REVISAO)
    }
    return (
        Paciente.objects.filter(status=StatusPaciente.ATIVO)
        .only("numero_prontuario")
        .alias(**resultados)
        .filter(**dict.fromkeys(resultados, ResultadoAgendamento.FALTA))
        .annotate(ultima_falta=Subquery(ultimos.values("inicio")[:1]))
        .order_by("-ultima_falta", "numero_prontuario")
    )


@never_cache
@require_GET
def consultar_faltas(request):
    if bloqueio := _autorizar(request, admin=True):
        return bloqueio

    pagina = Paginator(_pacientes_para_revisar(timezone.now()), 25).get_page(
        request.GET.get("pagina")
    )
    return render(
        request,
        "clinica/agenda-faltas.html",
        {"pagina": pagina, "limite_faltas": FALTAS_PARA_REVISAO},
    )
