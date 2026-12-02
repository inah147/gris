# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Aba Ata: os campos e o que a tela recebe (RF-08).

A gravação automática passa por `pagina.salvar_campos`, a mesma fila da página: duas
filas disputariam o `modified` e acusariam conflito uma da outra (CA-08.3).
"""

from __future__ import annotations

import hashlib
import json
import re

import frappe
from frappe import _
from frappe.utils import cint, get_time

from gris.api.assembleias.padroes import hora
from gris.api.assembleias.pessoas import juntar_pessoa, separar_pessoa

# Prefixo comum de "[A CONFIRMAR: …]" e da forma curta "[A CONFIRM: …]" que o modelo às vezes usa.
MARCADOR_A_CONFIRMAR = "[A CONFIRM"
CAMPOS_DE_TEXTO = ("anotacoes_secretario", "ata_texto")
CAMPOS_DE_HORA = ("ata_hora_inicio", "ata_hora_termino")
CAMPOS_DE_PESSOA = ("presidente", "secretario")
LIMITE_DE_TEXTO = 100_000

# Revisão guiada: um comentário por [A CONFIRMAR] e um pedido geral no fim.
LIMITE_DE_PONTOS = 200
LIMITE_DE_COMENTARIO = 5_000
LIMITE_DE_TRECHO = 500
# Quanto do texto antes do marcador entra na chave do ponto.
TAMANHO_DA_CHAVE = 40

# Mesma regra do JS da página: aceita também a forma curta "[A CONFIRM: …]".
_MARCADOR = re.compile(r"\[A CONFIRM(?:AR)?:?\s*([^\]]*)\]")


# Linha de assinatura: cinco ou mais "_", inclusive escapados ("\\_") como o editor grava.
_LINHA_DE_ASSINATURA = re.compile(r"(?:\\?_){5,}")


def sem_assinaturas(texto: str | None) -> str:
	"""Corta as linhas de assinatura do fim do texto: no PDF elas vêm num bloco próprio,
	com os nomes da mesa e do diretor presidente."""
	texto = texto or ""
	achado = _LINHA_DE_ASSINATURA.search(texto)
	return texto[: achado.start()].rstrip() if achado else texto


def texto_corrido(texto: str | None) -> str:
	"""A ata é um texto corrido: um parágrafo só, sem quebras de linha nem listas.

	Tira as linhas de assinatura e os marcadores de lista do começo das linhas e junta
	tudo com um espaço.
	"""
	linhas = []
	for linha in sem_assinaturas(texto).splitlines():
		linha = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", linha).strip()
		if linha:
			linhas.append(linha)
	return " ".join(" ".join(linhas).split())


def assinatura(*partes) -> str:
	"""Impressão digital curta de um conteúdo, para saber se ele mudou em outra janela."""
	bruto = json.dumps(partes, ensure_ascii=False, default=str, sort_keys=True)
	return hashlib.sha1(bruto.encode()).hexdigest()[:16]


def assinatura_da_ata(doc) -> str:
	return assinatura(doc.ata_texto or "")


def contar_marcadores(texto: str | None) -> int:
	return (texto or "").count(MARCADOR_A_CONFIRMAR)


def _normalizar(texto: str) -> str:
	return " ".join(re.sub(r"[*_#>\\]", "", texto or "").split())


def chave_do_ponto(oque: str, antes: str) -> str:
	"""Identidade de um [A CONFIRMAR] que sobrevive a edições em outros trechos da ata:
	o que falta + o fim do texto logo antes dele. O JS da página usa a mesma regra."""
	return f"{_normalizar(oque).lower()}|{_normalizar(antes)[-TAMANHO_DA_CHAVE:].lower()}"


def pontos_do_texto(texto: str | None) -> list[dict]:
	"""Os [A CONFIRMAR] da ata, na ordem, com o trecho em volta e a posição no texto."""
	texto = texto or ""
	pontos = []
	for achado in _MARCADOR.finditer(texto):
		antes = _normalizar(texto[max(0, achado.start() - 120) : achado.start()])
		depois = _normalizar(texto[achado.end() : achado.end() + 120])
		oque = achado.group(1).strip()
		pontos.append(
			{
				"chave": chave_do_ponto(oque, antes),
				"oque": oque,
				"antes": antes,
				"depois": depois,
				"inicio": achado.start(),
				"fim": achado.end(),
			}
		)
	return pontos


def casar_comentarios(pontos: list[dict], comentados: list[dict]) -> list[dict | None]:
	"""Para cada ponto do texto, o comentário da revisão que fala dele (ou None).

	Primeiro pela chave exata; o que sobrar, pelo mesmo "o que falta", na ordem. Assim uma
	edição logo antes do marcador não solta o comentário. O JS da página casa igual.
	"""
	livres = list(comentados)
	casados: list[dict | None] = [None] * len(pontos)
	for i, ponto in enumerate(pontos):
		for j, comentado in enumerate(livres):
			if comentado.get("chave") == ponto["chave"]:
				casados[i] = livres.pop(j)
				break
	for i, ponto in enumerate(pontos):
		if casados[i] is not None:
			continue
		alvo = _normalizar(ponto["oque"]).lower()
		for j, comentado in enumerate(livres):
			if _normalizar(comentado.get("oque") or "").lower() == alvo:
				casados[i] = livres.pop(j)
				break
	return casados


def carregar_revisao(bruto: str | None) -> dict:
	"""A revisão gravada; vazia se não houver ou se o JSON estiver quebrado."""
	try:
		dados = json.loads(bruto) if bruto else {}
	except (TypeError, ValueError):
		dados = {}
	return dados if isinstance(dados, dict) else {}


def _texto_limitado(valor, limite: int, rotulo: str) -> str:
	texto = str(valor or "")
	if len(texto) > limite:
		frappe.throw(_("{0} passou do limite de {1} caracteres.").format(rotulo, limite))
	return texto


def normalizar_revisao(valor) -> str:
	"""Valida a revisão que a tela manda e devolve o JSON a gravar ("" quando vazia)."""
	if valor in (None, "", {}):
		return ""
	if isinstance(valor, str):
		try:
			valor = json.loads(valor)
		except ValueError:
			frappe.throw(_("Revisão da ata inválida."))
	if not isinstance(valor, dict) or not isinstance(valor.get("pontos") or [], list):
		frappe.throw(_("Revisão da ata inválida."))
	pontos = valor.get("pontos") or []
	if len(pontos) > LIMITE_DE_PONTOS:
		frappe.throw(_("A revisão tem pontos demais."))
	limpos = []
	for ponto in pontos:
		if not isinstance(ponto, dict):
			frappe.throw(_("Revisão da ata inválida."))
		limpos.append(
			{
				"chave": _texto_limitado(ponto.get("chave"), LIMITE_DE_TRECHO * 2, _("O ponto")),
				"oque": _texto_limitado(ponto.get("oque"), LIMITE_DE_TRECHO, _("O ponto")),
				"antes": _texto_limitado(ponto.get("antes"), LIMITE_DE_TRECHO, _("O trecho")),
				"depois": _texto_limitado(ponto.get("depois"), LIMITE_DE_TRECHO, _("O trecho")),
				"comentario": _texto_limitado(
					ponto.get("comentario"), LIMITE_DE_COMENTARIO, _("O comentário")
				),
				# Ignorado: sai da revisão, mas o [A CONFIRMAR] continua no texto.
				"ignorado": 1 if cint(ponto.get("ignorado")) else 0,
			}
		)
	return json.dumps(
		{
			"pontos": limpos,
			"geral": _texto_limitado(valor.get("geral"), LIMITE_DE_COMENTARIO, _("O pedido geral")),
			"atual": max(cint(valor.get("atual")), 0),
		},
		ensure_ascii=False,
	)


def dados_da_ata(doc) -> dict:
	return {
		"modified": str(doc.modified),
		"hora_inicio": hora(doc.ata_hora_inicio),
		"hora_termino": hora(doc.ata_hora_termino),
		"presentes": cint(doc.ata_presentes) or None,
		"presidente": juntar_pessoa(doc.presidente_tipo, doc.presidente),
		"secretario": juntar_pessoa(doc.secretario_tipo, doc.secretario),
		"anotacoes": doc.anotacoes_secretario or "",
		"texto": doc.ata_texto or "",
		"marcadores": contar_marcadores(doc.ata_texto),
		"assinatura_texto": assinatura_da_ata(doc),
		"status_geracao": doc.ata_status_geracao or "",
		"erro_geracao": doc.ata_erro_geracao or "",
		"doc_link": doc.ata_doc_link or "",
		"pdf_link": doc.ata_pdf_link or "",
		"revisao": carregar_revisao(doc.ata_revisao),
		"tem_versao_anterior": bool((doc.ata_texto_anterior or "").strip()),
	}


def aplicar_campos(doc, campos: dict) -> None:
	"""Só os campos da aba; o resto do payload é ignorado."""
	for campo in CAMPOS_DE_TEXTO:
		if campo in campos:
			texto = str(campos[campo] or "")
			if len(texto) > LIMITE_DE_TEXTO:
				frappe.throw(_("O texto passou do limite de {0} caracteres.").format(LIMITE_DE_TEXTO))
			doc.set(campo, texto)
	for campo in CAMPOS_DE_HORA:
		if campo in campos:
			valor = campos[campo]
			try:
				doc.set(campo, get_time(valor).strftime("%H:%M:%S") if valor else None)
			except Exception:
				frappe.throw(_("Horário inválido: {0}.").format(valor))
	if "ata_revisao" in campos:
		doc.ata_revisao = normalizar_revisao(campos["ata_revisao"])
	if "ata_presentes" in campos:
		doc.ata_presentes = max(cint(campos["ata_presentes"]), 0)
	for campo in CAMPOS_DE_PESSOA:
		if campo in campos:
			tipo, name = separar_pessoa(campos[campo])
			doc.set(f"{campo}_tipo", tipo or None)
			doc.set(campo, name or None)
