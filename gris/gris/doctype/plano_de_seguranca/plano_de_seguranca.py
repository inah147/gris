# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Plano de segurança de uma atividade do calendário (um por atividade, nome = atividade).

Criado na primeira abertura da aba Segurança, com os riscos e o checklist dos Anexos 1 e 3
(`gris.api.atividades.seguranca_padrao`). As regras de quem lê e quem grava, a busca dos
serviços e o PDF ficam em `gris.api.atividades.seguranca`; aqui fica só o que vale para
qualquer gravação, inclusive pelo Desk.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, cstr


def digitos(valor) -> str:
	return "".join(c for c in cstr(valor) if c.isdigit())


def cnpj_valido(cnpj) -> bool:
	"""CNPJ com 14 dígitos e os dois verificadores certos (módulo 11). Repetido não vale."""
	numeros = digitos(cnpj)
	if len(numeros) != 14 or len(set(numeros)) == 1:
		return False

	def verificador(base: str) -> str:
		pesos = list(range(len(base) - 7, 1, -1)) + list(range(9, 1, -1))
		resto = sum(int(d) * p for d, p in zip(base, pesos, strict=True)) % 11
		return "0" if resto < 2 else str(11 - resto)

	primeiro = verificador(numeros[:12])
	return numeros[12:] == primeiro + verificador(numeros[:12] + primeiro)


def formatar_cnpj(cnpj) -> str:
	"""00.000.000/0000-00; o que não tem 14 dígitos volta como veio."""
	n = digitos(cnpj)
	if len(n) != 14:
		return cstr(cnpj).strip()
	return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


class PlanodeSeguranca(Document):
	def validate(self):
		self._validar_cnpj()
		self._conferir_hospital()

	def _validar_cnpj(self):
		cnpj = cstr(self.empresa_cnpj).strip()
		if not cnpj:
			self.empresa_cnpj = ""
			return
		if not cnpj_valido(cnpj):
			frappe.throw(_("O CNPJ {0} não é válido. Confira os números.").format(cnpj))
		self.empresa_cnpj = formatar_cnpj(cnpj)

	def _conferir_hospital(self):
		# Hospital de referência é uma linha dos serviços: excluída a linha, volta ao automático.
		nomes = {linha.name for linha in self.get("servicos") or []}
		if self.hospital_referencia and self.hospital_referencia not in nomes:
			self.hospital_referencia = ""
		for linha in self.get("servicos") or []:
			if not cint(linha.conferido):
				linha.conferido_em = None
				linha.conferido_por = None
