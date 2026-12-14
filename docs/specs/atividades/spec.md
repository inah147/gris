# Spec — Atividades do calendário

> Status: em design (fase 0) · Branch: `feat/atividades-calendario` · Plano técnico: [plano.md](plano.md) ·
> Design: [design.md](design.md) · Mensagens: [mensagens.md](mensagens.md) · Ofícios: [oficios.md](oficios.md) ·
> Riscos e checklists: [riscos-padrao.md](riscos-padrao.md) · Fases: [fases/](fases/)

## 1. Problema

Desde o PR #208, o calendário guarda um documento por atividade. Nesse documento cabem só nome, datas, seções, um local em
texto livre e o nível. A preparação de uma atividade externa acontece toda fora do Gris:

- **Segurança.** O plano de gestão de riscos que o Manual do Escotista pede (Anexos 1, 2 e 3) é montado num documento
  solto. Os telefones de hospital e delegacia são procurados na hora, e os contatos dos escotistas ficam no celular de
  cada um.
- **Ofícios.** São reescritos a partir do último que alguém guardou, e a contagem de participantes é feita à mão.
- **Endereço.** `Calendario.local` é um texto de até 140 caracteres. Não há mapa, distância da sede nem link para o
  Maps ou o Waze.
- **Cobrança.** O valor de cada atividade é cobrado por Pix ou planilha. O financeiro não sabe quem pagou, quanto foi
  arrecadado nem quanto já foi repassado à seção.
- **Responsáveis.** Não sabem pelo Gris quais atividades externas o filho vai fazer nem quanto custam.
- **Locais.** Os locais bons para acampar ou fazer atividade, com seus contatos e as visitas técnicas já feitas,
  existem só na memória de quem foi.

## 2. Objetivo

Fazer da atividade do calendário o centro da operação de uma saída escoteira, para **todos os ramos**:

1. **Página da atividade** com dados gerais, participantes, plano de segurança e pagamentos.
2. **Plano de segurança** com serviços de emergência próximos (Google Maps), riscos e ações, checklist, contatos e
   transporte, exportável em PDF.
3. **Ofícios** gerados a partir de modelos, com dados da atividade preenchidos sozinhos e editáveis, em PDF ou
   Google Docs.
4. **Endereço com Google Maps**: autocomplete, mapa, rota e distância a partir da sede, e botões Maps e Waze.
5. **Cobrança pelo Gris** com a InfinitePay: configurada pelos coordenadores, paga pelos responsáveis ou pelo próprio
   adulto, e acompanhada, repassada e finalizada pelo financeiro.
6. **Locais de atividade** com curadoria e **visitas técnicas** registradas por checklist, com fotos.

Nada é específico de um ramo. Os anexos de segurança do manual são iguais nos ramos pioneiro (pp. 362–370) e
escoteiro (pp. 395–404).

## 3. Escopo

### Dentro

| Bloco | Entrega |
|---|---|
| Lista de atividades | `/calendario/atividades`: atividades abertas (término ≥ hoje), uma linha por atividade mesmo com várias seções. Filtros de seção, mês e "cobrança aberta" |
| Página da atividade | `/calendario/atividades/<id>`, com as abas Dados gerais, Participantes, Segurança e Pagamentos. Ações: editar, gerar ofício, exportar plano de segurança. Abre também a partir do modal de `/calendario` |
| Endereço e mapa | Autocomplete de endereço, ou escolha de um Local de Atividade, no formulário da atividade. Mapa (Maps Embed), distância e tempo a partir da sede, e botões "Abrir no Google Maps" e "Abrir no Waze" |
| Participantes | Lista gerada das seções elegíveis, com inclusão manual (associado ou responsável), remoção, categoria e status de pagamento |
| Plano de segurança | Serviços próximos (hospital, UBS, UPA, bombeiros e delegacia) com telefone, distância e tempo, e "conferido". Rota até o hospital. Riscos e ações (pré-carregados do Anexo 3). Checklist do Anexo 1. Escotistas e telefones. Apoio adicional. Transporte contratado (empresa, CNPJ e contato). PDF |
| Ofícios | `/calendario/oficios`: modelos (acampamento, excursão, uso de espaço público e comunicação a autoridades). Formulário com os dados automáticos editáveis, prévia, número sequencial e exportação em PDF ou Google Docs |
| Cobrança (coordenação) | Aba Pagamentos: categorias com valor (padrão Escotista e Beneficiário), início do pagamento, data-limite, seções elegíveis (incluindo Diretoria), responsáveis participando, isenção e valor reduzido por pessoa, switch de mensagens (ligado por padrão) e acompanhamento de pagos e pendentes |
| Pagamento | `/responsavel/atividades`, `/meu_painel/atividades` e `/atividade/pagar/<token>` (sem login). Botão Pagar, que gera o link da InfinitePay com o produto `{atividade} - {nome do jovem}`. Depois do pagamento, Abrir comprovante |
| Mensagens | WhatsApp na abertura do pagamento (menor de idade → responsável; sempre com link do Gris), aviso a quem é incluído depois e encerramento para o grupo do financeiro com o valor arrecadado |
| Financeiro | `/financeiro/atividades`: atividades recebendo ou encerradas e não finalizadas. Detalhe na mesma página da atividade, com repasses (valor, data e carteira ou conta) e finalização |
| Extrato | Pagamento confirmado → crédito no Extrato Geral (carteira de recebimento). Repasse → vínculo de duas transações que já estão no extrato (saída da InfinitePay e chegada no destino), com sugestão automática. Conciliação diária |
| Locais | `/calendario/locais`: lista, cadastro e detalhe (nome, endereço, tipo, contatos, informações, aba Visita técnica e data da última visita) |
| Visitas técnicas | Checklist do pedido (acesso e transporte, estrutura, sinal por operadora) + "segurança e ambiente" (Anexo 2) + fotos. Atualizar cria uma visita nova pré-preenchida e mantém o histórico |
| Configuração | Single `Configuracoes de Localizacao`: chaves do Google Maps e cota (qualquer recurso de mapa do Gris usa daqui). Single `Configuracoes de Atividades`: raio de busca dos serviços próximos, grupo do financeiro, interruptores e textos das mensagens, carteira e categorias do extrato |

### Fora (desta versão)

- **Estorno e reembolso.** Remover quem já pagou é bloqueado. O estorno é feito fora do Gris pelo financeiro, que
  então cancela a participação no Desk.
- **Lembretes de pagamento pendente** antes do fim do prazo. A estrutura de mensagens permite acrescentar depois.
- **Parcelamento e meios além do checkout da InfinitePay** (dinheiro, Pix manual). O financeiro pode marcar como pago
  no Desk, como já faz com `marcar_pago_manualmente`.
- **Autorização de pais assinada digitalmente** e fichas médicas. O checklist só registra que foram conferidas.
- **Taxas da InfinitePay** no repasse. O valor arrecadado é o bruto pago, e a taxa entra pelo extrato importado.
- **Cobertura de celular consultada em fonte externa.** O sinal por operadora é declarado na visita técnica.
- **Específico de ramo.** Nenhum campo, texto ou regra depende do ramo.
- **Uma saída da InfinitePay dividida entre várias atividades.** Cada transação entra em um repasse só; o financeiro
  faz uma transferência por atividade.

## 4. Regras de domínio

| Regra | Definição |
|---|---|
| Atividade aberta | `termino >= hoje` e `sem_atividade = 0`. "Abertura geral" aparece, mas sem participantes e sem cobrança |
| O que a atividade usa | Definido no formulário da página da atividade (tipo "Atividade"): switch **Lista de participantes** (padrão ligado) e switch **Cobrança pelo Gris** (padrão desligado; exige a lista de participantes). "Abertura geral" e "Sem atividade" nunca têm participantes nem cobrança, e os switches nem aparecem. Desligar a cobrança é recusado se alguém já pagou; desligar a lista é recusado com cobrança ligada |
| Abas visíveis | Dados gerais sempre. Segurança em "Atividade" e "Abertura geral". Participantes só com a lista ligada. Pagamentos só com a cobrança ligada. Sem lista, o ofício e a segurança contam pelas seções e os escotistas que acompanham são informados à mão |
| Uma linha por atividade | O doc `Calendario` já é único por atividade. A lista mostra as seções como texto ("Tropa Escoteira, Clã Pioneiro"), nunca duplica a linha |
| Quem gere | Gestor Calendario, Editor Calendario, System Manager ou um **coordenador** da atividade (Associado ligado ao usuário) |
| Quem vê | Visualizador Calendario e os demais papéis do calendário veem Dados gerais e Segurança. Participantes e Pagamentos ficam com quem gere, mais o financeiro |
| Financeiro | Gestor Financeiro vê todas as atividades com cobrança e registra repasse e finalização. Visualizador Financeiro só lê |
| Participantes da seção | Associados com `status_no_grupo = "Ativo"` cuja `secao` (normalizada) está nas seções elegíveis. Beneficiário entra na categoria "Beneficiário"; os demais (adultos), em "Escotista". "Diretoria" = Associados com categoria Dirigente |
| Responsáveis participando | Com o switch ligado, entra o primeiro responsável de cada beneficiário participante, na categoria "Responsável", criada sem valor: o coordenador define o valor |
| Inclusão manual | Qualquer Associado ou Responsavel, em qualquer categoria. Não depende de seção |
| Sincronização | Rodar de novo a geração inclui quem falta e **não** apaga inclusões manuais nem desfaz remoções |
| Remoção | Lógica (`removido = 1`), com motivo. Bloqueada se `status_pagamento = "Pago"`. Remover cancela a cobrança pendente |
| Valor | `valor_final` = valor da categoria, 0 se isento ou o valor reduzido. Isenção e redução exigem justificativa. Valor reduzido > 0 e < valor da categoria |
| Status de pagamento | `Não liberado` (antes do início ou sem cobrança) → `Aguardando` (janela aberta) → `Pago`. `Isento` quando o valor final é 0. `Cancelado` quando removido ou quando a janela fecha sem pagamento |
| Status da cobrança da atividade | `Rascunho` → `Agendado` (configurado, início no futuro) → `Recebendo` → `Encerrado` (passou a data-limite) → `Finalizado` (financeiro). "Estender prazo" volta de Encerrado para Recebendo antes de finalizar |
| Link da InfinitePay | Gerado só no clique em Pagar, com a janela aberta. Reaproveita a cobrança pendente do mesmo participante e valor; se o valor mudou, substitui a anterior |
| Produto | `"{nome da atividade} - {nome do participante}"`. Para o responsável pagante, vale o nome dele |
| Link na mensagem | Sempre `/atividade/pagar/<token>` do Gris. Nunca o link da InfinitePay |
| Destinatário | Participante menor de 18 → responsável (`resolver_destinatario`). Adulto → o próprio. Um responsável com dois filhos recebe **uma** mensagem |
| Encerramento | Passada a data-limite, cobranças pendentes viram `Cancelada`, e o grupo do financeiro recebe o total arrecadado, quantos pagaram e quantos estão isentos |
| Repasse | Não cria lançamento: liga a **transação de saída** (Débito na carteira de recebimento) à **transação de chegada** (Crédito na Carteira ou Instituição Financeira de destino), ambas já no Extrato Geral. Valor do repasse = valor da saída. Cada transação entra em no máximo um repasse. A soma dos repasses pode passar do arrecadado (aporte), com confirmação, e o excedente fica à vista no fechamento e na lista. A chegada pode ficar pendente ("Aguardando chegada") até o extrato do destino ser importado |
| Finalizar | Só Gestor Financeiro, com status Encerrado. Com saldo não repassado, exige justificativa e a confirmação "conferi os pagamentos e os repasses" (decidido na rodada 1). Repasse "Aguardando chegada" bloqueia |
| Ofício: contagem | Adultos e crianças saem dos participantes não removidos (idade na data de início, menor de 18 = criança). Sem participantes, saem das seções. Editável no ofício, sem alterar os participantes |
| Ofício: número | Sequencial por ano, `NNN/AAAA`, atribuído ao exportar pela primeira vez |
| Contato do local | Pessoa e função opcionais; precisa de telefone ou e-mail |
| Visita técnica | Nunca é sobrescrita. "Atualizar" cria uma nova, pré-preenchida com a última. A data da última visita é exibida no local |
| Serviços próximos | Buscados no servidor sob demanda e gravados no plano. "Buscar de novo" substitui só os que não foram marcados como conferidos ou editados |

## 5. Definições

- **Coordenador**: voluntário nomeado na atividade. Gere a atividade sem precisar de papel do calendário.
- **Seções elegíveis**: seções cujos membros entram na lista de participantes. Por padrão são as seções da atividade e
  aceitam a pseudo-seção "Diretoria".
- **Destinatário**: quem recebe mensagem e paga. É o responsável do menor ou o próprio adulto.
- **Token de pagamento**: identificador público e aleatório por destinatário. Dá acesso só às participações dele.
- **Arrecadado**: soma de `valor_final` dos participantes com `status_pagamento = "Pago"`.

## 6. Requisitos funcionais

### Página e lista

### RF-01 — Lista de atividades abertas
Rota `/calendario/atividades`. Cards ou linhas com nome, quando, local, seções (bolinha do ramo + nome), status da
cobrança e contagem de participantes para quem gere. Filtros por seção, mês e "cobrança aberta". Vazio com o mascote
(`gris-sad`); busca sem resultado com `gris-search`.

### RF-02 — Página da atividade
Rota `/calendario/atividades/<id>`, com cabeçalho (nome, quando, local, nível, seções e coordenadores) e as abas Dados
gerais, Participantes, Segurança e Pagamentos. A aba fica na URL (`?aba=`). Aparecem só as abas que a atividade usa
(regra "Abas visíveis") e que a pessoa pode ver; abas sem conteúdo mostram o estado "não preenchido" e a ação para
começar. O cartão Preparação lista só os itens que se aplicam. Atividade sem cobrança mostra, para quem gere,
"Ativar cobrança" no menu ⋯, que abre o formulário com o switch.

### RF-03 — Dados gerais
Descrição, datas e horários, ponto de encontro (saída e retorno), endereço, mapa, distância e tempo a partir da sede,
"Abrir no Google Maps" e "Abrir no Waze", nível, seções, coordenadores e o local de atividade vinculado (link).

### RF-04b — Dois formulários
O formulário do `/calendario` continua simples: tipo, nome, datas, seções, visitas, local e nível. Endereço, saída e
retorno, descrição, coordenação e os switches são editados só no formulário da página da atividade ("Editar dados
gerais"). Os dois usam o mesmo `salvar_atividade` com prévia, e o do `/calendario` não apaga os campos da página.
Decisão do usuário em 10/12/2026: o modal do calendário estava pesado.
Em 11/12/2026 o formulário da página passou a editar **tudo**, inclusive nome, datas, horário, seções, visitas e
nível, para quem gere a atividade (papel do calendário ou coordenação). Só o tipo do dia (Atividade, Sem
atividade, Abertura geral) continua apenas no `/calendario`.

### RF-04a — Lista de participantes e cobrança
O formulário da página da atividade, no tipo "Atividade", tem os switches "Lista de participantes" (padrão ligado) e "Cobrança
pelo Gris" (padrão desligado, só habilitado com a lista ligada). A prévia de "Revisar → Confirmar" mostra a mudança
("cobrança: desligada → ligada"). As regras de recusa estão em "O que a atividade usa".

### RF-04 — Coordenadores
O formulário da página da atividade aceita um ou mais coordenadores (busca de Associado adulto
ativo).

### RF-05 — Link no calendário
O modal de detalhe do `/calendario` ganha "Abrir página da atividade". Ele mostra só, para consulta rápida, o
endereço, a distância da sede e os botões Google Maps e Waze; o resto fica na página.

### Endereço e mapa

### RF-06 — Endereço por autocomplete
No formulário da página da atividade, o campo Endereço sugere endereços e lugares do Google, com session token e debounce de
300 ms. Ao escolher, grava endereço formatado, cidade, UF, `place_id`, latitude e longitude, e preenche `local` se
estiver vazio.

### RF-07 — Endereço por local salvo
O mesmo campo oferece os Locais de Atividade já cadastrados. Escolher um preenche o endereço e vincula
`local_atividade`.

### RF-08 — Rota a partir da sede
Ao gravar coordenadas novas, o servidor calcula distância e tempo de carro a partir da sede (Routes API) e grava na
atividade. A página mostra "X km · Y min de carro a partir da sede".

### RF-09 — Mapa e links externos
Mapa embutido (Maps Embed API, modo `place`, e modo `directions` com origem na sede). Links:
`https://www.google.com/maps/search/?api=1&query=<lat>,<lng>&query_place_id=<id>` e
`https://waze.com/ul?ll=<lat>,<lng>&navigate=yes`.

### RF-10 — Sem chave ou sem endereço
Sem a chave configurada, o campo vira texto livre e o mapa dá lugar a um aviso para quem administra. Sem endereço, a
aba mostra a ação "Adicionar endereço".

### Participantes

### RF-11 — Gerar participantes
"Gerar a partir das seções" cria os participantes das seções elegíveis (regra 4). Na primeira abertura da aba, a
geração é oferecida e não automática.

### RF-12 — Adicionar participante
Diálogo com busca de Associado ou Responsavel e categoria. Se a janela de pagamento já estiver aberta e as mensagens
estiverem ligadas, o destinatário recebe o aviso.

### RF-13 — Remover participante
Confirmação com motivo. Para quem já pagou, a ação vem desabilitada, com a explicação.

### RF-14 — Isenção e valor reduzido
Na linha do participante: Integral, Isento ou Reduzido, com valor e justificativa. Fica registrado quem alterou e
quando.

### RF-15 — Lista e acompanhamento
Tabela (no celular, lista) com nome, seção, categoria, menor ou adulto, valor final e status do pagamento. Filtros por
status e por categoria. Resumo com previsto, arrecadado, pendente, isentos e pagos de total.

### Segurança

### RF-16 — Serviços próximos
"Buscar serviços próximos" consulta, a partir das coordenadas da atividade e no raio configurado: hospital, UBS, UPA,
bombeiros e delegacia, até 3 de cada. Para cada um: nome, endereço, telefone, distância e tempo de carro. Cada linha
pode ser editada, excluída e marcada como "conferido". Também é possível incluir um serviço à mão.

### RF-17 — Transporte até o hospital
Bloco com o hospital de referência (o mais próximo, ou o escolhido), rota (link para o Maps), veículo de apoio,
condutor e telefone.

### RF-18 — Riscos e ações
Tabela de riscos pré-carregada com os 15 riscos do Anexo 3 (ver [riscos-padrao.md](riscos-padrao.md)): risco, tipo
(físico, legal, institucional, natural ou social e relacional), probabilidade, impacto, ação de prevenção, responsável
e "existe nesta atividade". Aceita linha nova. Os riscos marcados como "não se aplica" ficam recolhidos.

### RF-19 — Checklist de segurança
Itens do Anexo 1 (Sim/Não + observação), por exemplo: visita técnica feita, kit de primeiros socorros conferido,
fichas médicas atualizadas, pais informados e socorrista na equipe.

### RF-20 — Escotistas que acompanham
Lista derivada dos participantes adultos com nome, função e telefone. É possível marcar quem **não** acompanha.

### RF-21 — Apoio adicional
Lista de contatos com nome, telefone e função (opcional).

### RF-22 — Transporte
Switch "Transporte contratado". Ligado, mostra empresa, CNPJ (validado), contato e telefone. Desligado, um campo de
texto descreve o transporte (por exemplo, "carros dos pais", "a pé").

### RF-23 — PDF do plano
"Exportar plano de segurança" gera um A4 com todos os blocos, os telefones em destaque e o QR code do endereço.

### Ofícios

### RF-24 — Modelos
`/calendario/oficios` lista os modelos ativos e os ofícios já gerados (número, atividade, destinatário e data).

### RF-25 — Preenchimento
Escolher o modelo e a atividade (ou começar pela página da atividade). Campos automáticos: atividade, data(s),
horários, local e endereço, adultos, crianças, total e responsável que assina. Campo alterado mostra a marca
"alterado" e a ação "voltar ao automático". Destinatário (nome, cargo e órgão) e texto adicional são livres.

### RF-26 — Prévia e exportação
Prévia A4 ao lado (no celular, numa aba). "Baixar PDF" e "Abrir no Google Docs" (cópia editável na pasta configurada).
Exportar grava o `Oficio`, com número e valores usados.

### Cobrança

### RF-27 — Configurar cobrança
Na aba Pagamentos (que só existe com o switch "Cobrança pelo Gris" ligado no formulário da atividade): categorias com valor (Escotista e Beneficiário já criadas, e é possível
adicionar outras), início do pagamento (data e hora), data-limite, seções elegíveis com Diretoria e switch "Responsáveis
também participam". O switch "Enviar mensagens" vem ligado. A gravação mostra o que vai acontecer ("No dia 05/01 às
08:00, 34 pessoas recebem a mensagem").

### RF-28 — Linha do tempo
Status da cobrança como linha do tempo: Rascunho, Agendado, Recebendo, Encerrado e Finalizado, com datas.

### RF-29 — Gerar link de pagamento
Endpoint que, para um participante com status Aguardando, cria ou reaproveita a `Cobranca Infinitepay` e devolve o
link. O `redirect_url` volta para a página de origem com `?pago=<participante>`.

### RF-30 — Confirmação
O webhook existente marca a cobrança como paga, e o handler da atividade marca o participante como Pago, grava
`pago_em` e lança o crédito no extrato.

### Responsável e associado

### RF-31 — Minhas atividades (responsável)
`/responsavel/atividades`: próximas atividades dos beneficiários vinculados (e do próprio responsável, se
participante), agrupadas por atividade. Cada jovem tem valor, status e ação: Pagar (gera o link e redireciona),
"Pagamento ainda não liberado — abre em dd/mm", "Prazo encerrado" ou Abrir comprovante.

### RF-32 — Minhas atividades (adulto)
`/meu_painel/atividades`: a mesma visão para o próprio associado.

### RF-33 — Página por token
`/atividade/pagar/<token>`, sem login: a mesma lista restrita ao destinatário, com rate limit. Token inválido mostra
uma mensagem amigável e o contato do administrativo da UEL.

### RF-34 — Retorno da InfinitePay
Ao voltar com `?pago=`, a página consulta o status a cada 5 s, por até 2 min. Mostra "Confirmando pagamento…" e depois
o estado pago, com o comprovante.

### Mensagens

### RF-35 — Abertura do pagamento
Job horário. Quando `inicio_pagamento` passa e o status é Agendado, muda para Recebendo. Se as mensagens estiverem
ligadas, envia uma mensagem por destinatário (agrupando os jovens), com o link do token. Grava
`abertura_avisada_em` (idempotente).

### RF-36 — Participante incluído depois
Inclusão manual com a janela aberta e as mensagens ligadas → mensagem ao destinatário.

### RF-37 — Encerramento
Quando `limite_vendas` passa, muda para Encerrado, cancela as cobranças pendentes e envia ao grupo do financeiro (se
configurado e com as mensagens ligadas) o resumo: atividade, arrecadado, pagos/total, isentos e o link
`/financeiro/atividades`. Grava `encerramento_avisado_em`.

### RF-38 — Interruptor
Com "Enviar mensagens" desligado na atividade, nenhuma mensagem é enviada. Os interruptores globais em
`Configuracoes de Atividades` desligam cada tipo de mensagem para todas as atividades.

### Financeiro

### RF-39 — Lista do financeiro
`/financeiro/atividades`, com as abas Recebendo, A finalizar (Encerrado) e Finalizadas. Por atividade: nome, datas,
prazo, arrecadado, repassado, saldo e pagos/total.

### RF-40 — Repasse
Na aba Pagamentos da página da atividade, o Gestor Financeiro vê "Registrar repasse". O repasse **não cria
lançamento**: o dinheiro já saiu e chegou de verdade, e as duas pontas já estão (ou vão estar) no Extrato Geral pela
importação. O diálogo pede:

1. **Destino**: Carteira ou Instituição Financeira ativa.
2. **Transação de saída**: Débito na carteira de recebimento (Infinitepay), escolhido numa lista de candidatas.
3. **Transação de chegada**: Crédito no destino, escolhido numa lista de candidatas.
4. Observação (opcional).

O valor do repasse é o da saída, sem campo de valor livre. Se a chegada tiver valor diferente (tarifa), a diferença
aparece e exige confirmação. A saída pode passar do saldo a repassar (por exemplo, um aporte do grupo): o diálogo
avisa quanto o repassado fica acima do arrecadado e exige confirmação (até R$ 1,00 é arredondamento e não pergunta).
O fechamento mostra "Repassado a mais", e a lista de `/financeiro/atividades` mostra "R$ X a mais", os dois em
violeta. Ao registrar, as duas transações ficam com `repasse_entre_contas=1`, `nome_atividade` e
`transacao_revisada=1`, e deixam de contar como receita ou despesa nos painéis. "Desfazer repasse" solta as duas e
devolve os valores anteriores desses campos.

Se a chegada ainda não está no extrato, dá para registrar só a saída: o repasse fica "Aguardando chegada".

### RF-40a — Sugestão automática do par
Candidatas de **saída**: Débito, carteira = carteira de recebimento, `excluir_do_total=0`, fora de outro repasse, data a
partir do início do pagamento da atividade, de qualquer valor. Ordem: valor igual ao saldo primeiro, depois as que
cabem no saldo antes das que passam dele (aporte), a menor diferença de valor, a data mais próxima do encerramento e a semelhança da descrição com o destino (nome da
carteira ou da instituição, "pix", "transf").

Candidatas de **chegada** (calculadas depois de escolher a saída): Crédito no destino (`carteira` ou `instituicao`),
fora de outro repasse, que não seja crédito de cobrança (`COBIP-…`), valor a ±R$ 1,00 da saída e data entre 1 dia
antes e 5 dias depois da saída. Ordem: diferença de valor, distância em dias e semelhança da descrição.

A sugestão só vem **pré-selecionada** quando há exatamente uma candidata com valor igual na janela. Nos outros casos,
a lista aparece com a melhor marcada como "mais provável" e sem seleção, para o financeiro decidir. Saída acima do
saldo nunca é "mais provável": aporte é decisão do financeiro. Há também "Buscar
outra transação" (busca por descrição, valor ou data dentro das mesmas regras de carteira e sinal).

O job diário de conciliação tenta fechar os repasses "Aguardando chegada": com exatamente uma candidata de valor igual,
vincula sozinho e registra quem (Sistema) e quando. Com zero ou várias, não faz nada.

### RF-41 — Finalizar
Botão "Finalizar" com conferência: arrecadado, repassado, saldo e lista de pendências (inclui repasse "Aguardando
chegada", que bloqueia a finalização até ser vinculado ou desfeito). Ao confirmar, status Finalizado,
com quem e quando. Atividade finalizada fica só leitura na cobrança.

### RF-42 — Extrato
Crédito por pagamento (`COBIP-…`, carteira de recebimento, `nome_atividade`). O repasse não lança nada: marca as duas
transações importadas (RF-40). A conciliação diária reaproveita `conciliar_baixas_de_cobranca` para os créditos e
fecha os repasses "Aguardando chegada" (RF-40a).

### Locais e visitas

### RF-43 — Lista de locais
`/calendario/locais`: nome, cidade, tipo, data da última visita (com aviso de "sem visita" ou "visita com mais de 1
ano") e número de atividades feitas lá. Busca e filtro por tipo. "Novo local".

### RF-44 — Cadastro e detalhe do local
Nome, endereço (autocomplete, como na atividade), tipo (Particular ou Público), informações adicionais e contatos
(lista: pessoa, função, telefone e e-mail opcionais, com ao menos telefone ou e-mail). O detalhe tem as abas Dados,
Visita técnica e Atividades (as atividades que usaram o local).

### RF-45 — Visita técnica
Botão "Fazer visita técnica" (ou "Atualizar visita técnica" quando já houver uma). Checklist em etapas, pensado para o
celular:
1. **Acesso e transporte**: condições das estradas e trilhas (texto), estacionamento (sim/não + observação), local
   seguro para embarque e desembarque (sim/não + observação).
2. **Estrutura**: quantidade de banheiros, quantidade de chuveiros, chuveiros em boas condições (+ obs), água potável
   (+ obs), abrigo para chuva (+ obs), sinal de telefone por operadora (Vivo, Claro e TIM, + obs).
3. **Segurança e ambiente** (Anexo 2): áreas de risco, sinalização necessária, socorro próximo, regras locais
   (fogo, horários), autorização do responsável pelo local, cuidados ambientais e alternativa em caso de chuva.
4. **Fotos**: tirar ou escolher fotos, cada uma com legenda e item opcionais.
5. **Comentários finais** e revisão.

Salva automaticamente ("Salvo às 14:32"). A visita fica em rascunho até "Concluir visita".

### RF-46 — Histórico
A aba Visita técnica mostra a última visita completa e o histórico (data, quem fez e diferenças em relação à anterior).

### RF-47 — Vínculo com a atividade
Escolher um local na atividade mostra, na aba Segurança, o resumo da última visita (data, pendências e fotos).
"Salvar como local" cria o Local a partir do endereço da atividade.

### Itens trazidos pelas telas (rodada 1 do canvas)

### RF-48 — Reenviar link
Para participante com pagamento pendente, "Reenviar link pelo WhatsApp" (na linha do participante e no cartão "Quem
ainda não pagou") manda de novo a mensagem de abertura só para aquele destinatário. Mesmo texto, mesmo link do Gris,
registro no Log de Mensagem. Limite de 1 reenvio por destinatário a cada 12 h, para não virar spam.

### RF-49 — Filtro "Que eu coordeno"
Na lista de atividades, para quem é coordenador nomeado: filtro rápido com as atividades em que a pessoa coordena.

### RF-50 — Emergência no celular
No plano de segurança aberto no celular: botão fixo "Emergência: SAMU 192" no topo e cada serviço próximo, escotista e
contato de apoio com toque para ligar (`tel:`). Números públicos (192, 193, 190) ficam sempre visíveis.

### RF-51 — Preparação da atividade
Na aba Dados gerais, o cartão "Preparação" lista o que falta (endereço, participantes, segurança, ofícios, pagamentos),
com o estado de cada item e o link para resolver. Só aparece para quem gere a atividade.

### RF-52 — Copiar endereço
Ao lado de "Abrir no Google Maps" e "Abrir no Waze", "Copiar endereço" copia o endereço formatado.

## 7. Requisitos não funcionais

- **RNF-01 Permissão no servidor.** Todo endpoint checa o papel e o vínculo (coordenador, destinatário pelo token,
  financeiro). Nenhuma regra fica só no JS.
- **RNF-02 Custos do Maps.** Chamadas pagas só no servidor, com a chave em Password. Autocomplete com session token,
  mínimo de 3 caracteres e debounce. Os resultados são persistidos em campos (sem `frappe.cache`) e não são buscados
  de novo sem ação explícita. Rate limit nos proxies.
- **RNF-03 Falha externa.** Erros do Maps, da InfinitePay e do Google Docs voltam como dado ("não foi possível buscar
  agora, tente de novo"), sem 500 nem modal genérico do Desk.
- **RNF-04 Idempotência.** O webhook, a abertura e o encerramento podem rodar duas vezes sem duplicar a mensagem, o
  lançamento ou o status.
- **RNF-05 Celular primeiro** na visita técnica, na página do responsável e na página por token. Diálogos viram folha
  inferior abaixo de 640 px, e tabelas viram lista.
- **RNF-06 Design system.** Portal com Basecoat e as macros existentes. Desk com componentes nativos. Nada de
  `<input type="date">` nem `<select>` nativo.
- **RNF-07 Acessibilidade.** Contraste AA, foco visível, rótulos reais, alvos ≥ 44 px no celular, e status por texto
  além da cor.
- **RNF-08 Dados pessoais.** Telefones de escotistas e de participantes aparecem só para quem gere a atividade e para o
  financeiro. A página por token mostra só os dados do destinatário. Prints e mockups usam dados fictícios.
- **RNF-09 Desempenho.** Lista e página sem N+1: participantes, pagamentos e seções vêm em consultas agregadas.
