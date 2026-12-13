# Mensagens de WhatsApp — Atividades

> Spec: [spec.md](spec.md) (RF-35 a RF-38). Os textos ficam editáveis em `Configuracoes de Atividades`, com
> `{variáveis}` de um dicionário fechado. Formatação do WhatsApp: `*negrito*`. Link sempre do Gris, nunca da InfinitePay.

## 1. Abertura do pagamento (`msg_abertura_pagamento`)

Destinatário: o responsável (participante da categoria Beneficiário, qualquer que seja a idade) ou o próprio adulto
(todo associado que não é Beneficiário). **Uma mensagem por destinatário**, com
todos os jovens dele na atividade.

```text
Olá, {nome_destinatario}! 👋

O pagamento da atividade *{atividade}* já está liberado no Gris.

📅 {quando}
📍 {local}

{lista_participantes}

Pague até *{limite}* por este link:
{link}

Qualquer dúvida, fale com {coordenador} ({telefone_coordenador}).
```

`{lista_participantes}` (um por linha): `• {nome} — R$ {valor}`. Isentos aparecem como `• {nome} — isento`. Se todos
estiverem isentos, a mensagem não é enviada.

> Emojis só nas mensagens de WhatsApp, onde já são o padrão das mensagens da recepção. Na interface, nunca.

## 2. Participante incluído depois (`msg_participante_incluido`)

Enviada quando alguém é incluído manualmente com a janela aberta.

```text
Olá, {nome_destinatario}!

{nome_participante} foi incluído(a) na atividade *{atividade}* ({quando}).

Valor: R$ {valor}. Pague até *{limite}* por este link:
{link}
```

## 3. Encerramento — grupo do financeiro (`msg_encerramento_financeiro`)

```text
💰 *Pagamentos encerrados — {atividade}*

Período: {inicio_pagamento} a {limite}
Arrecadado: *R$ {arrecadado}*
Pagaram: {pagos} de {cobrados} ({isentos} isentos)

Valor a disponibilizar para a atividade: *R$ {arrecadado}*
Coordenação: {coordenadores}

Registrar repasse e finalizar: {link_financeiro}
```

## Variáveis

| Variável | Origem |
|---|---|
| `nome_destinatario` | Primeiro nome do responsável ou do adulto |
| `atividade` | `Calendario.atividade` |
| `quando` | `consulta.quando()` (ex.: "sáb, 14/03 a dom, 15/03") |
| `local` | `local` + cidade |
| `limite`, `inicio_pagamento` | `dd/mm às HHhMM` |
| `link` | `/atividade/pagar/<token>` absoluto |
| `coordenador`, `telefone_coordenador`, `coordenadores` | Primeiro coordenador / todos |
| `arrecadado`, `pagos`, `cobrados`, `isentos` | Totais agregados |
| `link_financeiro` | `/financeiro/atividades` absoluto |

## Registro

`Log de Mensagem` com `assunto` ("Atividade — abertura do pagamento", "Atividade — inclusão", "Atividade — encerramento"),
`destinatario_tipo` ("Responsável do associado", "Associado" ou "Grupo do financeiro") e `referencia` (`Financeiro da Atividade`).
