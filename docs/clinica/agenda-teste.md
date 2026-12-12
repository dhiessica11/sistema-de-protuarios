# Agenda de atendimentos em desenvolvimento

A agenda funciona somente na interface web de desenvolvimento, com dados fictícios. Não cria sessões clínicas, não dispara notificações e não está disponível em produção.

## Como testar

1. Entre com uma conta administrativa e clique em **Abrir agenda de atendimentos**.
2. Selecione a data e clique em **Consultar dia**. Use **Dia anterior**, **Hoje** ou **Próximo dia** para navegar. Como administrador, use **Filtrar por profissional** para focar em uma agenda; o filtro acompanha a navegação.
3. Em **Marcar atendimento de teste**, escolha um paciente ativo e um profissional clínico com vínculo ativo na equipe dele.
4. Informe início e fim no mesmo dia, com o início no futuro. A agenda usa o fuso da instalação (por padrão, `America/Cuiaba`).
5. Clique em **Marcar atendimento**. Intervalos sobrepostos são recusados quando compartilham o paciente ou o profissional, inclusive em requisições simultâneas no PostgreSQL. Horários consecutivos são aceitos.
6. Use **Cancelar horário** para liberar o intervalo sem apagar o registro. O sistema preserva quem marcou e quem cancelou.
7. Entre com a conta do profissional. Ela vê apenas os horários atribuídos a ela para pacientes com vínculo ativo, sem opções de marcação nem cancelamento. O perfil TI não acessa a agenda.

A migração `0017_agendamento` cria somente a tabela nova, sem mudar cadastros ou registros clínicos existentes.

Ficam para as próximas etapas: disponibilidade, duração padronizada, férias, feriados, faltas, recorrência, reagendamento e portal.

## Testes automatizados

- Suíte Django: `pytest apps/clinica/tests/test_agenda_web_dev.py`. Os testes simultâneos exigem PostgreSQL.
- Navegador (instalação em [Dependências](../DEPENDENCIAS.md)): `pytest tests_browser/fluxo_agenda.py`.
