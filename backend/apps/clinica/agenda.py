"""Primeiro recorte da agenda, apenas para testes com dados fictícios."""

from datetime import date, datetime, time, timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.forms.utils import from_current_timezone
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Agendamento, Paciente, PacienteEquipe, StatusPaciente, TipoUsuario, Usuario

TIPOS_CLINICOS = (TipoUsuario.FONO, TipoUsuario.TO, TipoUsuario.PSICO)
PRIMEIRO_DIA = date(2000, 1, 1)
ULTIMO_DIA = date(2099, 12, 31)


def habilitada():
    return bool(
        settings.DEBUG
        and getattr(settings, "WEB_CONSULTA_HABILITADA", False)
        and getattr(settings, "AGENDA_TESTE_HABILITADA", False)
    )


class EscolhaProfissional(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        nome = obj.get_full_name()
        return f"{nome} ({obj.username})" if nome else obj.username


def _profissionais():
    return (
        Usuario.objects.filter(tipo__in=TIPOS_CLINICOS)
        .only("first_name", "last_name", "username")
        .order_by("first_name", "last_name", "username")
    )


class FiltrosAgenda(forms.Form):
    dia = forms.DateField(
        label="Data da agenda",
        input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )

    def __init__(self, *args, admin, **kwargs):
        super().__init__(*args, **kwargs)
        if admin:
            self.fields["filtro_profissional"] = EscolhaProfissional(
                label="Filtrar por profissional",
                queryset=_profissionais(),
                required=False,
                empty_label="Todos os profissionais",
            )

    def clean_dia(self):
        dia = self.cleaned_data["dia"]
        if not PRIMEIRO_DIA <= dia <= ULTIMO_DIA:
            raise forms.ValidationError("Escolha uma data entre 2000 e 2099.")
        return dia


class FormAgendamento(forms.Form):
    paciente = forms.ModelChoiceField(label="Paciente fictício", queryset=Paciente.objects.none())
    profissional = EscolhaProfissional(label="Profissional", queryset=Usuario.objects.none())
    inicio = forms.TimeField(
        label="Início",
        input_formats=["%H:%M"],
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
    )
    fim = forms.TimeField(
        label="Fim",
        input_formats=["%H:%M"],
        widget=forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
    )

    def __init__(self, *args, dia, **kwargs):
        super().__init__(*args, **kwargs)
        self.dia = dia
        self.fields["paciente"].queryset = (
            Paciente.objects.filter(status=StatusPaciente.ATIVO)
            .only("numero_prontuario", "nome_civil")
            .order_by("numero_prontuario")
        )
        self.fields["profissional"].queryset = _profissionais().filter(is_active=True)

    def clean(self):
        dados = super().clean()
        if {"inicio", "fim"} <= dados.keys():
            dados["inicio"] = from_current_timezone(datetime.combine(self.dia, dados["inicio"]))
            dados["fim"] = from_current_timezone(datetime.combine(self.dia, dados["fim"]))
            if dados["fim"] <= dados["inicio"]:
                self.add_error("fim", "O fim deve ser depois do início, no mesmo dia.")
        return dados


@transaction.atomic
def marcar(*, paciente, profissional, inicio, fim, criado_por):
    # Em PostgreSQL, duas marcações concorrentes para a mesma pessoa disputam
    # o mesmo bloqueio. A verificação abaixo ocorre depois dele, na transação.
    paciente = Paciente.objects.select_for_update().filter(pk=paciente.pk).first()
    profissional = Usuario.objects.select_for_update().filter(pk=profissional.pk).first()
    if (
        paciente is None
        or profissional is None
        or paciente.status != StatusPaciente.ATIVO
        or not profissional.is_active
        or not profissional.eh_profissional_clinico
        or not PacienteEquipe.objects.filter(
            paciente=paciente, profissional=profissional, ativo=True
        ).exists()
    ):
        raise forms.ValidationError("Selecione um paciente ativo e um profissional da equipe dele.")
    if inicio <= timezone.now():
        raise forms.ValidationError("Escolha um horário de início no futuro.")
    if Agendamento.objects.filter(
        Q(paciente=paciente) | Q(profissional=profissional),
        cancelado_em__isnull=True,
        inicio__lt=fim,
        fim__gt=inicio,
    ).exists():
        raise forms.ValidationError(
            "O paciente ou o profissional já tem um horário reservado nesse período."
        )
    return Agendamento.objects.create(
        paciente=paciente, profissional=profissional, inicio=inicio, fim=fim, criado_por=criado_por
    )


def _por_dia(usuario, dia, profissional_id=None):
    tz = timezone.get_current_timezone()
    inicio = timezone.make_aware(datetime.combine(dia, time.min), tz)
    fim = timezone.make_aware(datetime.combine(dia + timedelta(days=1), time.min), tz)
    qs = Agendamento.objects.filter(inicio__gte=inicio, inicio__lt=fim)
    if not usuario.eh_admin:
        qs = qs.filter(
            Exists(
                PacienteEquipe.objects.filter(
                    paciente_id=OuterRef("paciente_id"), profissional=usuario, ativo=True
                )
            ),
            profissional=usuario,
        )
    elif profissional_id is not None:
        qs = qs.filter(profissional_id=profissional_id)
    return qs.select_related("paciente", "profissional").only(
        "inicio",
        "fim",
        "cancelado_em",
        "paciente__numero_prontuario",
        "paciente__nome_social",
        "paciente__nome_civil",
        "profissional__username",
        "profissional__first_name",
        "profissional__last_name",
    )


def _url_do_dia(dia, profissional_id=None):
    query = {"dia": dia.isoformat()}
    if profissional_id is not None:
        query["filtro_profissional"] = profissional_id
    return reverse("web-agenda", query=query)


def _navegacao(dia, hoje, profissional_id):
    return {
        "atual": _url_do_dia(dia, profissional_id),
        "hoje": _url_do_dia(hoje, profissional_id),
        "anterior": _url_do_dia(dia - timedelta(days=1), profissional_id)
        if dia > PRIMEIRO_DIA
        else None,
        "proximo": _url_do_dia(dia + timedelta(days=1), profissional_id)
        if dia < ULTIMO_DIA
        else None,
    }


def _autorizar(request, *, admin=False):
    if not habilitada():
        raise Http404
    usuario = request.user
    if not usuario.is_authenticated:
        return redirect_to_login(reverse("web-agenda"), reverse("web-entrar"))
    if not usuario.is_active or not (
        usuario.eh_admin or (not admin and usuario.eh_profissional_clinico)
    ):
        return render(request, "clinica/acesso_restrito.html", status=403)
    return None


@never_cache
@require_http_methods(["GET", "POST"])
def consultar(request):
    if bloqueio := _autorizar(request, admin=request.method == "POST"):
        return bloqueio

    hoje = timezone.localdate()
    admin = request.user.eh_admin
    data = request.GET.copy()
    if request.method == "GET":
        data.setdefault("dia", hoje.isoformat())
    filtros = FiltrosAgenda(data, admin=admin)
    dia = filtros.cleaned_data["dia"] if filtros.is_valid() else None
    filtrado = filtros.cleaned_data.get("filtro_profissional")
    profissional_id = filtrado.pk if filtrado else None

    form = None
    navegacao = _navegacao(dia, hoje, profissional_id) if dia is not None else None
    status = 200 if dia is not None else 400
    if dia is not None and admin:
        form = FormAgendamento(
            request.POST if request.method == "POST" else None,
            dia=dia,
            initial={"profissional": profissional_id},
        )
        if request.method == "POST":
            if form.is_valid():
                try:
                    item = marcar(**form.cleaned_data, criado_por=request.user)
                except forms.ValidationError as erro:
                    form.add_error(None, erro)
                else:
                    messages.success(request, "Atendimento marcado.")
                    # Se já havia filtro, mostre a agenda do profissional escolhido na marcação.
                    return redirect(_url_do_dia(dia, item.profissional_id if filtrado else None))
            status = 400

    return render(
        request,
        "clinica/agenda.html",
        {
            "dia": dia,
            "filtros": filtros,
            "navegacao": navegacao,
            "profissional_id": profissional_id,
            "form": form,
            "fuso": timezone.get_current_timezone_name(),
            "agendamentos": _por_dia(request.user, dia, profissional_id) if dia is not None else (),
        },
        status=status,
    )


@never_cache
@require_POST
def cancelar(request, pk):
    if bloqueio := _autorizar(request, admin=True):
        return bloqueio

    agendamento = get_object_or_404(Agendamento.objects.only("inicio", "profissional_id"), pk=pk)
    # Só a primeira solicitação muda a autoria e a data do cancelamento.
    agora = timezone.now()
    alterados = Agendamento.objects.filter(pk=pk, cancelado_em__isnull=True).update(
        cancelado_em=agora, cancelado_por=request.user, atualizado_em=agora
    )
    messages.success(
        request, "Atendimento cancelado." if alterados else "O atendimento já estava cancelado."
    )
    profissional_id = agendamento.profissional_id
    filtrar = request.GET.get("filtro_profissional") == str(profissional_id)
    return redirect(
        _url_do_dia(timezone.localdate(agendamento.inicio), profissional_id if filtrar else None)
    )
