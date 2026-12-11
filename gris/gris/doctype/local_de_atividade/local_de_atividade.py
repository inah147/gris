# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Lugar que o grupo já usou para atividades, com contatos e visitas técnicas.

A data da última visita (`ultima_visita`) é mantida pela `Visita Tecnica` concluída: ninguém
digita. O endereço segue o da atividade: texto livre ou um lugar do Google (place_id e
coordenadas), com a distância da sede calculada em fila.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cstr, flt

from gris.api.atividades.locais import problemas_dos_contatos


class LocaldeAtividade(Document):
	def validate(self):
		self.nome = " ".join(cstr(self.nome).split())
		if not self.nome:
			frappe.throw(_("Dê um nome ao local."))
		self._validar_contatos()
		self._normalizar_endereco()

	def _validar_contatos(self):
		linhas = []
		for linha in self.get("contatos") or []:
			for campo in ("pessoa", "funcao", "telefone", "email"):
				linha.set(campo, " ".join(cstr(linha.get(campo)).split()))
			if any(linha.get(c) for c in ("pessoa", "funcao", "telefone", "email")):
				linhas.append(linha)
		self.set("contatos", linhas)
		problemas = problemas_dos_contatos([linha.as_dict() for linha in linhas])
		if problemas:
			frappe.throw(problemas[0])

	def _normalizar_endereco(self):
		from gris.api.atividades.mapas import tem_coordenadas

		self.endereco = cstr(self.endereco).strip()
		self.cidade = cstr(self.cidade).strip()
		self.uf = cstr(self.uf).strip().upper()[:2]
		self.place_id = cstr(self.place_id).strip()
		if not tem_coordenadas(self.latitude, self.longitude):
			self.latitude = self.longitude = None
			self.place_id = ""
		if self._coordenadas_mudaram():
			self.distancia_sede_km = None
			self.duracao_sede_min = None
			self.rota_calculada_em = None

	def _coordenadas_mudaram(self) -> bool:
		antes = self.get_doc_before_save()
		if not antes:
			return False
		return (round(flt(antes.latitude), 7), round(flt(antes.longitude), 7)) != (
			round(flt(self.latitude), 7),
			round(flt(self.longitude), 7),
		)

	def on_update(self):
		from gris.api.atividades.mapas import enfileirar_rota_da_sede, tem_coordenadas

		if not tem_coordenadas(self.latitude, self.longitude):
			return
		if self.get_doc_before_save() and not self._coordenadas_mudaram() and self.rota_calculada_em:
			return
		enfileirar_rota_da_sede(self.name, "Local de Atividade")

	# Sem on_trash: o Frappe recusa excluir um local com visitas ou atividades ligadas
	# (LinkExistsError), e o histórico das visitas nunca some junto.
