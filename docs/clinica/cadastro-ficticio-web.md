# Cadastro fictício pela interface de desenvolvimento

A conta admin no modo de dados fictícios pode usar **Novo paciente fictício** na
página inicial. Escolha uma clínica cadastrada, informe nome, data de nascimento e
sexo registrado; nome social e CPF são opcionais. Se não houver clínica, a tela
mostra um link para cadastrar uma clínica fictícia no Django Admin. O seletor exibe
as primeiras 25 clínicas; a instalação prevista é de clínica única.

Após salvar o paciente, a tela abre seu cadastro. Em **Adicionar responsável
fictício**, informe nome, CPF válido para teste e vínculo; telefone e e-mail são
opcionais. Marque responsável principal somente quando apropriado. O cadastro do
paciente e do responsável são operações separadas: se a segunda falhar, o paciente
continua cadastrado e o responsável pode ser incluído depois.

Os formulários aparecem apenas para admin na configuração explícita de desenvolvimento
com dados fictícios. Usam a API existente, que valida permissões e dados e registra o
usuário criador. A validação de CPF rejeita os onze dígitos repetidos. A interface
não gera CPF e não habilita o uso com dados reais.
Se a conexão cair durante um salvamento, confira a lista antes de repetir: a gravação
pode ter sido concluída mesmo que a resposta não tenha chegado ao navegador.

## Editar cadastro fictício

Após selecionar um paciente, use **Editar dados do paciente** ou **Editar
responsável**. A interface envia apenas os campos alterados e exige justificativa
de pelo menos 10 caracteres para correções de identificação. Contatos e nome
social não exigem essa justificativa. A API registra o autor, os campos de
identificação alterados e o motivo cifrado.

A tela inclui a versão recebida com o cadastro. Se ele for alterado por outra
sessão antes do salvamento, a API responde 409 e a pessoa deve cancelar a edição
e abri-la novamente. Ao abrir o editor, a tela busca a versão atual no servidor,
sem reaplicar automaticamente as mudanças do formulário anterior. Essa conferência
é usada pela interface; chamadas antigas à API que não enviam a versão mantêm o
comportamento anterior. Mudança de responsável principal, guarda e situação clínica
não é feita por estes formulários e continua sujeita aos fluxos e permissões próprios. Quando o fluxo administrativo pedir a referência de um comprovante arquivado offline, informe apenas o identificador interno do arquivamento. Não inclua nomes, CPF ou o conteúdo do documento. O upload continua desabilitado.

## Localizar um prontuário

Na lista de **Pacientes**, informe o número completo do prontuário, como
`ED-2026-0001`, e clique em **Buscar**. O resultado inclui apenas pacientes que
seu perfil pode acessar. Use **Limpar busca** para voltar à lista completa do seu
perfil. A busca não usa nome, CPF nem conteúdo clínico.
