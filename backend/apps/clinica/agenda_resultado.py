"""Registro operacional de presença e falta na agenda de testes."""

from django import forms
from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .agenda import _autorizar, _url_do_dia
from .models import Agendamento, RegistroComparecimento, ResultadoAgendamento


class FormComparecimento(forms.Form):
    resultado = forms.ChoiceField(
        label="Resultado do atendimento", choices=ResultadoAgendamento.choices
    )
    versao = forms.DateTimeField(widget=forms.HiddenInput)


class AtendimentoAlterado(Exception):
    pass


def _permite_registro(item):
    return item.cancelado_em is None and item.fim <= timezone.now()


@transaction.atomic
def _gravar(pk, resultado, versao, autor):
    item = get_object_or_404(Agendamento.objects.select_for_update(), pk=pk)
    if item.atualizado_em != versao or not _permite_registro(item):
        raise AtendimentoAlterado
    if resultado == item.resultado:
        raise forms.ValidationError("Escolha um resultado diferente do atual.")
    RegistroComparecimento.objects.create(
        agendamento=item, anterior=item.resultado, novo=resultado, autor=autor
    )
    item.resultado = resultado
    item.save(update_fields=["resultado", "atualizado_em"])
    return item


@never_cache
@require_http_methods(["GET", "POST"])
def registrar(request, pk):
    if bloqueio := _autorizar(request, admin=True):
        return bloqueio

    item = get_object_or_404(
        Agendamento.objects.select_related("paciente").only(
            "paciente__numero_prontuario",
            "inicio",
            "fim",
            "profissional_id",
            "atualizado_em",
            "cancelado_em",
            "resultado",
        ),
        pk=pk,
    )
    filtro = (
        item.profissional_id
        if request.GET.get("filtro_profissional") == str(item.profissional_id)
        else None
    )
    aviso = None
    form = None
    status = 200
    if _permite_registro(item):
        form = FormComparecimento(
            request.POST if request.method == "POST" else None,
            initial={"versao": item.atualizado_em.isoformat(), "resultado": item.resultado},
        )
        if request.method == "POST":
            status = 400
            if form.is_valid():
                try:
                    item = _gravar(item.pk, **form.cleaned_data, autor=request.user)
                except AtendimentoAlterado:
                    status = 409
                    form = None
                    aviso = "Este atendimento mudou desde que você abriu a tela. Volte à agenda e abra novamente."
                    item.refresh_from_db(fields=["inicio", "fim", "cancelado_em", "resultado"])
                except forms.ValidationError as erro:
                    form.add_error(None, erro)
                else:
                    messages.success(request, "Resultado do atendimento salvo.")
                    return redirect(_url_do_dia(timezone.localdate(item.inicio), filtro))
    else:
        aviso = "Registre o resultado somente após o fim do atendimento e se ele não foi cancelado."
        if request.method == "POST":
            status = 409

    return render(
        request,
        "clinica/agenda-resultado.html",
        {
            "item": item,
            "form": form,
            "aviso": aviso,
            "voltar": _url_do_dia(timezone.localdate(item.inicio), filtro),
            "historico": item.resultados_registrados.select_related("autor").only(
                "anterior",
                "novo",
                "registrado_em",
                "autor__username",
                "autor__first_name",
                "autor__last_name",
            ),
        },
        status=status,
    )
