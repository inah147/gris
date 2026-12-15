"""Põe o papel "Oficios" no catálogo do portal de acessos.

O `semear_catalogo_de_acessos` já rodou e só insere o que conhece; o papel novo precisa
do próprio patch. Só insere: se a gestão de acessos já cadastrou o item, nada muda.
O papel é criado aqui se ainda não existir (as fixtures vêm depois dos patches).
"""

import frappe

from gris.api.acessos.constantes import ACESSO_DOCTYPE, TIPO_PAPEL

PAPEL = "Oficios"
TITULO = "Ofícios"


def execute():
	if not frappe.db.exists("Role", PAPEL):
		frappe.get_doc({"doctype": "Role", "role_name": PAPEL, "desk_access": 0}).insert(
			ignore_permissions=True
		)

	if frappe.db.exists(ACESSO_DOCTYPE, {"tipo": TIPO_PAPEL, "papel": PAPEL}) or frappe.db.exists(
		ACESSO_DOCTYPE, TITULO
	):
		return

	frappe.get_doc(
		{
			"doctype": ACESSO_DOCTYPE,
			"titulo": TITULO,
			"tipo": TIPO_PAPEL,
			"papel": PAPEL,
			"ativo": 1,
			"solicitavel": 1,
			"icone": "file-text",
			"ordem": 103,
			"descricao": "Escreve, emite e envia os ofícios do grupo.",
			"o_que_muda": (
				"Abre Administração \u203a Ofícios com todos os ofícios do grupo, com ou sem atividade: "
				"elaborar, emitir com número, cancelar e mudar as configurações (textos da "
				"apresentação, signatários padrão, formato do número). Quem coordena uma atividade "
				"já faz os ofícios dela sem este papel."
			),
		}
	).insert(ignore_permissions=True)
