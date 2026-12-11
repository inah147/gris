# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofício gerado a partir de um `Modelo de Oficio` para uma atividade.

O número (`NNN/AAAA`) é atribuído na primeira exportação por
`gris.api.atividades.oficios.reservar_numero` e nunca muda depois. `valores` guarda o que
foi usado na última exportação; `alterados`, as variáveis que deixaram de seguir a atividade.
"""

from frappe.model.document import Document


class Oficio(Document):
	pass
