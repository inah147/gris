"""Endpoints dos ofícios (portal /administracao/oficios).

Toda chamada confere a permissão no servidor (`permissoes`) antes de ler ou gravar; as
regras de texto e de ciclo estão em `composicao` e `ciclo`. Os erros de validação voltam
como 417 com a mensagem para a pessoa (a tela lê `_server_messages`).
"""

from __future__ import annotations

import json

import frappe
from frappe import _

from gris.api.oficios import ciclo

_DADOS_INVALIDOS = "Dados do ofício inválidos."


def _dados(dados) -> dict:
	if isinstance(dados, str):
		try:
			dados = json.loads(dados or "{}")
		except ValueError:
			frappe.throw(_(_DADOS_INVALIDOS))
	if not isinstance(dados, dict):
		frappe.throw(_(_DADOS_INVALIDOS))
	for chave in ("campos", "destinatario"):
		if dados.get(chave) is not None and not isinstance(dados.get(chave), dict):
			frappe.throw(_(_DADOS_INVALIDOS))
	if dados.get("signatarios") is not None and not isinstance(dados.get("signatarios"), list):
		frappe.throw(_(_DADOS_INVALIDOS))
	return dados


def _estado_do(doc) -> dict:
	return ciclo.estado(doc)


@frappe.whitelist(methods=["POST"])
def montar(dados: str | dict) -> dict:
	"""Campos, partes e folha para o que está na tela, sem gravar."""
	doc, rascunho = ciclo.preparar(_dados(dados))
	if doc and doc.status in ciclo.CONGELADOS:
		return ciclo.estado(doc)
	return ciclo.estado(doc, rascunho)


@frappe.whitelist(methods=["POST"])
def salvar(dados: str | dict) -> dict:
	return _estado_do(ciclo.salvar(_dados(dados)))


@frappe.whitelist(methods=["POST"])
def pedir_revisao(dados: str | dict) -> dict:
	return _estado_do(ciclo.pedir_revisao(_dados(dados)))


@frappe.whitelist(methods=["POST"])
def voltar_ao_rascunho(oficio: str) -> dict:
	return _estado_do(ciclo.voltar_ao_rascunho(oficio))


@frappe.whitelist(methods=["POST"])
def emitir(dados: str | dict) -> dict:
	return _estado_do(ciclo.emitir(_dados(dados)))


@frappe.whitelist(methods=["POST"])
def marcar_enviado(oficio: str) -> dict:
	return _estado_do(ciclo.marcar_enviado(oficio))


@frappe.whitelist(methods=["POST"])
def cancelar(oficio: str, motivo: str = "") -> dict:
	return _estado_do(ciclo.cancelar(oficio, motivo))


@frappe.whitelist(methods=["POST"])
def excluir(oficio: str) -> dict:
	ciclo.excluir(oficio)
	return {"ok": True, "url": ciclo.ROTA}


@frappe.whitelist(methods=["POST"])
def duplicar(oficio: str) -> dict:
	doc = ciclo.duplicar(oficio)
	return {"ok": True, "oficio": doc.name, "url": f"{ciclo.ROTA}/{doc.name}"}


@frappe.whitelist(methods=["GET"])
def baixar_pdf(oficio: str) -> None:
	nome, conteudo = ciclo.pdf_do_oficio(oficio)
	frappe.local.response.filename = nome
	frappe.local.response.filecontent = conteudo
	frappe.local.response.type = "pdf"


@frappe.whitelist(methods=["POST"])
def exportar_google_docs(oficio: str) -> dict:
	"""Cópia editável no Google Docs, na pasta dos ofícios. Falha do Google volta como dado."""
	import hashlib

	from gris.api.google_workspace import oficio_drive
	from gris.api.oficios import documento

	doc = ciclo.carregar(oficio)
	if doc.status not in ciclo.CONGELADOS or not doc.documento_emitido:
		frappe.throw(_("A cópia no Google Docs existe depois da emissão."))
	congelado = json.loads(doc.documento_emitido)
	markdown = documento.markdown_do_google(congelado)
	assinatura = hashlib.sha256(markdown.encode()).hexdigest()
	if doc.google_doc_url and doc.google_doc_hash == assinatura:
		return {"ok": True, "google_doc_url": doc.google_doc_url, "reaproveitado": True}
	try:
		url = oficio_drive.gerar_documento(documento.titulo_do_arquivo(congelado), markdown)
	except oficio_drive.ErroDoGoogle as erro:
		return {"ok": False, "erro": str(erro)}
	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Ofício {doc.name} no Google Docs")
		return {"ok": False, "erro": _("Não foi possível criar o documento no Google agora. Tente de novo.")}
	frappe.db.set_value(
		ciclo.DOCTYPE, doc.name, {"google_doc_url": url, "google_doc_hash": assinatura}, update_modified=False
	)
	return {"ok": True, "google_doc_url": url, "reaproveitado": False}


@frappe.whitelist(methods=["POST"])
def anexar(oficio: str) -> dict:
	"""Anexo enviado como multipart (campo ``arquivo``)."""
	arquivo = frappe.request.files.get("arquivo") if frappe.request and frappe.request.files else None
	if not arquivo:
		frappe.throw(_("Escolha o arquivo para anexar."))
	conteudo = arquivo.stream.read(ciclo.LIMITE_ANEXO + 1)
	return _estado_do(ciclo.anexar(oficio, arquivo.filename, conteudo))


@frappe.whitelist(methods=["POST"])
def remover_anexo(oficio: str, arquivo: str) -> dict:
	return _estado_do(ciclo.remover_anexo(oficio, arquivo))


@frappe.whitelist(methods=["POST"])
def assistir(acao: str, dados: str | dict, trecho: str = "") -> dict:
	"""Pede uma sugestão ao assistente de redação; a tela acompanha por `status_da_sugestao`."""
	from gris.api.oficios import assistente

	return assistente.assistir(acao, _dados(dados), trecho or "")


@frappe.whitelist(methods=["GET", "POST"])
def status_da_sugestao(nome: str) -> dict:
	from gris.api.oficios import assistente

	return assistente.status(nome)


@frappe.whitelist(methods=["GET"])
def baixar_anexo(oficio: str, arquivo: str) -> None:
	nome, conteudo = ciclo.conteudo_do_anexo(oficio, arquivo)
	frappe.local.response.filename = nome
	frappe.local.response.filecontent = conteudo
	frappe.local.response.type = "download"
