"""Participantes: "adulto" passa a ser a categoria do associado, não a idade.

Adulto é todo associado que não é da categoria Beneficiário. A lista gravava a marca pela
idade na data de início: pioneiro de 18 anos ou mais entrava como adulto (e na equipe
responsável) e escotista de 17, como jovem. Corrige só as linhas de associado em que a marca
muda; quem vira adulto entra na equipe responsável (o padrão da geração) e quem vira jovem
sai dela.
"""

import frappe
from frappe.query_builder import DocType


def execute():
	linhas = frappe.db.sql(
		"""
		SELECT p.name, IF(COALESCE(a.categoria, '') = 'Beneficiário', 0, 1) AS adulto
		FROM `tabParticipante da Atividade` p
		JOIN `tabAssociado` a ON a.name = p.pessoa
		WHERE p.tipo_pessoa = 'Associado'
			AND p.adulto != IF(COALESCE(a.categoria, '') = 'Beneficiário', 0, 1)
		""",
		as_dict=True,
	)
	participante = DocType("Participante da Atividade")
	for adulto in (0, 1):
		nomes = [linha.name for linha in linhas if linha.adulto == adulto]
		if nomes:
			(
				frappe.qb.update(participante)
				.set(participante.adulto, adulto)
				.set(participante.acompanha, adulto)
				.where(participante.name.isin(nomes))
			).run()
