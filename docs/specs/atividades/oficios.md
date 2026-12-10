# Modelos de ofício

> Spec: [spec.md](spec.md) (RF-24 a RF-26). Semeados por patch em `Modelo de Oficio`, editáveis no Desk por quem gere o
> calendário. Markdown restrito, com `{variáveis}`. O cabeçalho (logo, nome e numeral da UEL, CNPJ e endereço) e a
> assinatura vêm do layout, não do corpo.

## Variáveis disponíveis

| Variável | Automático a partir de | Editável |
|---|---|---|
| `{numero}` | Sequencial `NNN/AAAA` ao exportar | Não |
| `{cidade_data}` | Cidade da sede + data de hoje por extenso | Sim |
| `{destinatario_nome}`, `{destinatario_cargo}`, `{destinatario_orgao}` | Padrão do modelo ou vazio | Sim |
| `{nome_uel}`, `{numeral_uel}`, `{cnpj_uel}` | `Definicao da UEL` | Não |
| `{atividade}` | `Calendario.atividade` | Sim |
| `{data_inicio}`, `{data_fim}`, `{periodo}` | `inicio`/`termino` por extenso | Sim |
| `{horario_inicio}`, `{horario_fim}` | `inicio`/`termino` | Sim |
| `{local}`, `{endereco}` | `local`, `endereco` | Sim |
| `{qtd_criancas}`, `{qtd_adultos}`, `{qtd_total}` | Participantes não removidos (menor de 18 = criança) | Sim |
| `{secoes}` | Seções da atividade | Sim |
| `{responsavel_nome}`, `{responsavel_telefone}` | Primeiro coordenador | Sim |
| `{assinante_nome}`, `{assinante_cargo}` | Diretor-presidente em exercício (como nas assembleias) | Sim |
| `{texto_adicional}` | Livre | Sim |

## 1. Acampamento

```markdown
**Ofício nº {numero}**

{cidade_data}

Ao(À) Sr(a). {destinatario_nome}
{destinatario_cargo} — {destinatario_orgao}

**Assunto: comunicação de acampamento escoteiro**

Prezado(a) senhor(a),

O {nome_uel} — {numeral_uel}, inscrito no CNPJ {cnpj_uel}, vem comunicar a realização do acampamento
**{atividade}**, no período de {periodo}, com início às {horario_inicio} e término às {horario_fim}, no local
{local}, situado em {endereco}.

Participarão da atividade {qtd_criancas} crianças e jovens e {qtd_adultos} adultos voluntários, num total de
{qtd_total} pessoas, das seções {secoes}. O responsável pela atividade é {responsavel_nome}, telefone
{responsavel_telefone}.

{texto_adicional}

Colocamo-nos à disposição para quaisquer esclarecimentos.

Atenciosamente,
```

## 2. Excursão / passeio

Mesmo corpo, com o assunto **"comunicação de excursão escoteira"** e o primeiro parágrafo "vem comunicar a realização
da excursão **{atividade}**, em {periodo}, com saída às {horario_inicio} e retorno previsto às {horario_fim}, com
destino a {local} ({endereco})".

## 3. Uso de espaço público

Assunto **"solicitação de uso de espaço público"**. Primeiro parágrafo: "vem solicitar autorização para utilizar o
espaço **{local}**, situado em {endereco}, em {periodo}, das {horario_inicio} às {horario_fim}, para a realização da
atividade escoteira **{atividade}**". Segundo parágrafo: participantes e responsável, como no acampamento. Fecha com
"Comprometemo-nos a zelar pelo espaço e a devolvê-lo nas mesmas condições em que o recebermos".

## 4. Comunicação a autoridades (polícia, guarda municipal, conselho tutelar)

Assunto **"comunicação de atividade com crianças e adolescentes"**. Informa atividade, período, local, número de
participantes e responsável, e pede "ciência e, se possível, apoio de ronda no local e horários indicados".
