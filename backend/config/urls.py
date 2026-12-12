from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from apps.clinica import agenda, agenda_faltas, agenda_resultado, web


def health(_request):
    return JsonResponse({"status": "ok", "service": "prontuario-ed"})


urlpatterns = [
    path("", web.inicio, name="web-inicio"),
    path("entrar/", web.entrar, name="web-entrar"),
    path("sair/", web.sair, name="web-sair"),
    path("agenda/", agenda.consultar, name="web-agenda"),
    path("agenda/faltas/", agenda_faltas.consultar_faltas, name="web-agenda-faltas"),
    path("agenda/<uuid:pk>/cancelar/", agenda.cancelar, name="web-agenda-cancelar"),
    path("agenda/<uuid:pk>/remarcar/", agenda.remarcar, name="web-agenda-remarcar"),
    path("agenda/<uuid:pk>/resultado/", agenda_resultado.registrar, name="web-agenda-resultado"),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/v1/", include("apps.clinica.urls")),
    path("api/auth/", include("rest_framework.urls")),  # login browsable
]
