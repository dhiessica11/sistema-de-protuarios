import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize(
    "argumentos",
    [
        ["-c", "import config.asgi"],
        ["-c", "import config.wsgi"],
        ["-c", "from config import celery_app; print(celery_app.conf.task_serializer)"],
        ["manage.py", "check"],
    ],
)
def test_nao_seleciona_desenvolvimento_sem_perfil(argumentos):
    processo = subprocess.run(
        [sys.executable, *argumentos],
        cwd=BACKEND,
        env={"PATH": os.defpath},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert processo.returncode != 0
    assert "DJANGO_SETTINGS_MODULE" in processo.stderr
    assert "ImproperlyConfigured" in processo.stderr


@pytest.mark.parametrize(
    "argumentos",
    [
        ["-c", "from config.asgi import application; assert callable(application)"],
        ["-c", "from config.wsgi import application; assert callable(application)"],
        ["-c", "from config import celery_app; assert celery_app.conf.task_serializer == 'json'"],
        ["manage.py", "check"],
    ],
)
def test_aceita_perfil_de_teste_explicito(argumentos):
    processo = subprocess.run(
        [sys.executable, *argumentos],
        cwd=BACKEND,
        env={"PATH": os.defpath, "DJANGO_SETTINGS_MODULE": "config.settings.test"},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert processo.returncode == 0, processo.stderr


def test_manage_respeita_opcao_padrao_do_django():
    processo = subprocess.run(
        [sys.executable, "manage.py", "check", "--settings=config.settings.test"],
        cwd=BACKEND,
        env={"PATH": os.defpath},
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert processo.returncode == 0, processo.stderr


def _verificar_perfil_futuro(chave):
    # Verificação de configuração com SQLite em memória, sem conectar a serviços.
    ambiente = {
        "PATH": os.defpath,
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DATABASE_URL": "sqlite:///:memory:",
        "CORS_ALLOWED_ORIGINS": "https://prontuario.invalid",
        "EMAIL_HOST": "localhost",
        "EMAIL_HOST_USER": "teste",
        "EMAIL_HOST_PASSWORD": "teste",
    }
    if chave is not None:
        ambiente["DJANGO_SECRET_KEY"] = chave
    return subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
        cwd=BACKEND,
        env=ambiente,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


@pytest.mark.parametrize(
    "chave",
    [None, "", " ", "unsafe-dev-key-replace-in-prod", "a" * 64, "django-insecure-" + "abcdxyz" * 8],
)
def test_perfil_futuro_recusa_chave_ausente_ou_insegura(chave):
    processo = _verificar_perfil_futuro(chave)
    assert processo.returncode != 0
    assert "DJANGO_SECRET_KEY" in processo.stderr
    assert "ImproperlyConfigured" in processo.stderr
    if chave and chave.strip():
        assert chave not in processo.stderr


def test_perfil_futuro_aceita_formato_valido_em_ambiente_sintetico():
    # Valor artificial determinístico, usado apenas no processo de teste.
    processo = _verificar_perfil_futuro("abcXYZ0123456789" * 4)
    assert processo.returncode == 0, processo.stderr
