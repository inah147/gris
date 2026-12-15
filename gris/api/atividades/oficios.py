"""Ofícios: o módulo mudou para `gris.api.oficios`.

Fica aqui só o endereço antigo do PDF (links já enviados continuam abrindo) e os nomes
que outras partes do Gris importavam.
"""

from __future__ import annotations

import frappe

from gris.api.oficios.ciclo import ROTA, quantos_da_atividade, situacao_para_preparacao
from gris.api.oficios.permissoes import exigir_oficios, pode_usar_oficios


@frappe.whitelist(methods=["GET"])
def baixar_pdf(oficio: str) -> None:
	"""Endereço antigo do PDF: mesmo arquivo de `gris.api.oficios.api.baixar_pdf`."""
	from gris.api.oficios.api import baixar_pdf as baixar

	baixar(oficio)
