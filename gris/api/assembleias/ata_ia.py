# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Rascunho da ata por IA (CA-08.4 a CA-08.7) e correção pela revisão guiada.

O pedido grava "Gerando" e enfileira; a task chama o LLM e grava o texto ou um erro
amigável, sem apagar o texto que já existia. Vão para o modelo só nomes, cargos,
horários da sessão, a pauta e as anotações: CPF, telefone e e-mail não saem daqui.

A revisão guiada junta um comentário por [A CONFIRMAR] e um pedido geral; a correção
manda a ata atual com esses comentários e pede que só os trechos apontados mudem. A
versão de antes fica guardada para desfazer.
"""

from __future__ import annotations

import re

import frappe
from frappe import _
from frappe.utils import cint

from gris.api.assembleias import constantes as c
from gris.api.assembleias.ata import (
	carregar_revisao,
	casar_comentarios,
	contar_marcadores,
	dados_da_ata,
	pontos_do_texto,
	sem_assinaturas,
	texto_corrido,
)
from gris.api.assembleias.padroes import configuracoes, data_por_extenso, hora, valores_da_assembleia
from gris.api.assembleias.pagina import _assembleia
from gris.api.assembleias.pessoas import nome_da_pessoa, ocupante_atual
from gris.api.assembleias.textos import substituir

STATUS_GERANDO = "Gerando"
STATUS_CONCLUIDA = "Concluída"
STATUS_FALHOU = "Falhou"

ERRO_GENERICO = (
	"Não foi possível gerar a ata por IA agora. Verifique a configuração do provedor em "
	"Configurações LLM e tente de novo. O texto que já existia foi mantido."
)
ERRO_LIMITE = "O serviço de IA atingiu o limite de uso. Tente de novo em alguns minutos."

# Número que marca, no texto enviado à correção, cada [A CONFIRMAR] comentado.
_RESTO_DE_NUMERO = re.compile(r"⟦\d+⟧\s*")

REGRA_DE_HORARIOS = (
	"Os únicos horários da ata são três: o da primeira convocação (o do edital), o do início "
	"da sessão em segunda convocação e o do término da sessão. NUNCA escreva horário de início "
	"ou de término de item da pauta."
)

REGRA_DE_ESTILO = (
	"ESTILO: redação de ata, formal, direta e simples. Frases curtas, na ordem sujeito, verbo e "
	'complemento, com o verbo conjugado no pretérito perfeito: "o presidente leu o edital", '
	'"a assembleia aprovou o balanço por aclamação", "foram eleitos Fulano e Beltrano". '
	'NÃO use gerúndio: em vez de "tendo sido aprovado", "sendo eleitos", "tendo a mesa '
	'perguntado" ou "não havendo questionamentos", escreva "foi aprovado", "foram eleitos", '
	'"a mesa perguntou" e "não houve questionamentos". Um fato por oração; ligue as orações '
	"com ponto e vírgula ou ponto, sem encadear tudo numa frase só. Sem adjetivos, floreios, "
	'repetições ou expressões como "vale ressaltar" e "cabe destacar". A única exceção é a '
	'abertura fixa do modelo ("não havendo quórum"), que fica como está.'
)

PROMPT_DE_SISTEMA = f"""Você é o(a) secretário(a) de uma Assembleia de Grupo de um grupo escoteiro brasileiro e redige a ata oficial da reunião.

Regras:
1. Siga o MODELO DE ATA fornecido: mesma estrutura, mesmo tom formal e mesma redação dos trechos fixos.
2. Substitua cada marcador [ENTRE COLCHETES] pelos DADOS DA ASSEMBLEIA e pelas ANOTAÇÕES DO SECRETÁRIO.
3. A ata é um TEXTO CORRIDO, num único parágrafo: sem quebras de linha, sem parágrafos separados e sem listas. Cada item da pauta, na ordem, começa com "**Em atendimento ao item N do edital de convocação (TÍTULO DO ITEM)**" e continua na mesma linha do anterior.
4. NUNCA invente votos, nomes, números, decisões ou horários. Se a informação não estiver nos dados nem nas anotações, escreva [A CONFIRMAR: o que falta].
5. Escreva horários e datas por extenso quando o modelo pedir.
6. Responda apenas com o texto da ata, em português, com **negrito** onde o modelo pede. Sem títulos, sem comentários, sem explicações antes ou depois.
7. O REGISTRO DA SESSÃO de cada item (resultado, votos, eleitos e anotações do item) é a fonte principal do parágrafo daquele item. Use os números de votos exatamente como registrados.
8. As ANOTAÇÕES GERAIS trazem fatos fora da pauta, com o horário em que aconteceram: use o horário só para saber em que ponto da ata o fato entra, sem escrevê-lo.
9. {REGRA_DE_HORARIOS} A abertura diz que a reunião foi convocada para o horário da primeira convocação, que não houve quórum, e que ela começou, em segunda convocação, no horário de início da sessão.
10. A ata termina em "redigi e assino a presente ata.". NÃO escreva linhas de assinatura nem nomes depois disso: o documento acrescenta as assinaturas.
11. {REGRA_DE_ESTILO}"""

PROMPT_DE_REVISAO = f"""Você é o(a) secretário(a) de uma Assembleia de Grupo de um grupo escoteiro brasileiro e está corrigindo a ata oficial da reunião depois da revisão.

Você recebe a ATA ATUAL, as CORREÇÕES PONTUAIS, os PEDIDOS GERAIS e, só como referência, o EDITAL DE CONVOCAÇÃO e os DADOS DA ASSEMBLEIA.

Regras:
1. Na ATA ATUAL, cada trecho a corrigir vem marcado com ⟦N⟧ logo antes de um [A CONFIRMAR: …]. Troque o ⟦N⟧ e o [A CONFIRMAR: …] que vem logo depois dele pelo texto que a correção N pede, escrito no ESTILO da regra 11.
2. A correção N é a palavra final de quem revisou sobre aquele trecho: depois dela, o trecho fica FECHADO. NUNCA deixe um [A CONFIRMAR] no lugar de um ⟦N⟧, nem para a parte do que faltava que a correção não menciona: escreva só o que a correção informa e simplesmente omita o resto.
3. Aplique os PEDIDOS GERAIS em toda a ata.
4. Fora disso, mantenha o CONTEÚDO da ata: não acrescente, não tire, não resuma e não reordene fatos, nomes, números ou decisões. A única mudança de redação permitida no resto do texto é a do ESTILO da regra 11: trocar gerúndio por verbo conjugado e partir frase longa, sem mudar o sentido.
5. Todo [A CONFIRMAR: …] sem ⟦N⟧ fica exatamente como está, com o mesmo texto entre os colchetes.
6. NUNCA invente votos, nomes, números, decisões ou horários: use só o que está na correção, nos pedidos gerais e nos dados.
7. {REGRA_DE_HORARIOS} Se a ata atual tiver horário de item da pauta, tire-o.
8. O EDITAL DE CONVOCAÇÃO dá a ordem do dia: o número e o título de cada item e se ele tem deliberação. Use-o para conferir a que item cada trecho se refere. Item SEM deliberação não tem votação: nunca escreva para ele votos, aprovação ou rejeição.
9. A ata é um TEXTO CORRIDO, num único parágrafo, com **negrito** onde já havia. Não escreva os ⟦N⟧ na resposta.
10. Responda apenas com o texto completo da ata corrigida, terminando em "redigi e assino a presente ata.", sem linhas de assinatura, títulos ou comentários.
11. {REGRA_DE_ESTILO}"""


RESULTADO_POR_EXTENSO = {"Eleito": "eleito(a)", "Suplente": "suplente", "Não eleito": "não eleito(a)"}


def _linhas_de_candidatos(name: str) -> list[str]:
	"""Candidaturas e chapas, com o resultado marcado no modo sessão quando houver."""
	linhas = []
	for cargo in (
		c.CARGO_PRESIDENTE_MESA,
		c.CARGO_SECRETARIO_MESA,
		c.CARGO_DELEGADO,
		c.CARGO_COMISSAO_FISCAL,
	):
		candidaturas = frappe.get_all(
			c.DOCTYPE_CANDIDATURA,
			filters={"assembleia": name, "cargo": cargo, "status": "Ativa"},
			fields=["nome", "resultado"],
			order_by="creation asc",
		)
		if candidaturas:
			nomes = ", ".join(
				f"{cand.nome} ({RESULTADO_POR_EXTENSO[cand.resultado]})"
				if cand.resultado in RESULTADO_POR_EXTENSO
				else cand.nome
				for cand in candidaturas
			)
			linhas.append(f"- Candidaturas prévias para {cargo}: {nomes}")
	for i, chapa in enumerate(
		frappe.get_all(
			c.DOCTYPE_CHAPA,
			filters={"assembleia": name, "status": "Ativa"},
			fields=["name", "eleita"],
			order_by="creation asc",
		),
		start=1,
	):
		membros = frappe.get_all(
			"Membro da Chapa", filters={"parent": chapa.name}, fields=["funcao", "nome"], order_by="idx asc"
		)
		descricao = "; ".join(f"{m.funcao}: {m.nome}" for m in membros)
		linhas.append(f"- Chapa {i} para a diretoria{' (ELEITA)' if cint(chapa.eleita) else ''}: {descricao}")
	return linhas


def deliberacao_do_item(item) -> str:
	return "Com deliberação (há votação)" if cint(item.tem_votacao) else "Sem deliberação (não há votação)"


def edital_de_convocacao(doc, valores: dict) -> str:
	"""O edital como foi publicado, com a ordem do dia e o que cada item delibera.

	Sem os links dos formulários e a assinatura: não dizem nada à ata.
	"""
	from gris.api.assembleias.documentos import sem_assinatura_do_edital

	ordem_do_dia = "\n".join(
		f"{i}. {item.titulo} — {deliberacao_do_item(item)}" for i, item in enumerate(doc.pauta, start=1)
	)
	publicacao = f"edital publicado em {valores['data_publicacao']}"
	partes = [
		f"Reunião {valores['tipo_minusculo']} da Assembleia de Grupo, {publicacao}.",
		substituir(doc.edital_texto_topo or "", valores),
		"Ordem do dia:\n" + ordem_do_dia,
		substituir(sem_assinatura_do_edital(doc.edital_texto_rodape), valores),
	]
	return "\n\n".join(parte.strip() for parte in partes if parte and parte.strip())


def registro_do_item(numero: int, item) -> str:
	"""Um item da pauta com o que foi registrado na sessão.

	Sem os horários do item: a ata só leva o início e o término da sessão.
	"""
	partes = [f"{numero}. {item.titulo}", f"   {deliberacao_do_item(item)}"]
	if item.iniciado_em and not cint(item.concluido):
		partes.append("   Não concluído na sessão")
	if item.resultado:
		votos = (cint(item.votos_favor), cint(item.votos_contra), cint(item.votos_abstencao))
		texto_votos = f" ({votos[0]} a favor, {votos[1]} contra, {votos[2]} abstenções)" if any(votos) else ""
		partes.append(f"   Resultado: {item.resultado}{texto_votos}")
	if (item.anotacoes or "").strip():
		partes.append("   Anotações do item: " + " ".join(item.anotacoes.split()))
	return "\n".join(partes)


def dados_da_assembleia(doc, valores: dict) -> list[str]:
	"""As linhas de "DADOS DA ASSEMBLEIA", comuns à geração e à correção."""
	diretoria = []
	for funcao in frappe.get_all(
		"Funcao Voluntario", filters={"diretoria": "Eleita", "ativa": 1}, pluck="name", order_by="name asc"
	):
		ocupante = ocupante_atual(funcao, doc.data)
		if ocupante:
			diretoria.append(f"- {funcao}: {ocupante}")

	assuntos = frappe.get_all(
		c.DOCTYPE_ASSUNTO, filters={"assembleia": doc.name}, pluck="conteudo", order_by="creation asc"
	)
	return [
		f"- Data: {valores['data']}",
		f"- Tipo: reunião {valores['tipo_minusculo']}",
		f"- Local: {doc.local or ''}",
		f"- Primeira convocação (horário do edital): {valores['hora_primeira'] or '[não informado]'}",
		f"- Início da sessão, em segunda convocação: {hora(doc.ata_hora_inicio) or '[não informado]'}",
		f"- Término da sessão: {hora(doc.ata_hora_termino) or '[não informado]'}",
		f"- Edital publicado em: {data_por_extenso(doc.data_publicacao_edital) or '[não informado]'}",
		f"- Presentes pela lista de presença: {cint(doc.ata_presentes) or '[não informado]'}",
		f"- Presidente da mesa: {nome_da_pessoa(doc.presidente_tipo, doc.presidente) or '[não informado]'}",
		f"- Secretário(a) da mesa: {nome_da_pessoa(doc.secretario_tipo, doc.secretario) or '[não informado]'}",
		f"- Vagas de delegado: {cint(doc.vagas_delegados)}",
		*diretoria,
		*_linhas_de_candidatos(doc.name),
		f"- Assuntos gerais enviados pelo formulário: {len(assuntos)}",
		*(f"  - {conteudo}" for conteudo in assuntos),
	]


def montar_prompt(doc, config=None) -> str:
	"""O pedido ao modelo: modelo de ata, dados e anotações."""
	config = config or configuracoes()
	valores = valores_da_assembleia(doc, config)
	# O modelo salvo nas configurações pode ter as linhas de assinatura: o PDF as monta à parte.
	modelo = sem_assinaturas(substituir(config.modelo_ata or c.MODELO_ATA, valores))
	pauta = "\n".join(registro_do_item(i, item) for i, item in enumerate(doc.pauta, start=1))

	return "\n\n".join(
		[
			"MODELO DE ATA:\n" + modelo,
			"DADOS DA ASSEMBLEIA:\n" + "\n".join(dados_da_assembleia(doc, valores)),
			"PAUTA DO EDITAL, COM O REGISTRO DA SESSÃO:\n" + pauta,
			"ANOTAÇÕES GERAIS DO SECRETÁRIO:\n"
			+ ((doc.anotacoes_secretario or "").strip() or "[sem anotações]"),
		]
	)


@frappe.whitelist(methods=["POST"])
def solicitar_ata_ia(name: str, substituir_texto: int | str = 0) -> dict:
	doc = _assembleia(name)
	if doc.ata_status_geracao == STATUS_GERANDO:
		return {**dados_da_ata(doc), "pendente": True}
	if (doc.ata_texto or "").strip() and not cint(substituir_texto):
		# Como dado: a tela pergunta antes de trocar o texto existente (CA-08.6).
		return {"precisa_confirmar": True}
	if not (doc.anotacoes_secretario or "").strip():
		frappe.throw(_("Escreva as anotações do secretário antes de gerar a ata."))

	doc.ata_status_geracao = STATUS_GERANDO
	doc.ata_erro_geracao = ""
	doc.save()
	frappe.enqueue(
		"gris.api.assembleias.ata_ia.gerar_ata",
		queue="long",
		timeout=600,
		enqueue_after_commit=True,
		assembleia=doc.name,
	)
	return {**dados_da_ata(doc), "pendente": True}


@frappe.whitelist()
def status_ata_ia(name: str) -> dict:
	return dados_da_ata(_assembleia(name))


def _chamar_modelo(assembleia: str, system_prompt: str, user_prompt: str) -> str | None:
	"""O texto do modelo, ou None depois de gravar a falha (o texto da ata fica como estava)."""
	from gris.api.llm import gerar_resposta_modelo
	from gris.api.llm.errors import LLMBudgetError, LLMConfigurationError, LLMRequestError

	try:
		return gerar_resposta_modelo(
			system_prompt=system_prompt,
			user_prompt=user_prompt,
			temperature=0.2,
			funcionalidade="ata",
		)
	except (LLMConfigurationError, LLMRequestError) as erro:
		if isinstance(erro, LLMBudgetError):
			mensagem = str(erro)
		else:
			mensagem = ERRO_LIMITE if "429" in str(erro) else ERRO_GENERICO
	except Exception:
		mensagem = ERRO_GENERICO
	frappe.log_error(frappe.get_traceback(), f"Ata por IA: {assembleia}")
	frappe.db.set_value(
		c.DOCTYPE_ASSEMBLEIA,
		assembleia,
		{"ata_status_geracao": STATUS_FALHOU, "ata_erro_geracao": mensagem},
		update_modified=False,
	)
	return None


def _gravar_texto_novo(doc, texto: str) -> None:
	"""Grava a ata nova guardando a anterior para desfazer, e encerra a revisão.

	Sem mexer no `modified`: a tela aberta continua gravando sem acusar conflito.
	"""
	valores = {
		"ata_texto": texto_corrido(_RESTO_DE_NUMERO.sub("", texto)),
		"ata_revisao": "",
		"ata_status_geracao": STATUS_CONCLUIDA,
		"ata_erro_geracao": "",
	}
	if (doc.ata_texto or "").strip():
		valores["ata_texto_anterior"] = doc.ata_texto
	frappe.db.set_value(c.DOCTYPE_ASSEMBLEIA, doc.name, valores, update_modified=False)


def gerar_ata(assembleia: str) -> None:
	"""Task da fila `long`. Grava só os campos da geração, sem passar pelo save.

	Sem commit manual: o worker do Frappe confirma a transação quando o job termina.
	"""
	if not frappe.db.exists(c.DOCTYPE_ASSEMBLEIA, assembleia):
		return
	doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, assembleia)
	texto = _chamar_modelo(assembleia, PROMPT_DE_SISTEMA, montar_prompt(doc))
	if texto is not None:
		_gravar_texto_novo(doc, texto)


# --------------------------------------------------------------------------------------
# Revisão guiada
# --------------------------------------------------------------------------------------


def correcoes_da_revisao(doc) -> tuple[str, list[str], str]:
	"""A ata com os [A CONFIRMAR] comentados numerados, as correções e o pedido geral.

	Os comentários casam com os marcadores que ainda estão no texto (ver
	`ata.casar_comentarios`); ponto corrigido à mão já não tem marcador e fica de fora.
	"""
	texto = doc.ata_texto or ""
	revisao = carregar_revisao(doc.ata_revisao)
	# Casa com todos os pontos guardados, como a tela faz, e só depois filtra os comentados:
	# assim, com dois marcadores iguais, o comentário fica no mesmo que a tela mostrou.
	guardados = [p for p in revisao.get("pontos") or [] if isinstance(p, dict)]
	pontos = pontos_do_texto(texto)
	casados = casar_comentarios(pontos, guardados)

	partes, correcoes, cursor = [], [], 0
	for ponto, comentado in zip(pontos, casados, strict=True):
		# Ignorado: o [A CONFIRMAR] fica como está e a IA não mexe nele.
		if (
			not comentado
			or cint(comentado.get("ignorado"))
			or not (comentado.get("comentario") or "").strip()
		):
			continue
		numero = len(correcoes) + 1
		partes.append(texto[cursor : ponto["inicio"]])
		partes.append(f"⟦{numero}⟧")
		cursor = ponto["inicio"]
		oque = ponto["oque"] or "trecho a confirmar"
		correcoes.append(
			f"{numero}. Faltava: {oque}. Correção (fecha o trecho ⟦{numero}⟧): "
			+ " ".join(comentado["comentario"].split())
		)
	partes.append(texto[cursor:])
	return "".join(partes), correcoes, (revisao.get("geral") or "").strip()


def montar_prompt_de_revisao(doc, config=None) -> str:
	config = config or configuracoes()
	valores = valores_da_assembleia(doc, config)
	ata, correcoes, geral = correcoes_da_revisao(doc)
	return "\n\n".join(
		[
			"ATA ATUAL:\n" + ata,
			"CORREÇÕES PONTUAIS:\n" + ("\n".join(correcoes) or "[nenhuma]"),
			"PEDIDOS GERAIS:\n" + (geral or "[nenhum]"),
			"EDITAL DE CONVOCAÇÃO (referência):\n" + edital_de_convocacao(doc, valores),
			"DADOS DA ASSEMBLEIA (referência):\n" + "\n".join(dados_da_assembleia(doc, valores)),
		]
	)


@frappe.whitelist(methods=["POST"])
def solicitar_revisao_ia(name: str) -> dict:
	"""Fecha a revisão guiada: a IA corrige a ata atual com os comentários."""
	doc = _assembleia(name)
	if doc.ata_status_geracao == STATUS_GERANDO:
		return {**dados_da_ata(doc), "pendente": True}
	if not (doc.ata_texto or "").strip():
		frappe.throw(_("Gere ou escreva o texto da ata antes de revisar."))
	_ata, correcoes, geral = correcoes_da_revisao(doc)
	if not correcoes and not geral:
		frappe.throw(_("Escreva ao menos um comentário ou um pedido geral para a IA corrigir a ata."))

	doc.ata_status_geracao = STATUS_GERANDO
	doc.ata_erro_geracao = ""
	doc.save()
	frappe.enqueue(
		"gris.api.assembleias.ata_ia.revisar_ata",
		queue="long",
		timeout=600,
		enqueue_after_commit=True,
		assembleia=doc.name,
	)
	return {**dados_da_ata(doc), "pendente": True}


def revisar_ata(assembleia: str) -> None:
	"""Task da fila `long`: corrige a ata. Na falha, texto e comentários ficam como estavam."""
	if not frappe.db.exists(c.DOCTYPE_ASSEMBLEIA, assembleia):
		return
	doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, assembleia)
	texto = _chamar_modelo(assembleia, PROMPT_DE_REVISAO, montar_prompt_de_revisao(doc))
	if texto is not None:
		_gravar_texto_novo(doc, texto)


@frappe.whitelist(methods=["POST"])
def restaurar_versao_anterior(name: str) -> dict:
	"""Troca a ata pela versão de antes da última geração; chamar de novo refaz."""
	from gris.api.assembleias.pagina import assinaturas_das_secoes

	doc = _assembleia(name)
	if doc.ata_status_geracao == STATUS_GERANDO:
		frappe.throw(_("Espere a geração da ata terminar."))
	if not (doc.ata_texto_anterior or "").strip():
		frappe.throw(_("Não há versão anterior da ata."))
	doc.ata_texto, doc.ata_texto_anterior = doc.ata_texto_anterior, doc.ata_texto or ""
	doc.save()
	return {**dados_da_ata(doc), "assinaturas": assinaturas_das_secoes(doc)}


__all__ = [
	"contar_marcadores",
	"gerar_ata",
	"montar_prompt",
	"montar_prompt_de_revisao",
	"restaurar_versao_anterior",
	"revisar_ata",
	"solicitar_ata_ia",
	"solicitar_revisao_ia",
	"status_ata_ia",
]
