# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class InscricaoPush(Document):
	"""Um aparelho que recebe as notificações do Gris por Web Push.

	Nasce e morre pelas APIs de ``gris.api.notificacoes.push``, sempre do usuário da sessão; o
	envio está em ``gris.utils.push``. Sem permissão de portal: só o System Manager vê no Desk.
	Apagada quando a pessoa desliga ou remove o aparelho, sai do Gris neste aparelho, o serviço
	de push responde 404/410, o aparelho fica 60 dias sem contato ou o usuário é desativado.
	"""

	pass


def on_doctype_update():
	# tem_aparelho_confiavel e o envio leem as inscrições ativas de uma pessoa.
	frappe.db.add_index("Inscricao Push", ["usuario", "ativa"])
