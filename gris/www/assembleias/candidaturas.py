"""Candidaturas de uma assembleia: página pública, sem login (RF-13).

Mostra só nome, registro escoteiro, motivação e biografia das inscrições ativas. Nada
de CPF, telefone, e-mail, idade ou usuário.
"""

import frappe

from gris.api.assembleias import constantes as c
from gris.api.assembleias.formularios import dados_publicos, formularios_da_assembleia
from gris.api.assembleias.padroes import configuracoes
from gris.api.portal_cache_utils import get_uel_cached

no_cache = 1

# Seções da página, na ordem da pauta padrão: (título, formulário, cargo ou None para chapas).
SECOES = (
	("Presidente da mesa", c.FORMULARIO_MESA, c.CARGO_PRESIDENTE_MESA),
	("Secretário da mesa", c.FORMULARIO_MESA, c.CARGO_SECRETARIO_MESA),
	("Delegados para a Assembleia Regional", c.FORMULARIO_DELEGADO, c.CARGO_DELEGADO),
	("Comissão fiscal", c.FORMULARIO_COMISSAO_FISCAL, c.CARGO_COMISSAO_FISCAL),
	("Diretoria", c.FORMULARIO_DIRETORIA, None),
)


def get_context(context):
	context.no_cache = 1
	uel_data = get_uel_cached(use_cache=False) or {}
	context.logo = uel_data.get("logo")
	context.nome_uel = uel_data.get("nome_da_uel") or ""

	name = frappe.form_dict.get("assembleia") or ""
	context.encontrada = bool(name and frappe.db.exists(c.DOCTYPE_ASSEMBLEIA, name))
	if not context.encontrada:
		return context
	assembleia = frappe.db.get_value(c.DOCTYPE_ASSEMBLEIA, name, ["titulo", "data", "local"], as_dict=True)
	context.titulo = assembleia.titulo
	context.local = assembleia.local
	dados = dados_publicos(name)
	por_cargo = {g["cargo"]: g["candidaturas"] for g in dados["cargos"]}
	doc = frappe.get_doc(c.DOCTYPE_ASSEMBLEIA, name)
	formularios = {f["chave"]: f for f in formularios_da_assembleia(doc, configuracoes())}
	# Uma seção por cargo previsto na pauta, com ou sem candidatos, e o estado da inscrição.
	context.secoes = [
		{
			"titulo": titulo,
			"chapas": cargo is None,
			"inscritos": dados["chapas"] if cargo is None else por_cargo.get(cargo, []),
			"formulario": formularios[chave],
		}
		for titulo, chave, cargo in SECOES
		if formularios.get(chave, {}).get("previsto")
	]
	return context
