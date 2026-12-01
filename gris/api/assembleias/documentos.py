# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Conteúdo dos documentos da assembleia em markdown restrito (RF-06, RF-07, RF-11).

O markdown é a fonte única: vira HTML na pré-visualização do portal e requests da Docs
API no papel timbrado. Só usa o que o conversor entende: `#`/`##` (títulos), parágrafos,
`**negrito**`, `_itálico_`, listas `1.` e `-` e tabelas `|`.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint

from gris.api.assembleias import constantes as c
from gris.api.assembleias.ata import sem_assinaturas, texto_corrido
from gris.api.assembleias.formularios import LINK_NO_EDITAL, formularios_da_assembleia
from gris.api.assembleias.padroes import configuracoes, valores_da_assembleia
from gris.api.assembleias.textos import substituir


def linhas_de_link(doc, config) -> list[str]:
	"""Frase de abertura e um item por formulário previsto na pauta (CA-06.3).

	Sem nenhum formulário previsto, o bloco não aparece.
	"""
	itens = []
	for formulario in formularios_da_assembleia(doc, config):
		if not formulario["previsto"]:
			continue
		rotulo, texto = LINK_NO_EDITAL[formulario["chave"]]
		itens.append(
			substituir(
				c.LINHA_LINK_EDITAL,
				{"rotulo": rotulo, "texto": texto, "link": formulario["link"], "prazo": formulario["prazo"]},
			)
		)
	return [c.INTRO_LINKS_EDITAL, *itens] if itens else []


def sem_assinatura_do_edital(texto: str | None) -> str:
	"""Tira a assinatura do fim do texto do edital: a linha de sublinhado, ou o parágrafo
	final com `{diretor_presidente}`. O documento acrescenta a assinatura num bloco próprio."""
	texto = sem_assinaturas(texto).rstrip()
	paragrafos = texto.split("\n\n")
	if paragrafos and "{diretor_presidente}" in paragrafos[-1]:
		paragrafos.pop()
	return "\n\n".join(paragrafos).rstrip()


def bloco_de_assinatura_do_edital(valores: dict) -> str:
	return f"@@assinaturas: {_celula(valores.get('diretor_presidente') or '')}|Diretor(a) Presidente"


def markdown_para_previa(markdown: str) -> str:
	"""O bloco de assinaturas vira HTML na prévia da tela (no documento, vira tabela e
	parágrafos centralizados)."""
	from frappe.utils import escape_html

	from gris.utils.docs_conteudo import LINHA_DE_ASSINATURA, blocos

	saida = []
	for linha in markdown.split("\n"):
		if not linha.startswith("@@assinaturas:"):
			saida.append(linha)
			continue
		pessoas = blocos(linha)[0]["pessoas"]
		celulas = "".join(
			f"<p>{LINHA_DE_ASSINATURA}<br>{escape_html(p['nome'])}<br>{escape_html(p['cargo'])}</p>"
			for p in pessoas
		)
		saida.append(f'<div class="asm-previa-assinaturas">{celulas}</div>')
	return "\n".join(saida)


def conteudo_do_edital(doc, config=None) -> str:
	config = config or configuracoes()
	valores = valores_da_assembleia(doc, config)
	partes = [
		f"# REUNIÃO {valores['tipo']} DA ASSEMBLEIA DE GRUPO",
		"## EDITAL DE CONVOCAÇÃO",
		substituir(doc.edital_texto_topo or "", valores),
		"\n".join(f"{i}. {item.titulo}" for i, item in enumerate(doc.pauta, start=1)),
	]
	if doc.edital_incluir_links:
		linhas = linhas_de_link(doc, config)
		if linhas:
			# A abertura é um parágrafo; os itens, uma lista só com marcador.
			partes.append(linhas[0])
			partes.append("\n".join(linhas[1:]))
	partes.append(substituir(sem_assinatura_do_edital(doc.edital_texto_rodape), valores))
	partes.append(bloco_de_assinatura_do_edital(valores))
	return "\n\n".join(parte.strip() for parte in partes if parte and parte.strip())


ROTULO_DA_COLUNA_REPRESENTANTE = {
	c.LINHA_JOVEM_REPRESENTADO: "Responsável:<br>______________________",
	c.LINHA_EQUIPE: "Representante:<br>______________________",
}
# Quem vota por si: um traço deixa claro que ninguém representa.
SEM_REPRESENTANTE = "—"


def _celula(texto: str) -> str:
	"""Texto seguro dentro de uma célula de tabela markdown."""
	return " ".join(str(texto or "").replace("|", "/").split())


def conteudo_da_lista(doc, config=None) -> str:
	"""Lista de presença em retrato: Nome | Representado por | Assinatura (CA-07.6)."""
	from gris.api.assembleias.votantes import totais

	config = config or configuracoes()
	valores = valores_da_assembleia(doc, config)
	linhas = [
		{"nome": v.nome, "tipo_linha": v.tipo_linha, "removido": v.removido}
		for v in doc.votantes
		if not v.removido
	]
	linhas.sort(key=lambda linha: (linha["nome"] or "").casefold())
	t = totais(linhas)
	tabela = ["| Nome | Representado por | Assinatura |", "| --- | --- | --- |"]
	for linha in linhas:
		nome = _celula(linha["nome"])
		if linha["tipo_linha"] == c.LINHA_JOVEM_REPRESENTADO:
			nome = f"{nome}<br>_representado por seu responsável legal_"
		representante = ROTULO_DA_COLUNA_REPRESENTANTE.get(linha["tipo_linha"], SEM_REPRESENTANTE)
		tabela.append(f"| {nome} | {representante} |  |")
	uel = " - ".join(parte for parte in (valores["nome_uel"], valores["numeral"]) if parte)
	return "\n\n".join(
		parte
		for parte in [
			"# LISTA DE PRESENÇA",
			f"## {uel}" if uel else "",
			f"## REUNIÃO {valores['tipo']} DA ASSEMBLEIA DE GRUPO — {valores['data_curta']}",
			f"{t['total']} com direito a voto. Maioria absoluta para a primeira convocação: {t['maioria_absoluta']}.",
			"\n".join(tabela),
		]
		if parte
	)


def bloco_de_assinaturas_da_ata(doc, valores: dict) -> str:
	"""Presidente e secretário da assembleia lado a lado, o diretor presidente embaixo."""
	from gris.api.assembleias.pessoas import nome_da_pessoa

	pessoas = (
		(nome_da_pessoa(doc.presidente_tipo, doc.presidente), "Presidente da Assembleia"),
		(nome_da_pessoa(doc.secretario_tipo, doc.secretario), "Secretário(a) da Assembleia"),
		(valores.get("diretor_presidente") or "", "Diretor(a) Presidente"),
	)
	return "@@assinaturas: " + " || ".join(f"{_celula(nome or '')}|{cargo}" for nome, cargo in pessoas)


def conteudo_da_ata(doc, config=None) -> str:
	config = config or configuracoes()
	valores = valores_da_assembleia(doc, config)
	return "\n\n".join(
		[
			f"# ATA DA REUNIÃO {valores['tipo']} DA ASSEMBLEIA DE GRUPO",
			# A ata é texto corrido, mesmo que alguém tenha quebrado linha ao editar.
			texto_corrido(doc.ata_texto),
			bloco_de_assinaturas_da_ata(doc, valores),
		]
	)


# --------------------------------------------------------------------------------------
# Endpoints
# --------------------------------------------------------------------------------------


def _responder_pdf(nome: str, conteudo: bytes) -> None:
	frappe.local.response.filename = f"{frappe.scrub(nome)}.pdf"
	frappe.local.response.filecontent = conteudo
	frappe.local.response.type = "pdf"


def gerar_edital_final(doc) -> bytes:
	from gris.api.google_workspace.assembleia_drive import gerar_documento

	return gerar_documento(doc.name, "edital", conteudo_do_edital(doc), final=True)


@frappe.whitelist(methods=["POST"])
def baixar_pdf(name: str, tipo: str) -> None:
	"""PDF no timbrado de edital, lista de presença ou ata (RF-11).

	Com o edital publicado, devolve sempre o PDF final; se ele ainda não existir (o Drive
	falhou na publicação), gera agora.
	"""
	from gris.api.assembleias.pagina import _assembleia
	from gris.api.google_workspace.assembleia_drive import baixar_pdf_existente, gerar_documento

	doc = _assembleia(name)
	if tipo == "edital":
		if cint(doc.edital_publicado):
			conteudo = (
				baixar_pdf_existente(doc.edital_pdf_link)
				if _edital_final_gerado(doc)
				else gerar_edital_final(doc)
			)
		else:
			conteudo = gerar_documento(doc.name, "edital", conteudo_do_edital(doc))
		_responder_pdf(f"edital-{doc.name}", conteudo)
		return
	if tipo == "lista":
		if not [v for v in doc.votantes if not v.removido]:
			frappe.throw(_("Gere a lista de presença antes de exportar."))
		_responder_pdf(
			f"lista-de-presenca-{doc.name}", gerar_documento(doc.name, "lista", conteudo_da_lista(doc))
		)
		return
	if tipo == "ata":
		if not (doc.ata_texto or "").strip():
			frappe.throw(_("Escreva ou gere o texto da ata antes de gerar o PDF."))
		_responder_pdf(f"ata-{doc.name}", gerar_documento(doc.name, "ata", conteudo_da_ata(doc)))
		return
	frappe.throw(_("Documento inválido."))


def _edital_final_gerado(doc) -> bool:
	"""O PDF final é gravado nos mesmos campos do rascunho, marcado por `edital_final_gerado`."""
	return bool(doc.edital_pdf_link and cint(doc.edital_final_gerado))


@frappe.whitelist(methods=["POST"])
def criar_pasta(name: str) -> dict:
	"""Botão "Criar pasta no Drive" da Visão Geral (CA-11.2)."""
	from googleapiclient.errors import HttpError

	from gris.api.assembleias.pagina import _assembleia
	from gris.api.google_workspace.assembleia_drive import criar_pasta_assembleia, mensagem_do_google

	doc = _assembleia(name)
	try:
		link = criar_pasta_assembleia(doc.name)
	except HttpError as erro:
		frappe.throw(mensagem_do_google(erro))
	erro = frappe.db.get_value(c.DOCTYPE_ASSEMBLEIA, doc.name, "pasta_drive_erro") or ""
	return {"link": link, "erro": "" if link else erro}
