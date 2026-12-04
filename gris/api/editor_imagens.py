"""Imagens no editor de texto rico do portal (`gris.editor`, Quill).

A imagem não vai dentro do texto (base64 deixaria o campo com megabytes): sobe por
`enviar_imagem` como arquivo privado, e o texto guarda só a URL `/private/files/…`.

Arquivo privado só abre para o dono ou para quem lê o documento a que está anexado
(`frappe.core.doctype.file.file.has_permission`). No upload o registro pode nem existir
ainda (sugestão, tarefa ou reunião novas), então a imagem nasce solta, visível só para
quem enviou; o hook `vincular_imagens_do_texto` anexa ao registro quando ele é gravado
com a URL no texto. Só entra arquivo do próprio usuário e ainda solto: citar a URL de um
arquivo alheio não dá acesso a ele.
"""

from __future__ import annotations

import io
import re

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

# Antes de redimensionar: o navegador já reduz, isto é a trava para quem chama direto.
LIMITE_DE_ENVIO = 10 * 1024 * 1024
MAIOR_LADO = 1600
FORMATOS_ACEITOS = {"PNG", "JPEG", "WEBP", "GIF", "BMP"}

# Campos (e tabelas filhas) que aceitam imagem do editor, por DocType.
CAMPOS_COM_IMAGEM: dict[str, list[str | tuple[str, list[str]]]] = {
	"Sugestao ou Problema": ["descricao"],
	"Gestao de Tarefas": ["observacoes"],
	"Projeto": [("reunioes", ["pauta", "ata"])],
}

URL_PRIVADA = re.compile(r"/private/files/[^\s\"'()<>]+")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60 * 60)
def enviar_imagem() -> dict[str, str]:
	"""Recebe uma imagem (campo `file`), regrava em WebP sem metadados e devolve a URL."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Entre no Gris para enviar imagens."), frappe.PermissionError)

	arquivo = (frappe.request.files or {}).get("file")
	if not arquivo:
		frappe.throw(_("Nenhuma imagem recebida."))
	dados = arquivo.stream.read(LIMITE_DE_ENVIO + 1)
	if len(dados) > LIMITE_DE_ENVIO:
		frappe.throw(_("A imagem passa de 10 MB."))

	return {"file_url": _gravar(dados)}


def _gravar(dados: bytes) -> str:
	from PIL import Image, ImageOps, UnidentifiedImageError

	try:
		imagem = Image.open(io.BytesIO(dados))
		formato = imagem.format
		imagem.load()
	except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
		frappe.throw(_("O arquivo não é uma imagem válida."))
	if formato not in FORMATOS_ACEITOS:
		frappe.throw(_("Envie uma imagem PNG, JPEG, WebP ou GIF."))

	# Regravar descarta EXIF (localização da foto, modelo do celular) e qualquer coisa
	# escondida no arquivo; a orientação do EXIF é aplicada antes.
	imagem = ImageOps.exif_transpose(imagem)
	imagem.thumbnail((MAIOR_LADO, MAIOR_LADO))
	if imagem.mode in ("P", "LA", "PA") or "transparency" in imagem.info:
		imagem = imagem.convert("RGBA")
	elif imagem.mode not in ("RGB", "RGBA"):
		imagem = imagem.convert("RGB")
	saida = io.BytesIO()
	imagem.save(saida, format="WEBP", quality=85, method=4)

	arquivo = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"editor-{frappe.generate_hash(length=12)}.webp",
			"is_private": 1,
			"content": saida.getvalue(),
		}
	)
	# Quem usa o portal nem sempre tem `create` em File; a regra aqui é "tem login" (acima)
	# mais o limite de envios por hora.
	arquivo.insert(ignore_permissions=True)
	return arquivo.file_url


def _textos(doc) -> list[str]:
	textos = []
	for campo in CAMPOS_COM_IMAGEM.get(doc.doctype, []):
		if isinstance(campo, tuple):
			tabela, subcampos = campo
			for linha in doc.get(tabela) or []:
				textos.extend(linha.get(sub) or "" for sub in subcampos)
		else:
			textos.append(doc.get(campo) or "")
	return textos


def vincular_imagens_do_texto(doc, method=None) -> None:
	"""`on_update`: anexa ao documento as imagens do editor citadas nos campos de texto."""
	usuario = frappe.session.user
	if usuario == "Guest":
		return
	urls = {url for texto in _textos(doc) for url in URL_PRIVADA.findall(texto)}
	if not urls:
		return
	soltos = frappe.get_all(
		"File",
		filters={
			"file_url": ["in", sorted(urls)],
			"owner": usuario,
			"attached_to_doctype": ["is", "not set"],
			"attached_to_name": ["is", "not set"],
		},
		pluck="name",
	)
	for nome in soltos:
		frappe.db.set_value(
			"File",
			nome,
			{"attached_to_doctype": doc.doctype, "attached_to_name": doc.name},
			update_modified=False,
		)
