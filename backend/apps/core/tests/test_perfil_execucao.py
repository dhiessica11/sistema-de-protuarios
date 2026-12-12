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
