"""Sem efeito desde a reformulação dos ofícios (12/2026).

Semeava os quatro registros de `Modelo de Oficio`. Os modelos agora ficam em código
(`gris.api.oficios.modelos`) e o DocType saiu (`oficios_reformulacao`). O patch fica
listado só para os sites que ainda não o rodaram não quebrarem no migrate.
"""


def execute():
	return
