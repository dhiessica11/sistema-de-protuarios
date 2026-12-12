# Agenda de atendimentos em desenvolvimento

A agenda funciona somente na interface web de desenvolvimento, com dados fictícios. Não cria sessões clínicas, não dispara notificações e não está disponível em produção.

## Como testar

1. Entre com uma conta administrativa e clique em **Abrir agenda de atendimentos**.
2. Selecione a data e clique em **Consultar dia**. Use **Dia anterior**, **Hoje** ou **Próximo dia** para navegar. Como administrador, use **Filtrar por profissional** para focar em uma agenda; o filtro acompanha a navegação.
3. Em **Marcar atendimento de teste**, escolha um paciente ativo e um profissional clínico com vínculo ativo na equipe dele.
4. Informe início e fim no mesmo dia, com o início no futuro. A agenda usa o fuso da instalação (por padrão, `America/Cuiaba`).
5. Clique em **Marcar atendimento**. Intervalos sobrepostos são recusados quando compartilham o paciente ou o profissional, inclusive em requisições simultâneas no PostgreSQL. Horários consecutivos são aceitos.
6. Use **Cancelar horário** para liberar o intervalo sem apagar o registro. O sistema preserva quem marcou e quem cancelou. Se outra conta tiver mudado o atendimento enquanto a página estava aberta, atualize-a e confira o horário antes de cancelar.
7. Entre com a conta do profissional. Ela vê apenas os horários atribuídos a ela para pacientes com vínculo ativo, sem opções de marcação nem cancelamento. O perfil TI não acessa a agenda.

## Remarcação interna

Depois de acertar o horário por telefone, a administração abre **Remarcar horário** ao lado de um atendimento futuro. Informe a nova data, o início e o fim e confirme. Não é preciso cancelar antes: se houver conflito com o paciente ou o profissional, o horário anterior é mantido. Em caso de sucesso, o mesmo atendimento muda de horário e o histórico administrativo conserva os horários anterior e novo e a conta que efetuou a mudança. Não há envio de recado ao responsável nem ação pelo portal.

As migrações `0017_agendamento` e `0018_remarcacaoagendamento` adicionam as tabelas da agenda e do histórico de remarcações sem alterar cadastros ou registros clínicos existentes.

## Presença e falta

Após o fim de um atendimento não cancelado, a administração abre **Presença ou falta** e salva o resultado. Deixe **Sem resultado** se ainda não houve confirmação. Um atendimento passado não vira falta automaticamente. Uma correção conserva o resultado anterior, o novo, quem registrou e quando. A página da agenda mostra o resultado aos profissionais apenas nos próprios horários com vínculo ativo; o histórico é administrativo. Um atendimento com resultado confirmado não pode ser cancelado sem antes voltar a **Sem resultado**.

A migração `0019` inicia os horários existentes como **Sem resultado** e não registra faltas retroativas. O registro de presença ou falta não envia avisos, não classifica evasão e não altera registros clínicos.

## Resumo e filtro do dia

O **Resumo do dia** conta os atendimentos marcados (incluindo os em andamento), encerrados sem resultado, presenças, faltas e cancelamentos. As contagens usam os mesmos acessos da lista. Para a administração, refletem também o profissional selecionado; cada profissional vê apenas os próprios horários com vínculo ativo.

Use **Filtrar por situação** para ver, por exemplo, apenas os horários encerrados **Sem resultado**. O resumo continua mostrando todas as situações para o dia e o profissional em consulta. Os atalhos entre dias mantêm os filtros. A consulta não grava ou corrige resultados.

## Faltas para revisão

Em **Faltas para revisão**, a administração pode consultar os prontuários ativos cujos quatro atendimentos mais recentes já encerrados e não cancelados foram marcados manualmente como **Falta**. Usa apenas o número do prontuário e a data da última falta. Presença ou resultado pendente interrompe a sequência, e horários futuros ou cancelados não geram falta.

O critério de quatro faltas seguidas vem do [ADR-008](../adr/ADR-008-regras-negocio-batch.md). A lista é somente de consulta. Não declara evasão, não altera status, não classifica atraso como falta e não envia avisos a ninguém.

Ficam para as próximas etapas: disponibilidade, duração padronizada, férias, feriados, avisos de faltas e regras de atraso, recorrência e portal. O ADR-008 remete as regras detalhadas de disponibilidade, férias, duração e feriados a uma referência que não está neste repositório. Antes de implementar bloqueios automáticos, registre as regras aprovadas no projeto, inclusive como tratar horários já marcados.

## Testes automatizados

- Suíte Django: `pytest apps/clinica/tests/test_agenda_web_dev.py apps/clinica/tests/test_agenda_resumo.py apps/clinica/tests/test_comparecimento_web_dev.py apps/clinica/tests/test_agenda_faltas.py`. Os testes simultâneos exigem PostgreSQL.
- Navegador (instalação em [Dependências](../DEPENDENCIAS.md)): `pytest tests_browser/fluxo_agenda.py`.
