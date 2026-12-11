"""Os quatro modelos de ofício semeados pelo patch `semear_modelos_de_oficio`.

Depois de semeados, os modelos são editados no Desk (`Modelo de Oficio`): o patch só cria o
que ainda não existe e nunca sobrescreve um texto mexido pela gestão.
"""

from __future__ import annotations

_ABERTURA = """**Ofício nº {numero}**

{cidade_data}

Ao(À) Sr(a). {destinatario_nome}
{destinatario_cargo} — {destinatario_orgao}

**Assunto: {assunto}**

Prezado(a) senhor(a),"""

_PARTICIPANTES = (
	"Participarão da atividade {qtd_criancas} crianças e jovens e {qtd_adultos} adultos voluntários, "
	"num total de {qtd_total} pessoas, das seções {secoes}. O responsável pela atividade é "
	"{responsavel_nome}, telefone {responsavel_telefone}."
)

_FECHO = """{texto_adicional}

Colocamo-nos à disposição para quaisquer esclarecimentos.

Atenciosamente,"""


def _corpo(assunto: str, *paragrafos: str) -> str:
	return "\n\n".join([_ABERTURA.replace("{assunto}", assunto), *paragrafos, _FECHO])


MODELOS = [
	{
		"titulo": "Acampamento",
		"icone": "tent",
		"ordem": 1,
		"descricao": "Comunica o acampamento: período, local, participantes e responsável.",
		"destinatario_padrao": "",
		"corpo": _corpo(
			"comunicação de acampamento escoteiro",
			"O {nome_uel} — {numeral_uel}, inscrito no CNPJ {cnpj_uel}, vem comunicar a realização do "
			"acampamento **{atividade}**, no período de {periodo}, com início às {horario_inicio} e término às "
			"{horario_fim}, no local {local}, situado em {endereco}.",
			_PARTICIPANTES,
		),
	},
	{
		"titulo": "Excursão / passeio",
		"icone": "bus",
		"ordem": 2,
		"descricao": "Saída e retorno no mesmo dia ou viagem curta.",
		"destinatario_padrao": "",
		"corpo": _corpo(
			"comunicação de excursão escoteira",
			"O {nome_uel} — {numeral_uel}, inscrito no CNPJ {cnpj_uel}, vem comunicar a realização da excursão "
			"**{atividade}**, em {periodo}, com saída às {horario_inicio} e retorno previsto às {horario_fim}, "
			"com destino a {local} ({endereco}).",
			_PARTICIPANTES,
		),
	},
	{
		"titulo": "Uso de espaço público",
		"icone": "trees",
		"ordem": 3,
		"descricao": "Pede autorização para usar praça, parque ou ginásio.",
		"destinatario_padrao": "",
		"corpo": _corpo(
			"solicitação de uso de espaço público",
			"O {nome_uel} — {numeral_uel}, inscrito no CNPJ {cnpj_uel}, vem solicitar autorização para utilizar "
			"o espaço **{local}**, situado em {endereco}, em {periodo}, das {horario_inicio} às {horario_fim}, "
			"para a realização da atividade escoteira **{atividade}**.",
			_PARTICIPANTES,
			"Comprometemo-nos a zelar pelo espaço e a devolvê-lo nas mesmas condições em que o recebermos.",
		),
	},
	{
		"titulo": "Comunicação a autoridades",
		"icone": "shield-check",
		"ordem": 4,
		"descricao": "Avisa polícia, guarda municipal ou conselho tutelar e pede apoio.",
		"destinatario_padrao": "",
		"corpo": _corpo(
			"comunicação de atividade com crianças e adolescentes",
			"O {nome_uel} — {numeral_uel}, inscrito no CNPJ {cnpj_uel}, vem comunicar a realização da atividade "
			"escoteira **{atividade}**, em {periodo}, das {horario_inicio} às {horario_fim}, no local {local}, "
			"situado em {endereco}.",
			_PARTICIPANTES,
			"Solicitamos ciência e, se possível, apoio de ronda no local e horários indicados.",
		),
	},
]
