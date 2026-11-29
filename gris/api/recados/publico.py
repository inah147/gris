"""Quem é quem para o mural de recados: quem vê um recado e quem recebe o envio individual.

Cada linha de `Publico do Recado` diz um tipo de pessoa (responsáveis, escotistas, chefes
de seção...) e, opcionalmente, um ramo ou uma seção. Ser chefe ou ser de uma seção não é
vínculo modelado no GRIS: é o texto livre de ``Associado.funcao`` / ``secao`` / ``ramo``,
e toda comparação ignora acentos e caixa (`gris.utils.chefes.normalizar_texto`). A seção,
quando vem, tem prioridade sobre o ramo — a mesma regra de `buscar_chefes_de_secao`.

Os dois sentidos usam a mesma regra (`linha_casa`):

- ``perfil_do_usuario`` descreve a pessoa logada, e o mural mostra os recados cujas
  linhas casam com ela;
- ``destinatarios_individuais`` parte das linhas e chega aos telefones.
"""

from __future__ import annotations

import re

import frappe

from gris.api.acessos.notificacoes import usuarios_com_papel
from gris.api.recados.constantes import (
	CATEGORIA_DO_TIPO,
	PUBLICO_ASSOCIADOS,
	PUBLICO_CHEFES,
	PUBLICO_JOVENS,
	PUBLICO_PAPEL,
	PUBLICO_RESPONSAVEIS,
)
from gris.api.responsavel_acesso import get_responsavel_do_usuario
from gris.utils.chefes import eh_funcao_chefe_de_secao, normalizar_texto
from gris.utils.contato import telefone_do_usuario

STATUS_ATIVO = "Ativo"
CAMPOS_DO_ASSOCIADO = ["name", "nome_completo", "categoria", "funcao", "secao", "ramo", "telefone"]


# ---------------------------------------------------------------------------
# A regra
# ---------------------------------------------------------------------------


def _par(secao: str | None, ramo: str | None) -> tuple[str, str]:
	return (normalizar_texto(secao), normalizar_texto(ramo))


def recorte_casa(linha, pares) -> bool:
	"""A linha (com ``secao``/``ramo`` opcionais) aceita algum dos pares (seção, ramo)?"""
	secao, ramo = _par(linha.get("secao"), linha.get("ramo"))
	if not secao and not ramo:
		return True
	for secao_da_pessoa, ramo_da_pessoa in pares:
		if secao:
			if secao_da_pessoa == secao:
				return True
		elif ramo_da_pessoa == ramo:
			return True
	return False


def linha_casa(linha, perfil) -> bool:
	if linha.get("tipo") == PUBLICO_PAPEL:
		return bool(linha.get("papel")) and linha.get("papel") in perfil.papeis
	pares = perfil.recortes.get(linha.get("tipo"))
	if pares is None:
		return False
	return recorte_casa(linha, pares)


def recado_visivel_para(recado, perfil) -> bool:
	"""``recado`` com ``para_todos`` e ``publicos`` (lista de linhas)."""
	if recado.get("para_todos"):
		return True
	if perfil is None:
		return False
	return any(linha_casa(linha, perfil) for linha in recado.get("publicos") or [])


# ---------------------------------------------------------------------------
# Quem é a pessoa logada
# ---------------------------------------------------------------------------


def perfil_do_usuario(user: str | None = None) -> frappe._dict | None:
	"""Tipos de público, recortes (seção, ramo) e papéis de ``user``; None para Guest.

	``recortes`` vai de tipo de público para a lista de pares (seção, ramo) da pessoa
	naquele tipo. O responsável carrega os pares dos jovens dele; quem é associado
	carrega o próprio par. Um tipo sem par (responsável sem jovem ativo) ainda casa com as
	linhas sem recorte.
	"""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None

	recortes: dict[str, list[tuple[str, str]]] = {}

	associado = frappe.db.get_value(
		"Associado", {"id_escoteiros": user}, [*CAMPOS_DO_ASSOCIADO, "status_no_grupo"], as_dict=True
	)
	if associado and associado.status_no_grupo == STATUS_ATIVO:
		par = [_par(associado.secao, associado.ramo)]
		recortes[PUBLICO_ASSOCIADOS] = par
		for tipo, categoria in CATEGORIA_DO_TIPO.items():
			if associado.categoria == categoria:
				recortes[tipo] = par
		if eh_funcao_chefe_de_secao(associado.funcao):
			recortes[PUBLICO_CHEFES] = par

	# Só os dois caminhos que identificam o próprio responsável: o terceiro (vínculo do
	# login de um jovem) faria o jovem passar por responsável de si mesmo.
	responsavel = get_responsavel_do_usuario(user, incluir_vinculo_do_beneficiario=False)
	if responsavel:
		recortes[PUBLICO_RESPONSAVEIS] = _pares_dos_jovens(responsavel)

	return frappe._dict(recortes=recortes, papeis=set(frappe.get_roles(user)))


def _pares_dos_jovens(responsavel: str) -> list[tuple[str, str]]:
	"""(seção, ramo) dos jovens do responsável: os já associados e os em integração."""
	vinculos = frappe.get_all(
		"Responsavel Vinculo",
		filters={"responsavel": responsavel},
		fields=["beneficiario_associado", "beneficiario_novo_associado"],
		limit_page_length=0,
	)
	associados = [v.beneficiario_associado for v in vinculos if v.beneficiario_associado]
	novos = [v.beneficiario_novo_associado for v in vinculos if v.beneficiario_novo_associado]
	pares: list[tuple[str, str]] = []
	if associados:
		pares.extend(
			_par(linha.secao, linha.ramo)
			for linha in frappe.get_all(
				"Associado",
				filters={"name": ["in", associados], "status_no_grupo": STATUS_ATIVO},
				fields=["secao", "ramo"],
				limit_page_length=0,
			)
		)
	if novos:
		# Quem ainda está em integração não tem seção, só o ramo pretendido.
		pares.extend(
			_par(None, linha.ramo)
			for linha in frappe.get_all(
				"Novo Associado", filters={"name": ["in", novos]}, fields=["ramo"], limit_page_length=0
			)
		)
	return list(dict.fromkeys(pares))


# ---------------------------------------------------------------------------
# Quem recebe o envio individual
# ---------------------------------------------------------------------------


def chave_do_telefone(telefone: str | None) -> str:
	"""Dígitos sem o 55 do Brasil: o mesmo número escrito de dois jeitos conta uma vez."""
	digitos = re.sub(r"\D", "", telefone or "")
	if digitos.startswith("55") and len(digitos) >= 12:
		digitos = digitos[2:]
	return digitos


def destinatarios_individuais(publicos) -> list[frappe._dict]:
	"""Pessoas das linhas de público com telefone, sem repetir número.

	Cada item traz ``telefone``, ``nome`` e ``tipo`` (o tipo de público pelo qual a
	pessoa entrou, para o `Log de Mensagem`). Quem não tem telefone fica de fora.
	"""
	vistos: set[str] = set()
	destinatarios: list[frappe._dict] = []

	def incluir(telefone, nome, tipo):
		chave = chave_do_telefone(telefone)
		if len(chave) < 10 or chave in vistos:
			return
		vistos.add(chave)
		destinatarios.append(frappe._dict(telefone=str(telefone).strip(), nome=nome or "", tipo=tipo))

	linhas = list(publicos or [])
	associados_ativos = None
	if any(linha.get("tipo") != PUBLICO_PAPEL for linha in linhas):
		associados_ativos = frappe.get_all(
			"Associado",
			filters={"status_no_grupo": STATUS_ATIVO},
			fields=CAMPOS_DO_ASSOCIADO,
			limit_page_length=0,
		)

	for linha in linhas:
		tipo = linha.get("tipo")
		if tipo == PUBLICO_PAPEL:
			for user in usuarios_com_papel(linha.get("papel")):
				incluir(telefone_do_usuario(user), frappe.utils.get_fullname(user), tipo)
		elif tipo == PUBLICO_RESPONSAVEIS:
			jovens = [
				a.name
				for a in associados_ativos
				if a.categoria == CATEGORIA_DO_TIPO[PUBLICO_JOVENS]
				and recorte_casa(linha, [_par(a.secao, a.ramo)])
			]
			for contato in _responsaveis_dos_jovens(jovens):
				incluir(contato.telefone, contato.nome, tipo)
		else:
			for associado in associados_ativos:
				if not _associado_e_do_tipo(associado, tipo):
					continue
				if recorte_casa(linha, [_par(associado.secao, associado.ramo)]):
					incluir(associado.telefone, associado.nome_completo, tipo)

	return destinatarios


def _associado_e_do_tipo(associado, tipo: str) -> bool:
	if tipo == PUBLICO_ASSOCIADOS:
		return True
	if tipo == PUBLICO_CHEFES:
		return eh_funcao_chefe_de_secao(associado.funcao)
	return associado.categoria == CATEGORIA_DO_TIPO.get(tipo)


def _responsaveis_dos_jovens(jovens: list[str]) -> list[frappe._dict]:
	"""Todos os responsáveis vinculados aos jovens, cada um uma vez."""
	if not jovens:
		return []
	nomes = sorted(
		set(
			frappe.get_all(
				"Responsavel Vinculo",
				filters={"beneficiario_associado": ["in", jovens]},
				pluck="responsavel",
				limit_page_length=0,
			)
		)
		- {None, ""}
	)
	if not nomes:
		return []
	return [
		frappe._dict(
			nome=linha.nome_completo or "",
			telefone=(linha.celular or linha.telefone_secundario or "").strip(),
		)
		for linha in frappe.get_all(
			"Responsavel",
			filters={"name": ["in", nomes]},
			fields=["nome_completo", "celular", "telefone_secundario"],
			order_by="nome_completo asc",
			limit_page_length=0,
		)
	]
