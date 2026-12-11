# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Ofício da atividade no Google Docs (RF-26), no padrão de `assembleia_drive`.

Copia o Google Doc do papel timbrado (`Configuracoes de Comunicacao.link_papel_timbrado`)
para a pasta dos ofícios (`Configuracoes de Atividades.pasta_oficios_drive`) e escreve o
conteúdo pela Docs API com `assembleia_drive.escrever_conteudo`. O Doc fica na pasta,
editável; o Gris guarda só o link.

Falha de configuração ou do Google vira `ErroDoGoogle` com a mensagem para a pessoa: o
endpoint devolve isso como dado (RNF-03), sem 500 nem modal.
"""

from __future__ import annotations

import frappe
from frappe import _
from googleapiclient.errors import HttpError

from gris.api.google_workspace.access_manager import _execute_with_retry, _get_google_drive_service
from gris.api.google_workspace.assembleia_drive import escrever_conteudo, link_do_doc
from gris.api.google_workspace.festa_drive import extract_drive_folder_id
from gris.api.google_workspace.recepcao_drive import _get_docs_service, extract_google_doc_id

DOCTYPE_COMUNICACAO = "Configuracoes de Comunicacao"
DOCTYPE_ATIVIDADES = "Configuracoes de Atividades"


class ErroDoGoogle(frappe.ValidationError):
	"""Mensagem pronta para mostrar: configuração faltando ou o Google recusou."""


def mensagem_do_google(erro: HttpError) -> str:
	status = getattr(getattr(erro, "resp", None), "status", None)
	if status == 404:
		return _(
			"O papel timbrado ou a pasta dos ofícios não foram encontrados no Drive. "
			"Confira os links em Configurações de Comunicação e Configurações de Atividades."
		)
	if status == 403:
		return _(
			"A service account não tem acesso ao papel timbrado ou à pasta dos ofícios. "
			"Compartilhe os dois com o e-mail da service account."
		)
	return _("O Google não respondeu como esperado. Tente de novo em alguns minutos.")


def _timbrado_id() -> str:
	link = frappe.db.get_single_value(DOCTYPE_COMUNICACAO, "link_papel_timbrado") or ""
	timbrado = extract_google_doc_id(link)
	if not timbrado:
		raise ErroDoGoogle(
			_("Cadastre o link do papel timbrado (Google Docs) em Configurações de Comunicação.")
		)
	return timbrado


def _pasta_id() -> str:
	valor = (frappe.db.get_singles_dict(DOCTYPE_ATIVIDADES).get("pasta_oficios_drive") or "").strip()
	pasta = extract_drive_folder_id(valor) or valor
	if not pasta:
		raise ErroDoGoogle(_("Escolha a pasta dos ofícios no Drive em Configurações de Atividades, no Desk."))
	return pasta


def gerar_documento(nome: str, markdown: str) -> str:
	"""Cria o Doc na pasta dos ofícios a partir do timbrado e devolve o link de edição."""
	timbrado = _timbrado_id()
	pasta = _pasta_id()
	drive = _get_google_drive_service()
	docs = _get_docs_service()
	try:
		copia = _execute_with_retry(
			lambda: (
				drive.files()
				.copy(
					fileId=timbrado,
					body={"name": nome, "parents": [pasta]},
					fields="id",
					supportsAllDrives=True,
				)
				.execute()
			)
		)
		documento_id = (copia or {}).get("id") or ""
		if not documento_id:
			raise ErroDoGoogle(_("Não foi possível copiar o papel timbrado."))
		escrever_conteudo(docs, documento_id, markdown)
	except HttpError as erro:
		frappe.log_error(frappe.get_traceback(), f"Ofício no Google Docs ({nome})")
		raise ErroDoGoogle(mensagem_do_google(erro)) from erro
	return link_do_doc(documento_id)
