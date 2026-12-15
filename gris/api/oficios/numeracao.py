"""Número do ofício: sequencial por ano, dado na emissão, nunca repetido nem reaproveitado.

O contador do ano fica em ``tabSeries`` (`OFICIO-<ano>`) e é lido com ``FOR UPDATE``: duas
emissões juntas esperam uma pela outra no banco. Ofício cancelado guarda o número; o
contador nunca volta. O formato (`Configuracoes de Oficios.formato_numero`) só muda a
forma de escrever: `{numero}` (três dígitos) e `{ano}` são obrigatórios.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, cstr, getdate

DOCTYPE = "Oficio"
CONFIG = "Configuracoes de Oficios"
FORMATO_PADRAO = "{numero}/{ano}"


def validar_formato(formato: str) -> None:
	formato = cstr(formato)
	if "{numero}" not in formato or "{ano}" not in formato:
		frappe.throw(_("O formato do número precisa ter {numero} e {ano}. Ex.: {numero}/{ano}."))
	resto = formato.replace("{numero}", "").replace("{ano}", "")
	if "{" in resto or "}" in resto:
		frappe.throw(_("O formato do número só aceita {numero} e {ano} entre chaves."))
	if len(formato) > 60:
		frappe.throw(_("O formato do número está longo demais."))


def formato_configurado() -> str:
	formato = cstr(frappe.db.get_singles_dict(CONFIG).get("formato_numero")).strip()
	return formato or FORMATO_PADRAO


def formatar(sequencia: int, ano: int, formato: str | None = None) -> str:
	formato = formato or formato_configurado()
	return formato.replace("{numero}", f"{cint(sequencia):03d}").replace("{ano}", str(cint(ano)))


def _chave_da_serie(ano: int) -> str:
	return f"OFICIO-{cint(ano)}"


def proximo_numero(ano: int | None = None) -> str:
	"""O número que a próxima emissão deve receber (só para mostrar; não reserva)."""
	ano = cint(ano) or getdate().year
	atual = frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s", (_chave_da_serie(ano),))
	return formatar(cint(atual[0][0] if atual else 0) + 1, ano)


def reservar_numero(oficio: str, ano: int | None = None) -> str:
	"""Dá ao ofício o próximo número do ano, uma vez só. Devolve o número.

	Dois bloqueios no banco, na ordem: a linha do ofício (emitir duas vezes o mesmo ofício
	não gasta dois números) e o contador do ano em ``tabSeries``. O contador é criado com
	``ON DUPLICATE KEY UPDATE``, que espera com bloqueio exclusivo. Quem chama faz o commit.
	"""
	linha = frappe.db.sql(
		"SELECT `numero` FROM `tabOficio` WHERE `name` = %s FOR UPDATE", (oficio,), as_dict=True
	)
	if not linha:
		frappe.throw(_("Ofício não encontrado."), frappe.DoesNotExistError)
	if linha[0].numero:
		return linha[0].numero
	ano = cint(ano) or getdate().year
	chave = _chave_da_serie(ano)
	frappe.db.sql(
		"INSERT INTO `tabSeries` (`name`, `current`) VALUES (%s, 0) "
		"ON DUPLICATE KEY UPDATE `current` = `current`",
		(chave,),
	)
	atual = cint(
		frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = %s FOR UPDATE", (chave,))[0][0]
	)
	sequencia = atual + 1
	numero = formatar(sequencia, ano)
	# Formato trocado no meio do ano pode colidir com um número antigo: pula até achar livre.
	while frappe.db.exists(DOCTYPE, {"numero": numero}):
		sequencia += 1
		numero = formatar(sequencia, ano)
	frappe.db.sql("UPDATE `tabSeries` SET `current` = %s WHERE `name` = %s", (sequencia, chave))
	frappe.db.set_value(
		DOCTYPE, oficio, {"numero": numero, "ano": ano, "sequencia": sequencia}, update_modified=False
	)
	return numero
