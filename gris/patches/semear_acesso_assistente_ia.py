"""Põe o papel do assistente de IA no catálogo do portal de acessos.

O `semear_catalogo_de_acessos` já rodou e só insere o que conhece; o papel novo precisa
do próprio patch. Só insere: se a gestão de acessos já cadastrou o item, nada muda.

O papel é criado aqui se ainda não existir: as fixtures (onde ele também está) são
importadas depois dos patches no migrate, e o catálogo só aceita papel existente.
"""

import frappe

from gris.api.acessos.constantes import ACESSO_DOCTYPE, TIPO_PAPEL
from gris.api.llm.config import PAPEL_PADRAO

TITULO = "Assistente de IA"


def execute():
	if not frappe.db.exists("Role", PAPEL_PADRAO):
		frappe.get_doc({"doctype": "Role", "role_name": PAPEL_PADRAO, "desk_access": 0}).insert(
			ignore_permissions=True
		)

	if frappe.db.exists(ACESSO_DOCTYPE, {"tipo": TIPO_PAPEL, "papel": PAPEL_PADRAO}) or frappe.db.exists(
		ACESSO_DOCTYPE, TITULO
	):
		return

	frappe.get_doc(
		{
			"doctype": ACESSO_DOCTYPE,
			"titulo": TITULO,
			"tipo": TIPO_PAPEL,
			"papel": PAPEL_PADRAO,
			"ativo": 1,
			"solicitavel": 1,
			"icone": "messages-square",
			"ordem": 102,
			"descricao": "Conversa com o assistente de IA do Gris.",
			"o_que_muda": (
				"Mostra o botão do assistente na barra superior do portal. A conta no Axon, o "
				"serviço de IA do grupo, é criada logo depois da concessão; o uso entra no "
				"orçamento mensal de IA."
			),
		}
	).insert(ignore_permissions=True)
