# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Quem é o usuário do portal por trás de um associado, de um responsável ou de um telefone.

A central de notificações é por ``User``, mas os envios do Gris nascem sabendo de um associado,
de um responsável ou só de um telefone. Estas funções fazem a ponte, na ordem em que o Gris
costuma encontrar a pessoa (o inverso de ``gris.utils.contato.telefone_do_usuario``):

- o login do associado é o ``id_escoteiros`` (id@escoteiros), não o e-mail comum;
- o responsável é um Website User cujo ``name`` é o e-mail cadastrado;
- pelo telefone, só quando há **um único** dono: um número compartilhado (o celular da mãe que
  é também o de cobrança do pai) não pode mostrar a mensagem de uma pessoa para outra.

Só devolvem usuário ativo; ``None`` quando não há (a mensagem sai só pelo WhatsApp).
"""

from __future__ import annotations

import frappe
from frappe.query_builder import CustomFunction
from frappe.query_builder.functions import IfNull

from gris.utils.contato import format_phone


def _usuario_ativo(nome: str | None) -> str | None:
	nome = (nome or "").strip()
	if not nome or nome in ("Guest", "Administrator"):
		return None
	# O name como está no banco: o e-mail pode chegar com outra caixa ("Fulano@...").
	return frappe.db.get_value("User", {"name": nome, "enabled": 1}, "name") or None


def usuario_do_associado(associado: str | None) -> str | None:
	"""User do associado: pelo ``id_escoteiros`` primeiro, depois pelo e-mail."""
	if not associado:
		return None
	dados = frappe.db.get_value("Associado", associado, ["id_escoteiros", "email"], as_dict=True)
	if not dados:
		return None
	return _usuario_ativo(dados.id_escoteiros) or _usuario_ativo(dados.email)


def usuario_do_responsavel(responsavel: str | None) -> str | None:
	"""User do responsável: o e-mail cadastrado é o login dele."""
	if not responsavel:
		return None
	return _usuario_ativo(frappe.db.get_value("Responsavel", responsavel, "email"))


def usuario_por_email(email: str | None) -> str | None:
	return _usuario_ativo(email)


def digitos_do_telefone(telefone: str | None) -> str:
	"""O telefone só com dígitos, já no formato com DDI que o Gris grava (``+55…``)."""
	normalizado = format_phone(telefone or "") or ""
	return "".join(c for c in str(normalizado) if c.isdigit())


_REGEXP_REPLACE = CustomFunction("REGEXP_REPLACE", ["texto", "padrao", "troca"])
_RIGHT = CustomFunction("RIGHT", ["texto", "n"])


def _candidatos(doctype: str, campos: tuple[str, ...], final: str) -> list[dict]:
	"""Linhas cujo telefone termina nos mesmos 8 dígitos (o filtro grosso, no banco).

	Os telefones estão gravados em formatos diferentes ("+5511…", "+55 (81) 9…"), então a
	comparação exata é feita depois, em Python, com o mesmo ``format_phone`` dos dois lados.
	"""
	tabela = frappe.qb.DocType(doctype)
	condicao = None
	for campo in campos:
		so_digitos = _RIGHT(_REGEXP_REPLACE(IfNull(tabela[campo], ""), "[^0-9]", ""), 8)
		termo = so_digitos == final
		condicao = termo if condicao is None else condicao | termo
	return (
		frappe.qb.from_(tabela)
		.select(tabela.name, *(tabela[campo] for campo in campos))
		.where(condicao)
		.run(as_dict=True)
	)


def usuarios_do_telefone(telefone: str | None) -> set[str]:
	"""Todos os usuários ativos ligados a este telefone (User, Associado ou Responsável)."""
	alvo = digitos_do_telefone(telefone)
	if len(alvo) < 10:
		return set()
	final = alvo[-8:]
	usuarios: set[str] = set()

	for linha in _candidatos("User", ("mobile_no",), final):
		if digitos_do_telefone(linha.mobile_no) == alvo:
			if usuario := _usuario_ativo(linha.name):
				usuarios.add(usuario)

	for linha in _candidatos("Associado", ("telefone",), final):
		if digitos_do_telefone(linha.telefone) == alvo:
			if usuario := usuario_do_associado(linha.name):
				usuarios.add(usuario)

	for linha in _candidatos("Responsavel", ("celular", "telefone_secundario"), final):
		if alvo in (digitos_do_telefone(linha.celular), digitos_do_telefone(linha.telefone_secundario)):
			if usuario := usuario_do_responsavel(linha.name):
				usuarios.add(usuario)

	return usuarios


def usuario_por_telefone(telefone: str | None) -> str | None:
	"""O usuário dono do telefone, só quando há exatamente um."""
	usuarios = usuarios_do_telefone(telefone)
	return next(iter(usuarios)) if len(usuarios) == 1 else None


def usuario_do_contato(email: str | None = None, telefone: str | None = None) -> str | None:
	"""O usuário de um contato avulso (e-mail e telefone gravados num documento).

	O e-mail é o login de quem tem conta (responsável, convidado da festa); sem ele, o telefone,
	só com dono único.
	"""
	return usuario_por_email((email or "").strip().lower() or None) or usuario_por_telefone(telefone)


def usuario_do_responsavel_do_jovem(novo_associado: str | None, telefone: str | None) -> str | None:
	"""O usuário do responsável do jovem do funil a quem ``telefone`` pertence.

	Entre os responsáveis vinculados ao ``Novo Associado``, o dono do telefone que vai receber a
	mensagem; sem ele (ou sem login), o dono único do telefone.
	"""
	alvo = digitos_do_telefone(telefone)
	if novo_associado and alvo:
		vinculados = frappe.get_all(
			"Responsavel Vinculo",
			filters={"beneficiario_novo_associado": novo_associado},
			pluck="responsavel",
		)
		vinculados = [v for v in vinculados if v]
		if vinculados:
			for responsavel in frappe.get_all(
				"Responsavel",
				filters={"name": ["in", vinculados]},
				fields=["name", "celular", "telefone_secundario"],
			):
				numeros = {
					digitos_do_telefone(responsavel.celular),
					digitos_do_telefone(responsavel.telefone_secundario),
				}
				if alvo in numeros:
					usuario = usuario_do_responsavel(responsavel.name)
					if usuario:
						return usuario
	return usuario_por_telefone(telefone)
