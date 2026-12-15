"""Quem participa de uma atividade passa a ser só da atividade (Dados gerais).

Até aqui, com a cobrança ligada, a lista de participantes saía das seções e do "responsáveis
participam" do ``Financeiro da Atividade``, que podiam divergir das seções da atividade. Este
patch leva as duas coisas para o ``Calendario``:

- as seções escolhidas na cobrança substituem as da atividade quando são diferentes (eram elas
  que decidiam a lista). A visita de novos associados de uma seção que continua é mantida;
- ``responsaveis_participam`` vai para ``Calendario.responsaveis_participam``.

Só valem as atividades com a cobrança ligada: sem ela, a configuração da cobrança não era lida.
A escrita é direta no banco, sem ``save``, para não disparar o aviso "Alteração no calendário"
aos Métodos nem a sincronização da cobrança. Depois, o DocType ``Secao Elegivel da Atividade``
e a tabela dele saem do banco. Rodar de novo não muda nada.
"""

import frappe

ANTIGA = "Secao Elegivel da Atividade"


def execute():
	ligadas = set(frappe.get_all("Calendario", filters={"tem_cobranca": 1}, pluck="name"))
	if frappe.db.table_exists(ANTIGA):
		_copiar_secoes(ligadas)
	if frappe.db.has_column("Financeiro da Atividade", "responsaveis_participam"):
		_copiar_responsaveis(ligadas)
	if frappe.db.exists("DocType", ANTIGA):
		frappe.delete_doc("DocType", ANTIGA, ignore_missing=True, force=True)
	# O delete_doc do DocType não apaga a tabela.
	frappe.db.sql_ddl("DROP TABLE IF EXISTS `tabSecao Elegivel da Atividade`")


def _copiar_secoes(ligadas: set[str]) -> None:
	da_cobranca: dict[str, list[str]] = {}
	for linha in frappe.db.sql(
		"""SELECT parent, secao FROM `tabSecao Elegivel da Atividade`
		WHERE parenttype = 'Financeiro da Atividade' ORDER BY parent, idx""",
		as_dict=True,
	):
		secao = " ".join((linha.secao or "").split())
		if linha.parent in ligadas and secao and secao not in da_cobranca.setdefault(linha.parent, []):
			da_cobranca[linha.parent].append(secao)
	if not da_cobranca:
		return
	todo = set(
		frappe.get_all(
			"Calendario",
			filters={"name": ["in", list(da_cobranca)], "todo_o_grupo": 1},
			pluck="name",
		)
	)
	atuais: dict[str, list] = {}
	for linha in frappe.get_all(
		"Calendario Secao",
		filters={"parenttype": "Calendario", "parent": ["in", list(da_cobranca)]},
		fields=["parent", "secao", "permite_visita_novos_associados"],
		order_by="parent asc, idx asc",
	):
		atuais.setdefault(linha.parent, []).append(linha)
	for atividade, secoes in da_cobranca.items():
		if atividade in todo:
			continue
		antes = atuais.get(atividade, [])
		if [s.casefold() for s in secoes] == [cstr_casefold(a.secao) for a in antes]:
			continue
		visita = {cstr_casefold(a.secao): a.permite_visita_novos_associados for a in antes}
		frappe.db.delete("Calendario Secao", {"parenttype": "Calendario", "parent": atividade})
		for idx, secao in enumerate(secoes, start=1):
			frappe.get_doc(
				{
					"doctype": "Calendario Secao",
					"parent": atividade,
					"parenttype": "Calendario",
					"parentfield": "secoes",
					"idx": idx,
					"secao": secao,
					"permite_visita_novos_associados": visita.get(secao.casefold(), 0),
				}
			).db_insert()


def _copiar_responsaveis(ligadas: set[str]) -> None:
	com_responsaveis = [
		nome
		for nome in frappe.db.sql_list(
			"SELECT name FROM `tabFinanceiro da Atividade` WHERE responsaveis_participam = 1"
		)
		if nome in ligadas
	]
	if not com_responsaveis:
		return
	adultos = set(
		frappe.get_all(
			"Calendario", filters={"name": ["in", com_responsaveis], "publico": "Adultos"}, pluck="name"
		)
	)
	for nome in com_responsaveis:
		if nome not in adultos:
			frappe.db.set_value("Calendario", nome, "responsaveis_participam", 1, update_modified=False)


def cstr_casefold(valor) -> str:
	return " ".join((valor or "").split()).casefold()
