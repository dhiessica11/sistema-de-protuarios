# Prontuário Eletrônico — Espaço Desenvolver

Sistema de prontuário clínico infantil (fonoaudiologia + TO + psicologia).
Single-tenant, self-hosted. O projeto busca atender aos requisitos aplicáveis da LGPD e da Resolução CFFa 777/2025; a documentação e os testes não demonstram conformidade legal.

**Versão-base:** 0.2.4 (dependências e leitura de chaves corrigidas sobre os Lotes 1 + 2)
**Status:** Em desenvolvimento, nunca rodou em produção. Sobre a v0.2.4: Registro, retificação e adendo em revisão; assinatura ICP-Brasil ainda não implementada.

## Pré-validação

Verificações de referência antes de integrar mudanças:

- Instalação com hashes de `backend/requirements-dev.lock` e projeto sem nova resolução
- `DJANGO_SETTINGS_MODULE=config.settings.test python manage.py makemigrations --check --dry-run` → "No changes detected"
- `ruff check .` → "All checks passed!"
- `ruff format --check .` → "nenhuma alteração necessária"
- `pytest` → todos os testes devem passar

## Requisitos

- Docker Desktop (recomendado) **OU** Python 3.12 + PostgreSQL 16 + Redis 7
- 4GB RAM livre
- Portas livres: 8000 (Django). Postgres e Redis são internos ao Docker.

Dependências do lock atual: Django 5.2.20 LTS, DRF 3.18.3 e PyNaCl 1.6.2. Instalação e atualização
reproduzíveis em [docs/DEPENDENCIAS.md](docs/DEPENDENCIAS.md). Python 3.13 ainda
não foi validado com este lock.

## Perfil de execução obrigatório

O projeto não escolhe desenvolvimento por padrão ao iniciar Django ou configurar o
worker Celery. Informe `DJANGO_SETTINGS_MODULE` antes de executar fora do Docker, ou
use `--settings=config.settings.dev` em comandos Django de desenvolvimento. O Compose
de desenvolvimento já lê a seleção explícita no `.env`, a partir de `.env.example`.
Use `config.settings.test` para testes; não reutilize as configurações de desenvolvimento
em uma implantação real.

## Instalação com Docker

```bash
# 1. Entrar na pasta
cd prontuario-ed

# 2. Copiar env e gerar DJANGO_SECRET_KEY
cp .env.example .env
python3 -c "import secrets; print('DJANGO_SECRET_KEY=' + secrets.token_urlsafe(50))"
# cole no .env substituindo a linha

# 3. Preparar arquivos de chave de DEV (A/B/C/E para cifra e F para HMAC)
python3 scripts/generate_dev_keys.py

# 4. Build + up
docker compose up --build

# Em outro terminal:
# 5. Aplicar migrations (JÁ ESTÃO VERSIONADAS - nao precisa makemigrations)
docker compose exec web python manage.py migrate

# 6. Superuser
docker compose exec web python manage.py createsuperuser

# 7. Verificar
curl http://localhost:8000/health/
```

Abrir no navegador:
- `http://localhost:8000/` — interface de consulta em desenvolvimento (somente dados fictícios)
- `http://localhost:8000/admin/` — Admin (só gerencia usuários e clínicas)
- `http://localhost:8000/api/v1/` — API browsable

A interface web inicial usa a conta existente e apresenta pacientes conforme o perfil;
profissionais podem consultar os registros acessíveis pela API. Na configuração de
desenvolvimento com dados fictícios, a conta admin também pode visualizar os dados
clínicos, criar e corrigir avaliações, planos e sessões como autora administrativa.
TI continua sem acesso clínico. Profissionais de fono vinculados podem criar
avaliações de teste, registrar dificuldades e revisar as propostas geradas.
Reavaliações são vinculadas a uma avaliação anterior do mesmo protocolo. A área de
planejamento permite salvar planos de teste com metas para objetivos aprovados.
Sessões de teste permitem registrar tentativas e visualizar seus percentuais; a
evolução por objetivo apresenta resultados diários em períodos de até 366 dias. A
interface permite à conta admin cadastrar e editar pacientes e responsáveis fictícios. Ainda
não há criação de registros clínicos pela interface nem assinatura. Ela só está
habilitada nas configurações de desenvolvimento e não autoriza o uso com dados reais. Na rede local de testes, use o endereço do servidor na porta
8000; não exponha o servidor de desenvolvimento à internet.

A atualização automática **de desenvolvimento** no mini servidor está descrita em
[deploy-automatico-dev.md](docs/deploy-automatico-dev.md).

## Rodar os testes

```bash
docker compose exec web pytest -v
# Todos os testes devem passar
```

## Lint

```bash
docker compose exec web ruff check .
docker compose exec web ruff format --check .
```

## Parar

```bash
docker compose down       # mantém dados
docker compose down -v    # apaga banco também (dev only)
```

## Estrutura

```
prontuario-ed/
├── backend/
│   ├── apps/
│   │   ├── core/              # cifra, fields, validators, models base
│   │   └── clinica/
│   │       ├── migrations/    # 0001_initial.py (gerada pelo Django, versionada)
│   │       ├── permissions.py # IsAdmin / IsAdminOrClinico / PacienteNoScopeDoProfissional
│   │       ├── models.py
│   │       ├── serializers.py
│   │       ├── views.py
│   │       └── tests/
│   │           ├── test_invariantes.py       # 22 testes
│   │           └── test_api_permissions.py   # 16 testes
│   ├── config/
│   ├── conftest.py
│   ├── Dockerfile
│   └── pyproject.toml
├── scripts/
│   └── generate_dev_keys.py   # arquivos DEV A/B/C/E/F
├── infra/
├── docs/adr/                  # decisões arquiteturais
├── secrets_dev/               # [gerado, ignorado pelo git]
├── docker-compose.yml
├── .env.example
└── .gitignore
```

## Decisões arquiteturais

| ADR | Decisão |
|---|---|
| 001 | Stack: Django 5 + PostgreSQL 16 + React |
| 002 | Cifra app-level com PyNaCl; distinção entre cifra, backup e HMAC |
| 003 | Log append-only via trigger PG + hash encadeado |
| 004 | Autoria imutável + retificação cria novo registro |
| 005 | Admin Django bloqueado para dados clínicos |
| 006 | Wrapper próprio PyNaCl (multi-chave) |
| 007 | User model customizado com login por username |
| 008 | 25 regras de negócio decididas em bloco (2026-11-02) |
| 009 | Backup 100% nacional — MagaluCloud + Locaweb (2026-11-02) |
| 010 | Correções pós-review externa — permissões, migrations, HMAC CPF, upload desabilitado (2026-11-02) |
| 011 | Pendências de segurança e revisões posteriores |

## Material de chave por finalidade

| Chave | Uso | Operação |
|---|---|---|
| A | Dados operacionais (CPF, nome, endereço) | SecretBox |
| B | Log de auditoria sensível | SecretBox |
| C | Gravações de teleatendimento (v1+) | SecretBox |
| D | Backup client-side (par age — fora deste pacote) | age |
| E | TOTP secrets | SecretBox |
| F | HMAC de CPF para busca determinística | HMAC-SHA256 (NÃO cifra) |

O Django carrega cinco arquivos: A/B/C/E para SecretBox e F exclusivamente para HMAC. D é o par para backup, fora desse carregador e do gerador de desenvolvimento. O [guia de chaves](docs/CHAVES.md) explica a diferença e o comportamento quando um segredo está ausente.

## Problemas comuns

### "port is already allocated"
Só a porta 8000 do Django é exposta no host. Se outro app usar, mude em `docker-compose.yml`:
```yaml
ports:
  - "8001:8000"
```

### "Chave X não encontrada"
Rode `python3 scripts/generate_dev_keys.py` antes de qualquer coisa.

### "no such table: clinica_usuario"
Esqueceu o `migrate`. Rode `docker compose exec web python manage.py migrate`.

### "Argon2 is not supported"
Rebuild: `docker compose up --build --force-recreate web`.

## Status dos lotes

- [x] **Lote 1** — Infra Docker + Django base
- [x] **Lote 2 (v0.2.2)** — Models core + cifra multi-chave + API v1 + 39 testes na entrega original
- [ ] **Lote 3** — Registro clínico + autoria imutável + retificação + assinatura qualificada ICP-Brasil (integração futura)
- [ ] **Lote 4** — [Agenda de teste](docs/clinica/agenda-teste.md): consulta, marcação, remarcação, cancelamento e presença/falta manual, resumo diário com filtro e sinalização interna de faltas; disponibilidade, feriados e avisos pendentes
- [ ] **Lote 5** — Documentos + upload seguro + ClamAV
- [ ] **Lote 6** — Portal responsável
- [ ] **Lote 7** — Log auditoria com hash encadeado + Loki
- [ ] **Lote 8** — Frontend React

O [checklist de conclusão](docs/validacao/checklist-conclusao.md) separa os critérios de desenvolvimento, aceite e implantação.

## Estado dos controles de segurança

Veja a [checagem no repositório](docs/seguranca/ESTADO-DOS-CONTROLES.md). Ela separa o que é só previsto, o que já existe e o que ainda exige validação especializada ou operacional.

## Documentação técnica completa

Modelo de ameaças e critérios de segurança antes do Lote 3:
[STRIDE](docs/seguranca/STRIDE-lote-3.md). Inclui riscos ainda pendentes;
documentação não equivale à implementação dos controles.

Permissões de escrita e limites da etapa atual:
[matriz cadastral](docs/seguranca/PERMISSOES-CADASTRAIS.md).

No vault Obsidian em `Memoria Claude/02-Pessoal/prontuario-espaco-desenvolver/`.

Registro, retificação e adendo: [documentação](docs/seguranca/REGISTRO.md).
Modelos adicionais: [registro por tentativa e CAA](docs/clinica/modelos-registro-caa.md).
Decisão e requisitos para a futura [assinatura ICP-Brasil](docs/integracoes/assinatura-icp-brasil.md).

Separação do perfil técnico: [TI e administração](docs/seguranca/PERFIL-TI.md).
