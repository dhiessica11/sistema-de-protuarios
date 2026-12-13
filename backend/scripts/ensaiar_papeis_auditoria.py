#!/usr/bin/env python3
"""Demonstra permissões em uma tabela fictícia, sem tocar a auditoria da aplicação."""

import argparse
import secrets

import psycopg
from postgres_descartavel import argumentos_postgres, laboratorio
from psycopg import sql
from psycopg.errors import InsufficientPrivilege


def preparar_banco(senha_ficticia):
    with psycopg.connect(dbname="postgres", autocommit=True) as admin:
        admin.execute("CREATE DATABASE auditoria_ensaio")

    with psycopg.connect(dbname="auditoria_ensaio") as migracao:
        migracao.execute("CREATE ROLE ensaio_proprietario NOLOGIN")
        migracao.execute(
            sql.SQL(
                "CREATE ROLE ensaio_aplicacao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"
                " NOINHERIT PASSWORD {}"
            ).format(sql.Literal(senha_ficticia))
        )
        migracao.execute("CREATE SCHEMA trilha AUTHORIZATION ensaio_proprietario")
        migracao.execute("SET LOCAL ROLE ensaio_proprietario")
        migracao.execute(
            "CREATE TABLE trilha.eventos (ordem integer PRIMARY KEY, tipo text NOT NULL)"
        )
        migracao.execute("GRANT USAGE ON SCHEMA trilha TO ensaio_aplicacao")
        migracao.execute("GRANT INSERT ON trilha.eventos TO ensaio_aplicacao")


def conferir_acesso(senha_ficticia):
    # Conexão autenticada separada: não simula a aplicação com SET ROLE a partir do admin.
    with psycopg.connect(
        dbname="auditoria_ensaio",
        user="ensaio_aplicacao",
        password=senha_ficticia,
        autocommit=True,
    ) as aplicacao:
        papel = aplicacao.execute(
            "SELECT session_user, current_user, pg_has_role('ensaio_proprietario', 'MEMBER')"
        ).fetchone()
        if papel != ("ensaio_aplicacao", "ensaio_aplicacao", False):
            raise RuntimeError("A sessão de teste não está isolada do proprietário.")

        aplicacao.execute("INSERT INTO trilha.eventos VALUES (%s, %s)", (1, "primeiro_teste"))
        proibidas = {
            "UPDATE": "UPDATE trilha.eventos SET tipo = 'mudanca_ficticia'",
            "DELETE": "DELETE FROM trilha.eventos",
            "TRUNCATE": "TRUNCATE TABLE trilha.eventos",
        }
        for rotulo, comando in proibidas.items():
            try:
                with aplicacao.transaction():
                    aplicacao.execute(comando)
                    # Se houver regressão, a transação ainda volta atrás antes de reportar.
                    raise RuntimeError(f"{rotulo} foi permitido ao papel da aplicação.")
            except InsufficientPrivilege:
                continue

        aplicacao.execute("INSERT INTO trilha.eventos VALUES (%s, %s)", (2, "segundo_teste"))

    with psycopg.connect(dbname="auditoria_ensaio") as verificacao:
        verificacao.execute("SET LOCAL ROLE ensaio_proprietario")
        linhas = verificacao.execute(
            "SELECT ordem, tipo FROM trilha.eventos ORDER BY ordem"
        ).fetchall()
        if linhas != [(1, "primeiro_teste"), (2, "segundo_teste")]:
            raise RuntimeError("Os eventos sintéticos não foram preservados.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    argumentos_postgres(parser)
    args = parser.parse_args()
    with laboratorio(args):
        senha_ficticia = secrets.token_urlsafe(32)
        preparar_banco(senha_ficticia)
        conferir_acesso(senha_ficticia)
    print("Ensaio aprovado: INSERT permitido; UPDATE, DELETE e TRUNCATE negados.")


if __name__ == "__main__":
    main()
