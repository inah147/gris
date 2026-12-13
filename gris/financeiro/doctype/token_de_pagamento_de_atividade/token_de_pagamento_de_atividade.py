# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Código do link público de pagamento de atividades, um por destinatário.

Criado só pelo sistema (``gris.api.atividades.pagamento_publico.obter_token``), na primeira
mensagem que leva o link. É reaproveitado entre atividades: a família recebe sempre o mesmo
endereço. Apagar o registro invalida o link; a próxima mensagem cria outro.
"""

from frappe.model.document import Document


class TokendePagamentodeAtividade(Document):
	pass
