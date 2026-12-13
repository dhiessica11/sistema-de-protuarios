# Ensaio local de restauração

Este ensaio demonstra a restauração lógica de um banco **fictício**. O script cria
seu próprio PostgreSQL 16 com acesso apenas em loopback, gera dados sintéticos e
restaura em um segundo banco vazio da mesma instância. Não aceita banco já
existente, dump externo, chaves reais ou configurações da clínica.

## Como executar

Em Linux ou WSL, com um usuário comum, instale as dependências Python do projeto
conforme o [guia](../DEPENDENCIAS.md). Tenha os executáveis do PostgreSQL 16
(`postgres`, `initdb`, `pg_ctl`, `pg_dump` e `pg_restore`) e o par de
executáveis `age` e `age-keygen`. As ferramentas de sistema são usadas apenas
pelo ensaio e não alteram os locks ou a execução da aplicação.

No diretório `backend`, com o ambiente Python do projeto ativo:

```bash
python scripts/ensaiar_restauracao.py --pg-bindir /usr/lib/postgresql/16/bin
```

Ajuste o diretório dos binários à instalação local. Use `--pg-sharedir` somente
se extraiu os binários para um diretório separado da instalação. Nenhum volume
Docker é criado ou removido. Ao terminar, o script para a sua própria instância
e remove apenas os arquivos temporários que ele criou.

## Evidência que o ensaio gera

- Aplica as migrações versionadas, cria um registro e um adendo fictícios e
  executa [pg_dump](https://www.postgresql.org/docs/16/app-pgdump.html).
- Cifra o arquivo com age e identidade gerada só para o ensaio. Confirma que
  uma cópia truncada não é aceita para restauração.
- Decifra o envelope válido e executa
  [pg_restore](https://www.postgresql.org/docs/16/app-pgrestore.html) em um
  banco vazio, sem sobrescrever nada existente.
- Confirma a leitura de conteúdo cifrado via Django, preservação de vínculo e
  autoria, recusa de leitura com chave da aplicação incorreta e rejeição,
  pelo PostgreSQL restaurado, de alteração direta de autoria.
- Não imprime as chaves nem exporta o dump. O dump e os arquivos de chave
  temporários pertencem exclusivamente ao ensaio e não contêm material real.

## O que ainda não foi validado

O ensaio não implementa backup operacional: não testa armazenamento externo,
espelhamento, políticas de retenção, arquivamento de WAL/PITR, perda do servidor,
recuperação de chaves reais, tempo de recuperação ou operação com anexos.
A restauração de produção e a estratégia do [ADR-009](../adr/ADR-009-backup-nacional.md)
exigem exercícios operacionais separados.
