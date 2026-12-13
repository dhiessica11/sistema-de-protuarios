# Ensaio local de permissões para a auditoria

Este ensaio testa somente a separação de papéis proposta no
[ADR-003](../adr/ADR-003-log-append-only.md). Não instala uma trilha de auditoria
no prontuário nem altera papéis, configurações ou bancos existentes.

## Como executar

Em Linux ou WSL, como usuário comum, com as
[dependências Python do projeto](../DEPENDENCIAS.md) e os executáveis
`postgres`, `initdb` e `pg_ctl` do PostgreSQL 16, execute em `backend`:

```bash
python scripts/ensaiar_papeis_auditoria.py --pg-bindir /usr/lib/postgresql/16/bin
```

Ajuste o diretório dos binários à sua instalação. Use `--pg-sharedir` apenas
se os binários estiverem relocados. O script inicia e encerra uma instância
própria, restrita ao loopback, sem usar o banco, as credenciais ou o `.env`
da aplicação.

## O que é testado

1. Uma sessão de preparação delega a propriedade do esquema e da tabela fictícia
   a um papel separado, sem login, e concede apenas `INSERT` à conta de execução
   do ensaio, além de `USAGE` no esquema.
2. Uma conexão **autenticada** como conta de execução, sem vínculo com o papel
   proprietário, insere um evento. O PostgreSQL recusa `UPDATE`, `DELETE` e
   `TRUNCATE` por falta de privilégio. Cada tentativa fica isolada em uma
   transação que reverte caso a operação seja autorizada indevidamente.
3. A conta insere outro evento e o papel proprietário confirma que os dois
   valores fictícios permanecem intactos.

## Fronteira da proteção

A recusa vale para o papel de execução ensaiado. O proprietário e
administradores do PostgreSQL conservam poderes sobre a instalação; o ensaio
não demonstra resistência a um administrador do banco. Ver
[privilégios no PostgreSQL 16](https://www.postgresql.org/docs/16/ddl-priv.html).

O Compose atual não aplica esse desenho. Ainda faltam a trilha real, o
encadeamento e a verificação de integridade, o procedimento para separar os
papéis de migração e execução na instalação e a validação operacional. Este
exemplo não define quem poderá ler a trilha real, o que será registrado, nem
como serão tratados alertas e retenção.
