"""Leitura do mural de recados (/recados), aberta a qualquer pessoa.

Quem não entrou no portal vê só os recados "Para todos". Quem entrou vê também os
recados dos públicos a que pertence (`gris.api.recados.publico`). O que sai daqui nunca
traz os públicos nem o envio pelo WhatsApp: são dados da gestão.
"""

from __future__ import annotations

import frappe
from frappe.query_builder import Order
from frappe.utils import now_datetime

from gris.api.recados.constantes import CATEGORIA_DOCTYPE, RECADO_DOCTYPE, STATUS_PUBLICADO
from gris.api.recados.publico import perfil_do_usuario, recado_visivel_para

CAMPOS_PUBLICOS = (
	"name",
	"titulo",
	"categoria",
	"conteudo",
	"imagem",
	"anexo",
	"fixado",
	"ordem",
	"publicar_em",
	"expira_em",
	"para_todos",
)


def recados_no_ar(agora=None) -> list[frappe._dict]:
	"""Publicados, já no ar e ainda não expirados, na ordem do mural.

	A consulta não passa pela permissão do DocType (só a gestão o lê): quem vê o quê é
	decidido logo depois, em `recados_visiveis`.
	"""
	agora = agora or now_datetime()
	recado = frappe.qb.DocType(RECADO_DOCTYPE)
	linhas = (
		frappe.qb.from_(recado)
		.select(*(recado[campo] for campo in CAMPOS_PUBLICOS))
		.where(recado.status == STATUS_PUBLICADO)
		.where(recado.publicar_em.isnull() | (recado.publicar_em <= agora))
		.where(recado.expira_em.isnull() | (recado.expira_em > agora))
		.orderby(recado.fixado, order=Order.desc)
		.orderby(recado.ordem, order=Order.asc)
		.orderby(recado.publicar_em, order=Order.desc)
		.orderby(recado.creation, order=Order.desc)
	).run(as_dict=True)
	if not linhas:
		return []

	nomes = [linha.name for linha in linhas]
	publico = frappe.qb.DocType("Publico do Recado")
	por_recado: dict[str, list[frappe._dict]] = {}
	for linha in (
		frappe.qb.from_(publico)
		.select(publico.parent, publico.tipo, publico.ramo, publico.secao, publico.papel)
		.where(publico.parenttype == RECADO_DOCTYPE)
		.where(publico.parentfield == "publicos")
		.where(publico.parent.isin(nomes))
	).run(as_dict=True):
		por_recado.setdefault(linha.parent, []).append(linha)
	for linha in linhas:
		linha.publicos = por_recado.get(linha.name, [])
	return linhas


def recados_visiveis(user: str | None = None, agora=None) -> list[dict]:
	perfil = perfil_do_usuario(user)
	visiveis = [linha for linha in recados_no_ar(agora) if recado_visivel_para(linha, perfil)]
	categorias = _categorias({linha.categoria for linha in visiveis if linha.categoria})
	return [serializar(linha, categorias) for linha in visiveis]


def _categorias(nomes: set[str]) -> dict[str, frappe._dict]:
	if not nomes:
		return {}
	return {
		linha.name: linha
		for linha in frappe.get_all(
			CATEGORIA_DOCTYPE,
			filters={"name": ["in", list(nomes)]},
			fields=["name", "cor", "icone"],
		)
	}


def serializar(linha, categorias: dict[str, frappe._dict]) -> dict:
	categoria = categorias.get(linha.categoria) if linha.categoria else None
	return {
		"name": linha.name,
		"titulo": linha.titulo,
		"conteudo": linha.conteudo or "",
		"imagem": linha.imagem or None,
		"anexo": linha.anexo or None,
		"fixado": bool(linha.fixado),
		"publicar_em": str(linha.publicar_em) if linha.publicar_em else None,
		"expira_em": str(linha.expira_em) if linha.expira_em else None,
		"para_todos": bool(linha.para_todos),
		"categoria": (
			{
				"nome": categoria.name,
				"cor": categoria.cor or "primary",
				"icone": categoria.icone or "megaphone",
			}
			if categoria
			else None
		),
	}


# Público por intenção: é o mural aberto do grupo. Quem não entrou recebe só os recados
# "Para todos"; o recorte por público é feito no servidor, com a sessão de quem chama.
@frappe.whitelist(allow_guest=True, methods=["GET"])  # nosemgrep
def listar_recados_visiveis() -> dict:
	return {"success": True, "recados": recados_visiveis()}
