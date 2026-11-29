# Mural de recados gerais

## Contexto

O grupo publica recados gerais (avisos, eventos, mudanças de horário) só pelo grupo de
WhatsApp "Recados gerais". Não há um lugar no GRIS onde um recado fique visível, nem um
jeito de mandar um recado só para os responsáveis de uma seção ou só para os chefes.

## O que existe agora

- **`/recados`**: o mural, aberto a qualquer pessoa.
- **`/recados/gestao`**: a gestão do mural, para quem tem o papel **Gestor de Recados**.
  O papel é pedido e concedido pelo catálogo de `/acessos` (card "Gestão de recados").
- **DocTypes** (módulo Gris): `Recado`, `Categoria de Recado`, `Publico do Recado`,
  `Grupo de WhatsApp do Recado` e o Single `Configuracoes de Recados`.

## Critérios de aceite

### Mural

- **CA-01**: quem não entrou no portal vê só os recados marcados "Para todos".
- **CA-02**: quem entrou no portal vê os recados "Para todos" e os de qualquer público a
  que pertence:
  - responsáveis: pelos vínculos com os jovens;
  - escotistas, dirigentes e jovens: por `Associado.categoria`;
  - chefes de seção: por `Associado.funcao`;
  - associados ativos;
  - um papel do Frappe.
- **CA-03**: o público pode ser recortado por ramo ou por seção. Se tiver os dois, vale a
  seção.
  - O responsável carrega a seção e o ramo dos seus jovens.
  - O associado carrega a seção e o ramo dele.
- **CA-04**: só aparecem recados publicados, que já chegaram na data "Aparece a partir de"
  e ainda não passaram da data "Sai do mural em". Rascunhos e arquivados nunca aparecem.
- **CA-05**: a ordem do mural é: fixados primeiro, depois a ordem manual, depois os mais
  recentes.
- **CA-06**: o texto do recado é HTML sanitizado ao gravar (`<script>` e afins somem).

### Gestão

- **CA-10**: só o Gestor de Recados (ou o System Manager) abre `/recados/gestao` e usa os
  endpoints de `gris.api.recados.gestao`. Os demais recebem `PermissionError`.
- **CA-11**: a gestão escreve, publica, agenda, fixa, ordena (subir e descer), arquiva e
  exclui recados.
- **CA-12**: publicar grava quem publicou e quando. Sem a data "Aparece a partir de", ela
  passa a ser a hora da publicação.
- **CA-13**: os grupos de WhatsApp de um recado só podem ser escolhidos entre os grupos
  liberados nas configurações do mural.

### WhatsApp

- **CA-20**: um recado publicado e no ar vai uma vez só para os grupos escolhidos.
  - Sai ao gravar, se já estiver no ar.
  - Sai pelo job agendado (a cada 15 minutos, das 7h às 21h), se a data for futura.
  - O job olha só as últimas 24 horas.
- **CA-21**: o envio individual vai para cada pessoa dos públicos com telefone, sem repetir
  número, e só se o total couber no limite configurado (30 por padrão). Acima do limite
  ele não sai, e o resultado do envio diz por quê.
- **CA-22**: gravar de novo um recado já enviado não manda nada. "Reenviar" limpa a marca
  e manda de novo.
- **CA-23**: com o envio desligado nas configurações, o recado sai só no mural.
