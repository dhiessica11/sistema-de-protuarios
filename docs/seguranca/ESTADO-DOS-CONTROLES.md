# Estado dos controles de segurança

Inventário da linha de desenvolvimento baseada em `14597a0`, mais as correções descritas neste lote. O estado abaixo é o que se observa no repositório. Testes locais não demonstram que controles de infraestrutura estejam ativos, não constituem auditoria externa e não comprovam conformidade legal.

| Controle | Estado observado | Evidência ou limite |
|---|---|---|
| Django Admin | Registro limitado a Usuário e Clínica; rotinas clínicas não registradas | `backend/apps/clinica/admin.py` restringe o gerenciamento de usuários e a escrita em Clínica ao perfil administrativo. |
| Login, MFA e WebAuthn/YubiKey | Login por senha implementado; segundo fator não observado no login | Há campos e opções de MFA em `backend/apps/clinica/models.py`. A interface usa o `LoginView` em `backend/apps/clinica/web.py`, sem fluxo de desafio/verificação desses fatores. |
| Limitação de tentativas | Dependência declarada; nenhuma integração de limitação encontrada no fluxo de login | Campos de tentativas/bloqueio e pacote no lock não demonstram uso. Configuração eventual em proxy não foi verificada. |
| Preservação de registros e auditoria | Triggers pontuais em PostgreSQL implementadas; log geral append-only com cadeia de hashes não implementado. A separação de papéis foi demonstrada apenas em [ensaio local](../validacao/papeis-auditoria-local.md) | Migrations clínicas `0004`, `0005`, `0007`, `0010`, `0012`, `0014` e `0016` preservam regras específicas. A [impressão digital experimental](../validacao/integridade-experimental.md) não substitui o log do [ADR-003](../adr/ADR-003-log-append-only.md). |
| Loki e Wazuh | Integração operacional não encontrada no Compose nem em `infra/` | Nenhum serviço ou configuração desses controles foi validado fora do repositório. |
| Backup e restauração | Dump e restauração validados apenas em ensaio sintético local; operação não verificada | O [ensaio local](../validacao/restauracao-local.md) usa PostgreSQL 16, age e dados fictícios. O [ADR-009](../adr/ADR-009-backup-nacional.md) define a estratégia; nenhuma VPS, cópia real ou conta de armazenamento foi acessada. |
| Rotação e recuperação de chaves | Pendências documentadas, sem ensaio de rotação encontrado | Testes de leitura binária e HMAC não comprovam re-cifra, recuperação ou continuidade. Ver [guia de chaves](../CHAVES.md) e [ADR-011](../adr/ADR-011-pendencias-hardening.md). |
| Resposta a incidentes | Ameaças documentadas; runbook operacional não confirmado | Há [STRIDE](STRIDE-lote-3.md); não foi consultado conteúdo externo ao repositório. |
| Portal do responsável | Não há portal nas rotas da aplicação | A existência de cadastro de responsáveis não equivale a login ou portal. |
| Upload seguro e ClamAV | Upload de comprovante deliberadamente desabilitado; pipeline não encontrado | O cadastro prevê referência ao arquivamento offline, não um upload; a ajuda do campo orienta a não incluir dados pessoais e não é uma validação de conteúdo. Ver [ADR-010](../adr/ADR-010-correcoes-review-externa.md). |
| Assinatura qualificada ICP-Brasil | Integração futura, não implementada | A [decisão de assinatura](../integracoes/assinatura-icp-brasil.md) separa o requisito futuro da impressão digital experimental. |

Os entrypoints ASGI/WSGI, os comandos Django e o worker Celery não selecionam mais o perfil de desenvolvimento implicitamente. O Compose de desenvolvimento recebe o perfil explícito do arquivo de configuração. O perfil de produção exige configuração explícita e rejeita a chave Django padrão; a verificação local com valores fictícios não valida a instalação nem substitui a gestão de segredos. A restrição de chaves pressupõe o perfil correto; conferir qual perfil está ativo ainda é necessário em qualquer implantação.

Para avanços além deste escopo, validar fluxos clínicos e regras da agenda com a clínica, requisitos jurídicos e de privacidade com profissionais qualificados, e operação, incidentes, restauração e implantação em ambiente controlado. Não habilitar produção com base apenas neste inventário.
