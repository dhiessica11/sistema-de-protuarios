from celery import Celery

# A configuração Django é fornecida pelo ambiente, sem fallback para dev.
app = Celery("prontuario")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
