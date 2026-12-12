"""Primeiro recorte da agenda, apenas para testes com dados fictícios."""

from collections import Counter
from datetime import date, datetime, time, timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, TextChoices
from django.forms.utils import from_current_timezone
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import (
    Agendamento,
    Paciente,
    PacienteEquipe,
    RemarcacaoAgendamento,
    ResultadoAgendamento,
    StatusPaciente,
    TipoUsuario,
    Usuario,
)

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


def _validar_dia(dia):
    if not PRIMEIRO_DIA <= dia <= ULTIMO_DIA:
        raise forms.ValidationError("Escolha uma data entre 2000 e 2099.")


def _campo_dia(label):
    return forms.DateField(
        label=label,
        input_formats=["%Y-%m-%d"],
        validators=[_validar_dia],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )


class SituacaoAgenda(TextChoices):
    MARCADO = "marcado", "Marcado"
    SEM_RESULTADO = "sem-resultado", "Sem resultado"
    PRESENCA = "presenca", "Presença"
    FALTA = "falta", "Falta"
    CANCELADO = "cancelado", "Cancelado"


def _situacao_agenda(item, agora):
    if item.cancelado_em is not None:
        return SituacaoAgenda.CANCELADO
    if item.resultado == ResultadoAgendamento.PRESENCA:
        return SituacaoAgenda.PRESENCA
    if item.resultado == ResultadoAgendamento.FALTA:
        return SituacaoAgenda.FALTA
    if item.fim <= agora:
        return SituacaoAgenda.SEM_RESULTADO
    return SituacaoAgenda.MARCADO


def _resumo_e_horarios(agendamentos, agora, situacao):
    # Contagem e lista derivam da mesma consulta já limitada por dia e acesso.
    contagem = Counter()
    horarios = []
    for item in agendamentos:
        categoria = _situacao_agenda(item, agora)
        contagem[categoria] += 1
        if not situacao or situacao == categoria:
            horarios.append((item, categoria))
    return [(categoria.label, contagem[categoria]) for categoria in SituacaoAgenda], horarios


class FiltrosAgenda(forms.Form):
    dia = _campo_dia("Data da agenda")

    def __init__(self, *args, admin, **kwargs):
        super().__init__(*args, **kwargs)
        if admin:
            self.fields["filtro_profissional"] = EscolhaProfissional(
                label="Filtrar por profissional",
                queryset=_profissionais(),
                required=False,
                empty_label="Todos os profissionais",
            )
        self.fields["situacao"] = forms.ChoiceField(
            label="Filtrar por situação",
            choices=[("", "Todas as situações"), *SituacaoAgenda.choices],
            required=False,
        )


class FormHorario(forms.Form):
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

    def clean(self):
        dados = super().clean()
        dia = self.dia_da_marcacao(dados)
        if dia is not None and {"inicio", "fim"} <= dados.keys():
            dados["inicio"] = from_current_timezone(datetime.combine(dia, dados["inicio"]))
            dados["fim"] = from_current_timezone(datetime.combine(dia, dados["fim"]))
            if dados["fim"] <= dados["inicio"]:
                self.add_error("fim", "O fim deve ser depois do início, no mesmo dia.")
        return dados


class FormAgendamento(FormHorario):
    field_order = ["paciente", "profissional", "inicio", "fim"]

    paciente = forms.ModelChoiceField(label="Paciente fictício", queryset=Paciente.objects.none())
    profissional = EscolhaProfissional(label="Profissional", queryset=Usuario.objects.none())

    def __init__(self, *args, dia, **kwargs):
        super().__init__(*args, **kwargs)
        self.dia = dia
        self.fields["paciente"].queryset = (
            Paciente.objects.filter(status=StatusPaciente.ATIVO)
            .only("numero_prontuario", "nome_civil")
            .order_by("numero_prontuario")
        )
        self.fields["profissional"].queryset = _profissionais().filter(is_active=True)

    def dia_da_marcacao(self, _dados):
        return self.dia


class FormRemarcacao(FormHorario):
    field_order = ["dia", "inicio", "fim", "versao"]

    dia = _campo_dia("Nova data")
    versao = forms.DateTimeField(widget=forms.HiddenInput)

    def dia_da_marcacao(self, dados):
        return dados.get("dia")


def _bloquear_pessoas(paciente_id, profissional_id):
    # A ordem é a mesma para marcar e remarcar. Pedidos que compartilham um
    # paciente ou profissional só verificam o horário após adquirir o bloqueio.
    paciente = Paciente.objects.select_for_update().filter(pk=paciente_id).first()
    profissional = Usuario.objects.select_for_update().filter(pk=profissional_id).first()
    return paciente, profissional


def _validar_horario(paciente, profissional, inicio, fim, *, excluir=None):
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
    if fim <= inicio:
        raise forms.ValidationError("O fim deve ser depois do início.")
    conflitos = Agendamento.objects.filter(
        Q(paciente=paciente) | Q(profissional=profissional),
        cancelado_em__isnull=True,
        inicio__lt=fim,
        fim__gt=inicio,
    )
    if excluir is not None:
        conflitos = conflitos.exclude(pk=excluir)
    if conflitos.exists():
        raise forms.ValidationError(
            "O paciente ou o profissional já tem um horário reservado nesse período."
        )


@transaction.atomic
def marcar(*, paciente, profissional, inicio, fim, criado_por):
    paciente, profissional = _bloquear_pessoas(paciente.pk, profissional.pk)
    _validar_horario(paciente, profissional, inicio, fim)
    return Agendamento.objects.create(
        paciente=paciente, profissional=profissional, inicio=inicio, fim=fim, criado_por=criado_por
    )


class HorarioDesatualizado(Exception):
    pass


@transaction.atomic
def _remarcar(*, item, inicio, fim, versao, autor):
    paciente, profissional = _bloquear_pessoas(item.paciente_id, item.profissional_id)
    atual = Agendamento.objects.select_for_update().get(pk=item.pk)
    if (
        atual.atualizado_em != versao
        or atual.cancelado_em is not None
        or atual.inicio <= timezone.now()
    ):
        raise HorarioDesatualizado
    if (inicio, fim) == (atual.inicio, atual.fim):
        raise forms.ValidationError("O novo dia ou horário deve ser diferente do atual.")
    _validar_horario(paciente, profissional, inicio, fim, excluir=atual.pk)
    RemarcacaoAgendamento.objects.create(
        agendamento=atual,
        inicio_anterior=atual.inicio,
        fim_anterior=atual.fim,
        novo_inicio=inicio,
        novo_fim=fim,
        autor=autor,
    )
    atual.inicio = inicio
    atual.fim = fim
    atual.save(update_fields=["inicio", "fim", "atualizado_em"])
    return atual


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
        "resultado",
        "atualizado_em",
        "paciente__numero_prontuario",
        "paciente__nome_social",
        "paciente__nome_civil",
        "profissional__username",
        "profissional__first_name",
        "profissional__last_name",
    )


def _url_do_dia(dia, profissional_id=None, *, situacao=None):
    query = {"dia": dia.isoformat()}
    if profissional_id is not None:
        query["filtro_profissional"] = profissional_id
    if situacao:
        query["situacao"] = situacao
    return reverse("web-agenda", query=query)


def _navegacao(dia, hoje, profissional_id, situacao):
    def url(data):
        return _url_do_dia(data, profissional_id, situacao=situacao)

    return {
        "atual": url(dia),
        "hoje": url(hoje),
        "anterior": url(dia - timedelta(days=1)) if dia > PRIMEIRO_DIA else None,
        "proximo": url(dia + timedelta(days=1)) if dia < ULTIMO_DIA else None,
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
    situacao = filtros.cleaned_data.get("situacao")
    navegacao = _navegacao(dia, hoje, profissional_id, situacao) if dia is not None else None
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

    agora = timezone.now()
    resumo, horarios = (
        _resumo_e_horarios(_por_dia(request.user, dia, profissional_id), agora, situacao)
        if dia is not None
        else ([], [])
    )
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
            "agora": agora,
            "resumo": resumo,
            "horarios": horarios,
            "situacao": situacao,
        },
        status=status,
    )


class FormCancelamento(forms.Form):
    versao = forms.DateTimeField()


@never_cache
@require_POST
def cancelar(request, pk):
    if bloqueio := _autorizar(request, admin=True):
        return bloqueio

    agendamento = get_object_or_404(Agendamento.objects.only("inicio", "profissional_id"), pk=pk)
    form = FormCancelamento(request.POST)
    if not form.is_valid():
        return HttpResponseBadRequest("Volte à agenda, atualize a página e tente novamente.")

    # A tela pode ter ficado aberta enquanto outra conta mudou o horário ou o resultado.
    agora = timezone.now()
    alterados = Agendamento.objects.filter(
        pk=pk,
        cancelado_em__isnull=True,
        resultado=ResultadoAgendamento.PENDENTE,
        atualizado_em=form.cleaned_data["versao"],
    ).update(cancelado_em=agora, cancelado_por=request.user, atualizado_em=agora)
    if alterados:
        messages.success(request, "Atendimento cancelado.")
    else:
        agendamento.refresh_from_db(fields=["inicio", "cancelado_em", "resultado"])
        if agendamento.cancelado_em is not None:
            messages.success(request, "O atendimento já estava cancelado.")
        elif agendamento.resultado != ResultadoAgendamento.PENDENTE:
            messages.error(request, "Atendimento com resultado registrado não pode ser cancelado.")
        else:
            messages.error(
                request, "O atendimento mudou. Confira o horário atual antes de cancelar."
            )
    profissional_id = agendamento.profissional_id
    filtrar = request.GET.get("filtro_profissional") == str(profissional_id)
    return redirect(
        _url_do_dia(timezone.localdate(agendamento.inicio), profissional_id if filtrar else None)
    )


@never_cache
@require_http_methods(["GET", "POST"])
def remarcar(request, pk):
    if bloqueio := _autorizar(request, admin=True):
        return bloqueio

    item = get_object_or_404(
        Agendamento.objects.select_related("paciente", "profissional").only(
            "inicio",
            "fim",
            "atualizado_em",
            "cancelado_em",
            "paciente__numero_prontuario",
            "profissional__username",
            "profissional__first_name",
            "profissional__last_name",
        ),
        pk=pk,
    )
    profissional = item.profissional_id
    filtro = profissional if request.GET.get("filtro_profissional") == str(profissional) else None
    inicio_atual = timezone.localtime(item.inicio)
    status = 200
    aviso = None
    form = None
    if item.inicio > timezone.now() and item.cancelado_em is None:
        form = FormRemarcacao(
            request.POST if request.method == "POST" else None,
            initial={
                "dia": inicio_atual.date(),
                "inicio": inicio_atual.time(),
                "fim": timezone.localtime(item.fim).time(),
                "versao": item.atualizado_em.isoformat(),
            },
        )
        if request.method == "POST":
            status = 400
            if form.is_valid():
                nova_data = form.cleaned_data["dia"]
                try:
                    _remarcar(
                        item=item,
                        inicio=form.cleaned_data["inicio"],
                        fim=form.cleaned_data["fim"],
                        versao=form.cleaned_data["versao"],
                        autor=request.user,
                    )
                except HorarioDesatualizado:
                    aviso = "Este agendamento mudou desde que você abriu a tela. Reabra antes de tentar novamente."
                    status = 409
                    form = None
                    item.refresh_from_db(fields=["inicio", "fim", "cancelado_em"])
                except forms.ValidationError as erro:
                    form.add_error(None, erro)
                else:
                    messages.success(request, "Atendimento remarcado.")
                    return redirect(_url_do_dia(nova_data, filtro))
    else:
        aviso = "Só é possível remarcar atendimentos futuros que não foram cancelados."
        if request.method == "POST":
            status = 409

    return render(
        request,
        "clinica/agenda-remarcar.html",
        {
            "item": item,
            "form": form,
            "aviso": aviso,
            "historico": item.remarcacoes.select_related("autor").only(
                "inicio_anterior",
                "fim_anterior",
                "novo_inicio",
                "novo_fim",
                "criada_em",
                "autor__username",
                "autor__first_name",
                "autor__last_name",
            ),
            "voltar": _url_do_dia(timezone.localdate(item.inicio), filtro),
        },
        status=status,
    )
