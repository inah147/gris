"""Referência (fase 1): lista do campo Coordenação e flag da busca. Ia em api/calendario/atividades.py."""

import frappe


def adultos_para_coordenar() -> list[dict]:
	"""Associados adultos ativos, para o campo Coordenação do formulário."""
	return [
		{"value": a.name, "label": a.nome_completo, "secao": a.secao or ""}
		for a in frappe.get_all(
			"Associado",
			filters={"status_no_grupo": "Ativo", "categoria": ["!=", "Beneficiário"]},
			fields=["name", "nome_completo", "secao"],
			order_by="nome_completo asc",
		)
		if a.nome_completo
	]


def mapas_no_navegador() -> dict:
	"""O que a tela precisa saber do Maps. A chave de servidor nunca sai daqui."""
	from gris.utils import google_maps

	return {"busca": google_maps.disponivel()}
