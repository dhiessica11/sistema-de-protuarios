# Checklist para concluir o prontuário

O objetivo deste roteiro é separar **integração em desenvolvimento** de **aceite
da clínica e autorização de implantação**. Uma etapa só conta como testada quando
há evidência; aprovação do CI não substitui ensaio operacional nem validação
externa. Em desenvolvimento, use exclusivamente dados fictícios.

## Próximas entregas verificáveis

| Frente | O que precisa ser demonstrado antes de encerrar a etapa |
|---|---|
| Registro clínico (Lote 3) | Validar os fluxos de cada especialidade, autoria, acesso por vínculo e preservação de registro original, retificação e adendo. A impressão digital experimental não é assinatura qualificada. Para a [integração ICP-Brasil](../integracoes/assinatura-icp-brasil.md), validar o provedor e casos de falha e de verificação com as pessoas responsáveis. |
| Agenda (Lote 4) | Concluir as regras de disponibilidade, férias, duração e feriados registradas pelo ADR-008 antes de aplicar bloqueios. Testar conflitos, alterações simultâneas, exceções e o tratamento de horários já marcados. Validar regras e destinatários antes de automatizar avisos. Ver [agenda de teste](../clinica/agenda-teste.md). |
| Documentos (Lote 5) | Validar autoria, permissões e ciclo de assinatura e entrega antes de disponibilizar emissão com dados reais. Não habilitar anexos até testar rejeições, quarentena, indisponibilidade do antivírus, armazenamento e leitura autorizada, sem dados reais. |
| Portal (Lote 6) | Validar identificação e permissões do responsável, incluindo perda de acesso e histórico de vínculos. Testar que uma conta não consegue consultar dados de outro prontuário. Não ativar envios nem exposição externa como parte de teste local. |
| Segurança e operação (Lote 7 e pré-implantação) | Demonstrar configuração de MFA e recuperação, auditoria e verificação de integridade, restauração a partir de backup e resposta a incidentes. Registrar o resultado de ensaios em ambiente isolado. Ver [estado dos controles](../seguranca/ESTADO-DOS-CONTROLES.md) e os ensaios locais de [restauração](restauracao-local.md) e [permissões da auditoria](papeis-auditoria-local.md). |
| Interface (Lote 8) | Validar fluxos prioritários no navegador, inclusive em telas pequenas, e preservar permissões e invariantes da API. A interface de desenvolvimento não equivale à entrega da arquitetura final. |

## Critério para encerrar um incremento em desenvolvimento

1. Vincular a regra à documentação do projeto. Se não houver regra verificável,
   anotar a decisão pendente e manter desativado o comportamento que depender dela.
2. Testar o fluxo normal e as recusas de acesso e de alteração indevida conforme
   aplicável. Se houver migração, revisar e testar em PostgreSQL descartável.
3. Executar as [verificações de referência](../../README.md#pré-validação).
   Registrar o commit, o ambiente e quais verificações ficaram pendentes.
4. Não confundir merge e CI no GitHub com atualização da máquina de desenvolvimento.

## Separação para implantação real

O aceite dos fluxos por especialidade, a revisão jurídica e de privacidade,
os ensaios de segurança e continuidade e a autorização explícita para
implantação são evidências distintas. Um requisito marcado no planejamento
não comprova que o controle foi implementado ou opera na instalação.
