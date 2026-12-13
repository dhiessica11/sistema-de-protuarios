#!/usr/bin/env python3
"""Ensaio local e descartável. Não aceita DSN, backup ou chaves externos."""

import argparse
import os
import secrets
import shutil
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import django
import psycopg
from django.core.management import call_command
from django.db import DatabaseError, connections, transaction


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
def postgres_local(binario, pasta, ambiente, compartilhado, senha):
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


def cifrar_e_restaurar(pg, age, pasta, ambiente):
    dump = pasta / "origem.dump"
    envelope = pasta / "origem.age"
    restauravel = pasta / "restauravel.dump"
    identidade = pasta / "identidade-teste.agekey"
    executar(pg / "pg_dump", "-Fc", "-f", dump, "origem", ambiente=ambiente)
    executar(age["age-keygen"], "-o", identidade, ambiente=ambiente)
    destinatario = executar(age["age-keygen"], "-y", identidade, ambiente=ambiente).stdout.strip()
    executar(age["age"], "-r", destinatario, "-o", envelope, dump, ambiente=ambiente)

    truncado = pasta / "truncado.age"
    arquivo = envelope.read_bytes()
    truncado.write_bytes(arquivo[: len(arquivo) // 2])
    rejeitado = executar(
        age["age"],
        "-d",
        "-i",
        identidade,
        "-o",
        pasta / "nao-restaurar.dump",
        truncado,
        ambiente=ambiente,
        obrigatorio=False,
    )
    if rejeitado.returncode == 0:
        raise RuntimeError("O envelope truncado não foi rejeitado.")
    executar(age["age"], "-d", "-i", identidade, "-o", restauravel, envelope, ambiente=ambiente)
    executar(
        pg / "pg_restore",
        "--exit-on-error",
        "--single-transaction",
        "-d",
        "restaurado",
        restauravel,
        ambiente=ambiente,
    )


def validar_modelos(pg, age, pasta, ambiente):
    from apps.clinica.factories import FonoFactory, PacienteEquipeFactory
    from apps.clinica.models import Registro, TipoRegistro
    from apps.core.encryption import EncryptionError, _KeyRegistry, generate_key

    chaves_teste = {nome: generate_key() for nome in ("A", "B", "C", "E", "F")}
    # Só chaves descartáveis em memória. Nunca consultar Docker secrets ou secrets_dev.
    with patch.object(_KeyRegistry, "_load", side_effect=chaves_teste.__getitem__):
        call_command("migrate", verbosity=0, interactive=False)
        vinculo = PacienteEquipeFactory(paciente__nome_civil="Pessoa fictícia do ensaio")
        outro = FonoFactory()
        original = Registro.objects.create(
            paciente=vinculo.paciente,
            autor=vinculo.profissional,
            categoria=vinculo.profissional.tipo,
            detalhe="Evolução inteiramente fictícia",
        )
        adendo = Registro.objects.create(
            tipo=TipoRegistro.ADENDO,
            origem=original,
            paciente=vinculo.paciente,
            autor=vinculo.profissional,
            categoria=vinculo.profissional.tipo,
            detalhe="Complemento inteiramente fictício",
        )
        cifrar_e_restaurar(pg, age, pasta, ambiente)

        alias = "ensaio_restaurado"
        connections.databases[alias] = {
            **connections["default"].settings_dict,
            "NAME": "restaurado",
        }
        copia = Registro.objects.using(alias).select_related("paciente", "origem").get(pk=adendo.pk)
        if (
            Registro.objects.using(alias).count() != 2
            or copia.detalhe != adendo.detalhe
            or copia.origem_id != original.pk
            or copia.origem.detalhe != original.detalhe
            or copia.autor_id != original.autor_id
            or copia.paciente.nome_civil != vinculo.paciente.nome_civil
        ):
            raise RuntimeError("Vínculo, autoria ou texto cifrado não foram restaurados.")

        for nome in ("default", alias):
            with connections[nome].cursor() as cursor:
                cursor.execute("SELECT detalhe FROM clinica_registro WHERE id = %s", [original.pk])
                (cifrado,) = cursor.fetchone()
                if not cifrado or original.detalhe in cifrado:
                    raise RuntimeError("O conteúdo não está cifrado no banco.")

        # Prova que a proteção existe no banco restaurado, não só no código Django.
        try:
            with transaction.atomic(using=alias), connections[alias].cursor() as cursor:
                cursor.execute(
                    "UPDATE clinica_registro SET autor_id = %s WHERE id = %s",
                    [outro.pk, original.pk],
                )
                raise RuntimeError("O banco restaurado permitiu mudar a autoria.")
        except DatabaseError as erro:
            if "Autoria, categoria e paciente do registro sao imutaveis" not in str(erro):
                raise

        # Restaurar o arquivo não recupera a capacidade de leitura sem a chave da aplicação.
        _KeyRegistry.reset()
        chaves_teste["A"] = generate_key()
        try:
            Registro.objects.using(alias).values_list("detalhe", flat=True).get(pk=original.pk)
        except EncryptionError:
            pass
        else:
            raise RuntimeError("A chave incorreta permitiu a leitura.")
        finally:
            _KeyRegistry.reset()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pg-bindir", type=Path, required=True, help="Executáveis do PostgreSQL 16"
    )
    parser.add_argument("--pg-sharedir", type=Path, help="Arquivos compartilhados, se relocados")
    args = parser.parse_args()
    pg = args.pg_bindir.resolve()
    compartilhado = args.pg_sharedir.resolve() if args.pg_sharedir else None
    age = {nome: shutil.which(nome) for nome in ("age", "age-keygen")}
    if not all(age.values()):
        parser.error("Instale age e age-keygen e coloque-os no PATH.")
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        parser.error("Execute no Linux/WSL como usuário comum, sem sudo.")

    with TemporaryDirectory(prefix="ed-restaura-") as temporaria:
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
        for nome in ("postgres", "initdb", "pg_ctl", "pg_dump", "pg_restore"):
            versao = executar(pg / nome, "--version", ambiente=ambiente).stdout
            if "PostgreSQL) 16." not in versao:
                parser.error(f"{nome} precisa ser do PostgreSQL 16.")
        with postgres_local(pg, pasta, ambiente, compartilhado, secrets.token_urlsafe(32)):
            configuracao = {
                **ambiente,
                "DJANGO_SETTINGS_MODULE": "config.settings.test",
                "DATABASE_URL": f"postgresql://ensaio@127.0.0.1:{porta}/origem",
            }
            with patch.dict(os.environ, configuracao, clear=True):
                with psycopg.connect(
                    host="127.0.0.1", port=porta, user="ensaio", dbname="postgres", autocommit=True
                ) as conexao:
                    conexao.execute("CREATE DATABASE origem")
                    conexao.execute("CREATE DATABASE restaurado")

                django.setup()
                try:
                    validar_modelos(pg, age, pasta, ambiente)
                finally:
                    connections.close_all()
    print("Ensaio local aprovado: dump, age, restauração, cifra e autoria preservadas.")


if __name__ == "__main__":
    main()
