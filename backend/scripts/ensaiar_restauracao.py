#!/usr/bin/env python3
"""Ensaio local e descartável. Não aceita DSN, backup ou chaves externos."""

import argparse
import os
import shutil
from unittest.mock import patch

import django
import psycopg
from django.core.management import call_command
from django.db import DatabaseError, connections, transaction
from postgres_descartavel import argumentos_postgres, executar, laboratorio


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
    argumentos_postgres(parser)
    args = parser.parse_args()
    age = {nome: shutil.which(nome) for nome in ("age", "age-keygen")}
    if not all(age.values()):
        parser.error("Instale age e age-keygen e coloque-os no PATH.")

    with laboratorio(args, ferramentas=("pg_dump", "pg_restore")) as (pasta, ambiente):
        porta = ambiente["PGPORT"]
        configuracao = {
            "DJANGO_SETTINGS_MODULE": "config.settings.test",
            "DATABASE_URL": f"postgresql://ensaio@127.0.0.1:{porta}/origem",
        }
        with patch.dict(os.environ, configuracao):
            with psycopg.connect(dbname="postgres", autocommit=True) as conexao:
                conexao.execute("CREATE DATABASE origem")
                conexao.execute("CREATE DATABASE restaurado")

            django.setup()
            try:
                validar_modelos(args.pg_bindir.resolve(), age, pasta, ambiente)
            finally:
                connections.close_all()
    print("Ensaio local aprovado: dump, age, restauração, cifra e autoria preservadas.")


if __name__ == "__main__":
    main()
