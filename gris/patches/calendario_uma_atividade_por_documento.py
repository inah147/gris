"""Junta o calendário antigo (um documento por seção) em uma atividade por documento.

Até 12/2026 a mesma atividade em 9 seções eram 9 documentos `Calendario`, ligados só por
nome e datas. Agora a atividade é um documento com as seções em `Calendario Secao`.

Agrupa pela mesma identidade que o PDF do calendário já usava (atividade, início,
término, local, nível, sem atividade, abertura geral), mantém o documento mais antigo de
cada grupo (mesmo `name`/`id`) e apaga os outros por SQL, sem hooks: nenhum aviso de
WhatsApp sai daqui. A coluna antiga `secao` continua na tabela depois do sync do schema
(o Frappe não derruba coluna removida do JSON), por isso a leitura é por SQL.
"""

import frappe
from frappe.utils import cint


def execute():
	if not frappe.db.has_column("Calendario", "secao"):
		return

	if frappe.db.has_column("Calendario", "permite_visita_novos_associados"):
		linhas = frappe.db.sql(
			"SELECT name, creation, atividade, inicio, termino, local, nivel, sem_atividade,"
			" abertura_geral, secao, permite_visita_novos_associados AS permite_visita"
			" FROM `tabCalendario` ORDER BY creation ASC, name ASC",
			as_dict=True,
		)
	else:
		linhas = frappe.db.sql(
			"SELECT name, creation, atividade, inicio, termino, local, nivel, sem_atividade,"
			" abertura_geral, secao, 0 AS permite_visita"
			" FROM `tabCalendario` ORDER BY creation ASC, name ASC",
			as_dict=True,
		)

	# Documentos que já estão no formato novo (tabela filha preenchida) não entram.
	ja_migrados = set(
		frappe.get_all("Calendario Secao", filters={"parenttype": "Calendario"}, pluck="parent")
	)

	grupos: dict[tuple, list] = {}
	for linha in linhas:
		if linha.name in ja_migrados:
			continue
		chave = (
			linha.atividade or "",
			str(linha.inicio or ""),
			str(linha.termino or ""),
			linha.local or "",
			linha.nivel or "",
			cint(linha.sem_atividade),
			cint(linha.abertura_geral),
		)
		grupos.setdefault(chave, []).append(linha)

	apagar = []
	for membros in grupos.values():
		guardado = membros[0]
		abertura = cint(guardado.abertura_geral)
		todo_o_grupo = abertura or any(not (m.secao or "").strip() for m in membros)

		doc = frappe.get_doc("Calendario", guardado.name)
		doc.todo_o_grupo = 1 if todo_o_grupo else 0
		doc.set("secoes", [])
		if not todo_o_grupo:
			vistas = set()
			for m in membros:
				secao = m.secao.strip()
				if secao in vistas:
					continue
				vistas.add(secao)
				doc.append(
					"secoes",
					{
						"secao": secao,
						"permite_visita_novos_associados": 0
						if cint(m.sem_atividade)
						else cint(m.permite_visita),
					},
				)
		doc.db_update_all()
		apagar.extend(m.name for m in membros[1:])

	if apagar:
		frappe.db.delete("Calendario", {"name": ["in", apagar]})

	frappe.db.commit()
	print(f"Calendario: {len(linhas)} linhas viraram {len(grupos)} atividades ({len(apagar)} apagadas).")
