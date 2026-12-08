# WhatsApp pela API oficial da Meta (festas e contribuições)

Desde dezembro de 2026, as mensagens de **festas** e de **contribuições** saem pela WhatsApp Cloud API, a API oficial da Meta. O resto do GRIS continua na Evolution API (número ligado por QR code): recepção, grupos, assembleias, sugestões, acessos, calendário e vencimento de registro.

| O quê | Onde no código |
|---|---|
| Transporte, nomes e variáveis dos modelos | `gris/utils/whatsapp_meta.py` (`MODELOS`) |
| Entrada na fila (`enviar_modelo`) | `gris/utils/whatsapp.py` |
| Fila da Meta (`drenar_fila_meta`, a cada minuto) | `gris/utils/whatsapp_fila.py` |
| Webhook de status (entregue, lida, falhou) | `gris/api/whatsapp_meta_webhook.py` |
| Configuração | DocType **Configuracoes WhatsApp**, seção "API oficial da Meta" |

## Como funciona

- A empresa só pode **começar** uma conversa com um **modelo (template) aprovado** no WhatsApp Manager. Todas as mensagens de festas e contribuições são assim. O GRIS usa os nomes fixos da tabela abaixo; um modelo com outro nome, outro idioma ou outras variáveis é recusado (erro 132001/132000) e a linha fica "Falhou" no Log de Mensagem.
- Cada mensagem entra no **Log de Mensagem** com `Provedor = Meta` e `Tipo de envio = Modelo`. O campo **Conteúdo** guarda o texto legível, para a ficha e para conferência.
- A fila da Meta **não tem intervalos nem tetos**, que só existem para proteger o número da Evolution. Ela respeita apenas a janela de horário (`Começa a enviar às` / `Para de enviar às`, padrão 8h–20h). Quando a Meta responde com limite de envio, a mensagem volta para a fila e é tentada de novo.
- O PDF do convite vai como **cabeçalho de documento** do modelo. Se o PDF for recusado, sai no lugar o modelo só com o link (`gris_festa_convite_link*` ou `gris_festa_lembrete_link`).
- Entregue, lida e falha chegam pelo **webhook**. Número sem WhatsApp (erro 131026) só aparece aí: a linha fica "Erro na entrega", a cobrança do mês perde o carimbo de envio (o job tenta de novo no dia seguinte) e o convite do convidado volta a "Erro".

## Passo a passo na Meta

1. **App e conta.** Em developers.facebook.com, crie um app do tipo *Business* e adicione o produto **WhatsApp**. Ligue o app à conta do WhatsApp Business (WABA) do grupo, no Business Manager.
2. **Número.** Em WhatsApp Manager > Phone numbers, adicione e verifique o número.
   - O número não pode estar ativo no aplicativo WhatsApp comum.
   - Use um número diferente do que está na Evolution. Os demais módulos continuam nele.
3. **Token permanente.** Em Business Settings > Users > System users:
   - crie um usuário do sistema (Admin);
   - atribua a ele o app e a WABA;
   - gere um token sem expiração com as permissões `whatsapp_business_messaging` e `whatsapp_business_management`.
4. **Webhook.** No app, em WhatsApp > Configuration:
   - **Callback URL**: `https://<domínio do GRIS>/api/method/gris.api.whatsapp_meta_webhook.webhook`;
   - **Verify token**: o mesmo texto do campo *Token de verificação do webhook*;
   - depois de verificar, assine o campo **messages**.
5. **App secret.** Em App settings > Basic, copie o *App secret* para o campo de mesmo nome. Ele confere a assinatura `X-Hub-Signature-256` de cada aviso; aviso sem assinatura válida é recusado com 403.
6. **Modelos.** Cadastre os modelos abaixo em WhatsApp Manager > Message templates, todos com:
   - categoria **Utility**;
   - idioma **Portuguese (BR)** (`pt_BR`);
   - tipo de variável **Name** (variáveis nomeadas).

   Copie o corpo exatamente como está aqui. Quebras de linha e emojis podem mudar, mas o nome do modelo e o nome das variáveis não.
7. **GRIS.** Em Configuracoes WhatsApp, preencha *Phone number ID*, *WhatsApp Business Account ID*, *Token de acesso*, *App secret* e *Token de verificação*. Marque **Habilitar API oficial da Meta**. A versão da Graph API (padrão `v23.0`) e o idioma (padrão `pt_BR`) só mudam se a Meta pedir.
8. **Contato público.** Se os convites devem apontar para o novo número, atualize o *Telefone de contato (WhatsApp)*: é ele que vai no link `wa.me` dos e-mails de convite.

### Limites da Meta

- Um negócio **não verificado** só conversa com **250 pessoas diferentes por dia** iniciando a conversa. O lembrete da festa e as cobranças do dia 1 passam disso, então faça a **verificação do negócio** no Business Manager antes de ligar a integração. Com ela, o limite sobe para 1.000 e depois cresce sozinho com a qualidade do número.
- Mensagens que passam do limite voltam para a fila e expiram no prazo de cada uma (72 h; 10 dias para cobranças; o início da festa para o lembrete).
- A Meta cobra por modelo entregue. Modelos Utility enviados enquanto a conversa está aberta (24 h depois de a pessoa responder) não são cobrados. Consulte a tabela de preços da Meta para o Brasil.

## Modelos

As variáveis nunca chegam vazias nem com quebra de linha: o GRIS troca quebras por ` · ` e usa `-` no lugar do vazio. Nenhum corpo começa ou termina com variável, regra da Meta.

### Contribuições

**`gris_contribuicao_disponivel`**: cobrança do mês. Variáveis: `nome`, `detalhe_valor`, `link`.

```
Olá! A contribuição mensal de {{nome}} está disponível.

{{detalhe_valor}}

Pague e acompanhe o mês a mês pelo link:
{{link}}

O pagamento é confirmado automaticamente. Se já tiver pago, pode ignorar esta mensagem.
```
Exemplos: `nome` = Maria Silva · `detalhe_valor` = Pagando até 10/12/2026: R$ 60,00 (desconto de R$ 10,00). Depois do vencimento: R$ 70,00. · `link` = https://gris.exemplo.org/contribuicao/abc123

**`gris_contribuicao_vence_hoje`**: aviso no dia do vencimento. Variáveis: `nome`, `detalhe_valor`, `link`.

```
Olá! A contribuição mensal de {{nome}} vence hoje.

{{detalhe_valor}}

Pague pelo link:
{{link}}

Se já tiver pago, pode ignorar esta mensagem.
```
Exemplos: `detalhe_valor` = Pagando hoje, você ainda tem R$ 10,00 de desconto. Valor com desconto: R$ 60,00.

**`gris_contribuicao_vencida`**: dia seguinte ao vencimento. Variáveis: `nome`, `valor`, `link`.

```
Olá! A contribuição mensal de {{nome}} venceu ontem e segue em aberto.

Valor: {{valor}}

Pague pelo link:
{{link}}

Se já tiver pago, pode ignorar esta mensagem.
```

**`gris_contribuicao_lembrete`**: lembrete semanal. Variáveis: `nome`, `valor`, `link`.

```
Olá! Lembrete: a contribuição mensal de {{nome}} segue em aberto.

Valor: {{valor}}

Pague pelo link:
{{link}}

Se já tiver pago, pode ignorar esta mensagem.
```

**`gris_contribuicao_confirmada`**: pagamento recebido. Variáveis: `nome`, `competencias`, `valor`, `link`.

```
Olá! Recebemos o pagamento da contribuição mensal de {{nome}}. Obrigado!

Competência: {{competencias}}
Valor: {{valor}}

Veja o mês a mês e o comprovante:
{{link}}

Obrigado por contribuir com o grupo!
```
Exemplos: `competencias` = 11/2026, 12/2026 · `valor` = R$ 120,00

### Festas: compra e convites

**`gris_festa_compra_confirmada`**: pagamento confirmado, cada convidado recebe o próprio convite. Variáveis: `nome`, `quantidade`, `festa`, `link`.

```
Olá, {{nome}}!

Recebemos o pagamento da sua compra de {{quantidade}} convite(s) para {{festa}}.

Cada convidado vai receber o próprio convite em PDF no WhatsApp e no e-mail informados na compra. Para entrar na festa, cada convidado precisará apresentar o convite, combinado?!

Aqui está a confirmação de sua compra: {{link}}

Nos vemos na festa! 🎉
```

**`gris_festa_compra_confirmada_pagador`**: pagamento confirmado, o pagador recebe todos os convites. Variáveis: `nome`, `quantidade`, `festa`, `email`, `link`.

```
Olá, {{nome}}!

Recebemos o pagamento da sua compra de {{quantidade}} convite(s) para {{festa}}.

Em seguida você vai receber aqui no WhatsApp os convites em PDF, um para cada convidado. Eles também vão para o e-mail {{email}}.

Para entrar na festa você precisará apresentar os convites. Não se esqueça de salvá-los em um lugar de fácil acesso, combinado?!

Aqui está a confirmação de sua compra: {{link}}

Nos vemos na festa! 🎉
```
Exemplo: `email` = cai***@gmail.com

**`gris_festa_convite_pdf`**: cabeçalho **Document**, convite enviado ao próprio convidado. Variáveis: `nome`, `festa`, `detalhes`, `link`.

```
Olá, {{nome}}! 🎉
Um convite para *{{festa}}* foi comprado em seu nome.

{{detalhes}}

Apresente o QR code deste PDF na entrada da festa.

Se o arquivo não abrir, veja o QR code em:
{{link}}
(confirme com os 4 últimos dígitos deste WhatsApp)
```
Exemplos: `detalhes` = 📅 sábado, 20/06/2026 · 19h às 23h · 🎟️ Inteira · `link` = https://gris.exemplo.org/convite/AB12CD

**`gris_festa_convite_pdf_pagador`**: cabeçalho **Document**, um PDF por convidado enviado ao pagador. Variáveis: `convidado`, `festa`, `detalhes`, `link`.

```
🎟️ *Convite de {{convidado}}*
{{festa}}
{{detalhes}}

Apresente o QR code deste PDF na entrada da festa.

Se o arquivo não abrir, veja o QR code em:
{{link}}
(confirme com os 4 últimos dígitos deste WhatsApp)
```

**`gris_festa_convite_link`**: sem PDF, usado quando o PDF não gera ou é recusado. Variáveis: `nome`, `festa`, `detalhes`, `link`.

```
Olá, {{nome}}! 🎉
Um convite para *{{festa}}* foi comprado em seu nome.

{{detalhes}}

Para ver o QR code e apresentar na entrada da festa, acesse:
{{link}}
(confirme com os 4 últimos dígitos deste WhatsApp)
```

**`gris_festa_convite_link_pagador`**: sem PDF, modo "pagador recebe todos". Variáveis: `convidado`, `festa`, `detalhes`, `link`.

```
🎟️ *Convite de {{convidado}}*
{{festa}}
{{detalhes}}

Para ver o QR code e apresentar na entrada da festa, acesse:
{{link}}
(confirme com os 4 últimos dígitos deste WhatsApp)
```

**`gris_festa_falha_convites`**: aviso ao coordenador da portaria quando o e-mail de convites falha. Variáveis: `pedido`, `festa`, `falhas`.

```
[GRIS] Falha ao enviar os QR codes do pedido {{pedido}} ({{festa}}).

Convidados com erro: {{falhas}}

Confira o pedido na tela da festa e reenvie os convites.
```
Exemplo: `falhas` = Ana Souza (ana@exemplo.com): SMTP recusou o endereço

### Festas: lembrete

**`gris_festa_lembrete`**: lembrete sem convite anexado (o comprador cujos convidados receberam os próprios convites). Variáveis: `nome`, `festa`, `quando`, `complemento`.

```
Oi, {{nome}}!

Passando para te lembrar que a festa {{festa}} {{quando}}! {{complemento}}

Te esperamos lá para se divertir com a gente ❤️
```
Exemplos: `quando` = é amanhã (20/06), às 19:00 · `complemento` = Os convites dos seus convidados foram enviados para: Dora - dor***@gmail.com | 21*******66; Enzo - enz***@gmail.com.

**`gris_festa_lembrete_pdf`**: cabeçalho **Document**, mesmo corpo de `gris_festa_lembrete`, com o primeiro convite anexado. Variáveis: `nome`, `festa`, `quando`, `complemento`. Exemplo de `complemento`: Para facilitar, aqui está seu convite.

**`gris_festa_convite_adicional`**: cabeçalho **Document**, demais convites do mesmo número. Variáveis: `convidado`, `festa`.

```
🎟️ Convite de {{convidado}} para a festa {{festa}}. Apresente o QR code deste PDF na entrada.
```

**`gris_festa_lembrete_link`**: lembrete sem PDF, quando o arquivo não gera ou é recusado. Variáveis: `convidado`, `festa`, `quando`, `link`.

```
Lembrete: a festa {{festa}} {{quando}}!

Veja o QR code do convite de {{convidado}} em:
{{link}}
(confirme com os 4 últimos dígitos deste WhatsApp)
```

### Festas: avaliação

**`gris_festa_avaliacao_equipe`**: convite à equipe para avaliar a festa. Variáveis: `nome`, `festa`, `link`.

```
Oi, {{nome}}!

Chegou o momento de avaliar a festa *{{festa}}*! Para isso, basta acessar o link abaixo e preencher sua avaliação:
{{link}}

Este é o mesmo link enviado por e-mail, então não precisa responder duas vezes, combinado?

Obrigado por contribuir para melhorar nossas festas!
```

**`gris_festa_avaliacao_equipe_lembrete`**: lembrete à equipe. Variáveis: `nome`, `festa`, `link`.

```
Oi, {{nome}}!

Este é um lembrete para avaliar a festa *{{festa}}*. Acesse o link para preencher sua avaliação:
{{link}}

Obrigado por contribuir para melhorar nossas festas!
```

**`gris_festa_avaliacao_convidado`**: pesquisa aos convidados que entraram na festa. Variáveis: `festa`, `link`.

```
Olá! Ficamos muito felizes em ter recebido você na festa *{{festa}}*! 🎉

Gostaríamos muito de saber a sua opinião sobre como foi. É bem rapidinho, é só acessar o link abaixo:
{{link}}

Muito obrigado por contribuir para melhorarmos nossas festas!
```
A Meta costuma classificar pesquisa de satisfação como **Marketing**, que custa mais e exige que a pessoa não tenha bloqueado mensagens de marketing. Se ela recategorizar o modelo, aceite: o nome e as variáveis continuam os mesmos.

## Conferir se está funcionando

1. No Log de Mensagem, filtre por **Provedor = Meta**:
   - "Na fila" que não anda dentro da janela: veja o resumo do job `drenar_fila_meta` no Scheduled Job Log;
   - "Falhou" com "Modelo recusado pela Meta": nome, idioma ou variáveis do modelo diferentes deste documento;
   - "Enviada" com entrega presa em "Aguardando confirmação": o webhook não está chegando. Confira a URL, a assinatura do campo `messages` e o *App secret*.
2. **Último envio pela Meta em** e **Último erro**, em Configuracoes WhatsApp, mostram o desfecho mais recente.
