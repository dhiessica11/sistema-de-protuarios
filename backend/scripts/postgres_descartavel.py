"""PostgreSQL temporário para ensaios que não podem usar bancos existentes."""

import os
import secrets
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def executar(programa, *args, ambiente, obrigatorio=True):
    resultado = subprocess.run(
        [str(programa), *(str(arg) for arg in args)],
        env=ambiente,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    if obrigatorio and resultado.returncode:
        # Não imprima argumentos, identidades age ou o conteúdo de um dump.
        raise RuntimeError(f"{Path(programa).name} falhou (código {resultado.returncode}).")
    return resultado


@contextmanager
def _servidor(binario, pasta, ambiente, compartilhado, senha):
    arquivo_senha = pasta / "senha-initdb"
    arquivo_senha.touch(mode=0o600)
    arquivo_senha.write_text(senha + "\n", encoding="utf-8")
    pgpass = pasta / "pgpass"
    pgpass.touch(mode=0o600)
    pgpass.write_text(f"127.0.0.1:{ambiente['PGPORT']}:*:ensaio:{senha}\n", encoding="utf-8")
    dados = pasta / "pgdata"
    initdb = [
        "-D",
        dados,
        "--auth=scram-sha-256",
        "--pwfile",
        arquivo_senha,
        "-U",
        "ensaio",
        "--no-locale",
        "-E",
        "UTF8",
    ]
    if compartilhado is not None:
        initdb += ["-L", compartilhado]
    executar(binario / "initdb", *initdb, ambiente=ambiente)
    comando = ["-D", dados, "-w"]
    # Somente loopback. A instância não usa configuração ou volumes existentes.
    executar(
        binario / "pg_ctl",
        *comando,
        "-l",
        pasta / "postgres.log",
        "-o",
        f"-h 127.0.0.1 -p {ambiente['PGPORT']} -c unix_socket_directories=''",
        "start",
        ambiente=ambiente,
    )
    try:
        yield
    finally:
        executar(binario / "pg_ctl", *comando, "-m", "fast", "stop", ambiente=ambiente)


def argumentos_postgres(parser):
    parser.add_argument(
        "--pg-bindir", type=Path, required=True, help="Executáveis do PostgreSQL 16"
    )
    parser.add_argument("--pg-sharedir", type=Path, help="Arquivos compartilhados, se relocados")


@contextmanager
def laboratorio(args, *, ferramentas=()):
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise RuntimeError("Execute no Linux/WSL como usuário comum, sem sudo.")

    pg = args.pg_bindir.resolve()
    compartilhado = args.pg_sharedir.resolve() if args.pg_sharedir else None
    with TemporaryDirectory(prefix="ed-ensaio-") as temporaria:
        pasta = Path(temporaria)
        with socket.socket() as reserva:
            reserva.bind(("127.0.0.1", 0))
            porta = reserva.getsockname()[1]
        ambiente = {
            "HOME": temporaria,
            "LANG": "C.UTF-8",
            "PATH": os.defpath,
            "PGHOST": "127.0.0.1",
            "PGPORT": str(porta),
            "PGPASSFILE": str(pasta / "pgpass"),
            "PGUSER": "ensaio",
        }
        for nome in ("postgres", "initdb", "pg_ctl", *ferramentas):
            versao = executar(pg / nome, "--version", ambiente=ambiente).stdout
            if "PostgreSQL) 16." not in versao:
                raise RuntimeError(f"{nome} precisa ser do PostgreSQL 16.")
        with (
            _servidor(pg, pasta, ambiente, compartilhado, secrets.token_urlsafe(32)),
            patch.dict(os.environ, ambiente, clear=True),
        ):
            yield pasta, ambiente
