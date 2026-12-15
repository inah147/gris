"""Folha do ofício (prévia = PDF), PDF pelo WeasyPrint e texto para o Google Docs.

Tudo parte de um "documento": as partes já em texto final (`composicao.compor` no rascunho,
ou o `documento_emitido` congelado na emissão). A folha nunca lê modelo, atividade ou
configuração por conta própria: o emitido sai igual para sempre.
"""

from __future__ import annotations

import base64
import io
import os
import re
from urllib.parse import quote

import frappe
from frappe.utils import cstr, escape_html

DOCTYPE = "Oficio"
_TEMPLATE_FOLHA = "templates/includes/oficios/folha.html"
_TEMPLATE_PDF = "templates/pages/oficio_pdf.html"

# Mesmo inline de `gris.utils.docs_conteudo` (o Google Docs entende o mesmo markdown).
_INLINE = re.compile(
	r"\*\*(?P<negrito>.+?)\*\*"
	r"|(?<![\w_])_(?P<italico>[^_\n]+?)_(?![\w_])"
	r"|\[(?P<texto>[^\]\n]+)\]\((?P<url>[^)\s]+)\)"
)
_MARCA_DE_FALTA = re.compile(r"\[completar[^\]]*\]", re.IGNORECASE)


# ------------------------------------------------------------------ UEL


def dados_da_uel() -> dict:
	"""Nome, numeral, CNPJ, endereço e cidade da UEL para o cabeçalho e o local e data."""
	uel = frappe.db.get_singles_dict("Definicao da UEL")
	regiao = cstr(uel.get("regiao") or uel.get("uf")).strip()
	numeral = cstr(uel.get("numeral")).strip()
	if numeral and numeral != "0" and regiao:
		numeral = f"{numeral}/{regiao}"
	endereco = ", ".join(p for p in (cstr(uel.get("rua")).strip(), cstr(uel.get("numero")).strip()) if p)
	if cstr(uel.get("bairro")).strip():
		endereco = f"{endereco} \u2013 {uel.bairro.strip()}" if endereco else uel.bairro.strip()
	cidade = cstr(uel.get("cidade")).strip()
	cidade_uf = f"{cidade} \u2013 {cstr(uel.get('uf')).strip()}" if cidade and uel.get("uf") else cidade
	cnpj = cstr(uel.get("cnpj")).strip()
	dados = " · ".join(p for p in (cnpj and f"CNPJ {cnpj}", endereco, cidade_uf) if p)
	return {
		"nome": cstr(uel.get("nome_da_uel")).strip(),
		"numeral": numeral if numeral != "0" else "",
		"cnpj": cnpj,
		"endereco": endereco,
		"cidade": cidade,
		"cidade_uf": cidade_uf,
		"dados": dados,
	}


def _logo_da_tela() -> str:
	"""URL do logo da UEL para a prévia (o PDF embute a imagem: `_logo_data_uri`)."""
	logo = cstr(frappe.db.get_single_value("Definicao da UEL", "logo")).strip()
	return quote(logo, safe="/:") if logo.startswith("/files/") else ""


def _logo_data_uri() -> str:
	"""Logo da UEL em data-URI (o PDF não busca nada fora). Sem logo, vazio."""
	from gris.festas.utils.convite_qr import _carregar_logo

	try:
		logo = _carregar_logo()
	except Exception:
		frappe.log_error(message=frappe.get_traceback(), title="Logo do ofício")
		return ""
	if logo is None:
		return ""
	buf = io.BytesIO()
	logo.save(buf, format="PNG")
	return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


# ------------------------------------------------------------------ markdown → HTML


def _texto_html(texto: str) -> str:
	partes = re.split(r"<br\s*/?>|\n", texto)
	html = "<br>".join(escape_html(p) for p in partes)
	return _MARCA_DE_FALTA.sub(lambda m: f'<mark class="ofc-falta">{m.group(0)}</mark>', html)


def inline_html(texto: str) -> str:
	"""`**negrito**`, `_itálico_` e `[texto](https://…)` em HTML, com todo o resto escapado."""
	saida, posicao = [], 0
	for m in _INLINE.finditer(texto):
		saida.append(_texto_html(texto[posicao : m.start()]))
		if m.group("negrito") is not None:
			saida.append(f"<strong>{inline_html(m.group('negrito'))}</strong>")
		elif m.group("italico") is not None:
			saida.append(f"<em>{inline_html(m.group('italico'))}</em>")
		else:
			url = m.group("url")
			rotulo = _texto_html(m.group("texto"))
			if url.startswith(("https://", "http://")):
				saida.append(f'<a href="{escape_html(url)}">{rotulo}</a>')
			else:
				saida.append(rotulo)
		posicao = m.end()
	saida.append(_texto_html(texto[posicao:]))
	return "".join(saida)


def markdown_para_html(markdown: str) -> str:
	"""O markdown restrito do Google Docs (`docs_conteudo.blocos`) em HTML seguro."""
	from gris.utils.docs_conteudo import blocos

	html: list[str] = []
	for bloco in blocos(markdown or ""):
		if bloco["tipo"] == "tabela":
			corpo = []
			for i, linha in enumerate(bloco["linhas"]):
				celula = "th" if i == 0 else "td"
				corpo.append(
					"<tr>" + "".join(f"<{celula}>{inline_html(c)}</{celula}>" for c in linha) + "</tr>"
				)
			html.append(f'<table class="ofc-tabela">{"".join(corpo)}</table>')
			continue
		if bloco["tipo"] == "assinaturas":
			continue  # assinaturas vêm do bloco próprio da folha
		lista_aberta = None
		for paragrafo in bloco["paragrafos"]:
			lista = paragrafo.get("lista")
			if lista != lista_aberta:
				if lista_aberta:
					html.append("</ol>" if lista_aberta == "numerada" else "</ul>")
				if lista:
					html.append("<ol>" if lista == "numerada" else "<ul>")
				lista_aberta = lista
			conteudo = inline_html(paragrafo["texto"])
			if lista:
				html.append(f"<li>{conteudo}</li>")
			elif paragrafo["estilo"] == "titulo1":
				html.append(f'<p class="ofc-titulo">{conteudo}</p>')
			elif paragrafo["estilo"] == "titulo2":
				html.append(f'<p class="ofc-subtitulo">{conteudo}</p>')
			else:
				html.append(f"<p>{conteudo}</p>")
		if lista_aberta:
			html.append("</ol>" if lista_aberta == "numerada" else "</ul>")
	return "\n".join(html)


# ------------------------------------------------------------------ folha, PDF, Docs


def html_da_folha(doc: dict, uel: dict | None = None, para_pdf: bool = False) -> str:
	"""A folha do ofício a partir das partes finais (`doc`).

	``doc``: numero, local_data, enderecamento, assunto, saudacao, corpo (markdown),
	encerramento, signatarios [{nome, cargo}], anexos [nomes].
	"""
	uel = uel or doc.get("uel") or dados_da_uel()
	# Template fixo do app; o texto do usuário entra só como valor, já escapado.
	return frappe.render_template(  # nosemgrep
		_TEMPLATE_FOLHA,
		{
			"uel": uel,
			"logo": _logo_data_uri() if para_pdf else _logo_da_tela(),
			"doc": doc,
			"corpo_html": markdown_para_html(doc.get("corpo") or ""),
		},
	)


def titulo_do_arquivo(doc: dict) -> str:
	numero = cstr(doc.get("numero")).replace("/", "-")
	assunto = cstr(doc.get("assunto")).strip()
	return f"Ofício {numero} - {assunto}"[:120]


def nome_do_pdf(doc: dict) -> str:
	numero = cstr(doc.get("numero")).replace("/", "-")
	return f"oficio-{frappe.scrub(numero)}-{frappe.scrub(cstr(doc.get('assunto')))[:50]}.pdf"


def _render_pdf_html(doc: dict) -> str:
	uel = doc.get("uel") or dados_da_uel()
	folha = html_da_folha(doc, uel=uel, para_pdf=True)
	caminho = os.path.join(frappe.get_app_path("gris"), _TEMPLATE_PDF)
	# Caminho fixo do módulo (constante acima), nunca vem de entrada do usuário.
	with open(caminho, encoding="utf-8") as fh:  # nosemgrep
		return frappe.render_template(  # nosemgrep
			fh.read(),
			{
				"folha": folha,
				"numero": cstr(doc.get("numero")).replace('"', "'"),
				"uel_nome": cstr(uel.get("nome")).replace('"', "'"),
				"titulo": titulo_do_arquivo(doc),
			},
		)


def gerar_pdf(doc: dict) -> bytes:
	from weasyprint import HTML

	from gris.api.atividades.seguranca import _url_fetcher

	base_url = frappe.get_app_path("gris", "public") + os.sep
	return HTML(string=_render_pdf_html(doc), base_url=base_url, url_fetcher=_url_fetcher).write_pdf()


def guardar_pdf(oficio: str, doc: dict, conteudo: bytes) -> str:
	"""Um PDF por ofício, privado: o novo substitui o anterior. Devolve a URL."""
	antigos = frappe.get_all(
		"File",
		filters={"attached_to_doctype": DOCTYPE, "attached_to_name": oficio, "attached_to_field": "pdf"},
		pluck="name",
	)
	arquivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": nome_do_pdf(doc),
			"attached_to_doctype": DOCTYPE,
			"attached_to_name": oficio,
			"attached_to_field": "pdf",
			"is_private": 1,
			"content": conteudo,
		}
	)
	# O acesso ao arquivo é conferido em `api.baixar_pdf`, não pelo DocType File.
	arquivo.save(ignore_permissions=True)
	for antigo in antigos:
		frappe.delete_doc("File", antigo, ignore_permissions=True, force=True)
	frappe.db.set_value(DOCTYPE, oficio, "pdf", arquivo.file_url, update_modified=False)
	return arquivo.file_url


def _celula(texto) -> str:
	return " ".join(cstr(texto).replace("|", "/").split())


def markdown_do_google(doc: dict) -> str:
	"""O ofício inteiro em markdown restrito, para o Google Docs (o timbrado traz o cabeçalho)."""
	partes = [
		f"**Ofício nº {doc.get('numero')}**",
		cstr(doc.get("local_data")),
		cstr(doc.get("enderecamento")).replace("\n", "<br>"),
		f"**Assunto:** {doc.get('assunto')}",
		cstr(doc.get("saudacao")),
		cstr(doc.get("corpo")),
		cstr(doc.get("encerramento")),
	]
	assinaturas = " || ".join(
		f"{_celula(s.get('nome'))}|{_celula(s.get('cargo'))}" for s in doc.get("signatarios") or []
	)
	if assinaturas:
		partes.append(f"@@assinaturas: {assinaturas}")
	if doc.get("anexos"):
		partes.append(f"**Anexos:** {'; '.join(doc['anexos'])}.")
	return "\n\n".join(p for p in partes if p.strip())
