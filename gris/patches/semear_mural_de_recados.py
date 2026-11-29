"""Prepara o mural de recados: o papel de quem gerencia, o card dele no portal de
acessos, as categorias iniciais e as configurações.

Só insere. Um card, uma categoria ou uma configuração que já existem nunca são
sobrescritos: depois do primeiro migrate, quem decide é a gestão.

O papel é criado aqui, e não só pela fixture, porque patches ``post_model_sync`` rodam
antes da sincronização das fixtures, e o card de acesso precisa do papel.
"""

import frappe

from gris.api.acessos.constantes import ACESSO_DOCTYPE, TIPO_PAPEL
from gris.api.recados.constantes import (
	CATEGORIA_DOCTYPE,
	LIMITE_INDIVIDUAL_PADRAO,
	ROLE_GESTOR,
	SETTINGS_DOCTYPE,
)

TITULO_DO_CARD = "Gestão de recados"

CATEGORIAS = [
	# (nome, cor, ícone, ordem)
	("Aviso", "primary", "megaphone", 10),
	("Evento", "info", "calendar-days", 20),
	("Urgente", "destructive", "triangle-alert", 30),
	("Informativo", "muted", "info", 40),
]


def _garantir_papel() -> None:
	if frappe.db.exists("Role", ROLE_GESTOR):
		return
	frappe.get_doc({"doctype": "Role", "role_name": ROLE_GESTOR, "desk_access": 0}).insert(
		ignore_permissions=True
	)


def _semear_card_de_acesso() -> None:
	if frappe.db.exists(ACESSO_DOCTYPE, {"tipo": TIPO_PAPEL, "papel": ROLE_GESTOR}):
		return
	if frappe.db.exists(ACESSO_DOCTYPE, TITULO_DO_CARD):
		return
	frappe.get_doc(
		{
			"doctype": ACESSO_DOCTYPE,
			"ativo": 1,
			"titulo": TITULO_DO_CARD,
			"tipo": TIPO_PAPEL,
			"papel": ROLE_GESTOR,
			"icone": "megaphone",
			"ordem": 92,
			"solicitavel": 1,
			"descricao": "Publicação dos recados gerais do grupo.",
			"o_que_muda": (
				"Libera /recados/gestao: escreve, agenda, fixa e arquiva os recados do mural, "
				"escolhe quem vê cada um (responsáveis, escotistas, chefes de seção, por ramo ou "
				"seção) e os grupos de WhatsApp que recebem o aviso."
			),
		}
	).insert(ignore_permissions=True)


def _semear_categorias() -> None:
	for nome, cor, icone, ordem in CATEGORIAS:
		if frappe.db.exists(CATEGORIA_DOCTYPE, nome):
			continue
		frappe.get_doc(
			{"doctype": CATEGORIA_DOCTYPE, "nome": nome, "cor": cor, "icone": icone, "ordem": ordem}
		).insert(ignore_permissions=True)


def _semear_configuracoes() -> None:
	"""Começa com o grupo de recados gerais da recepção, que já existe."""
	settings = frappe.get_single(SETTINGS_DOCTYPE)
	if settings.limite_envio_individual and settings.grupos_permitidos:
		return
	if not settings.limite_envio_individual:
		settings.limite_envio_individual = LIMITE_INDIVIDUAL_PADRAO
	grupo_geral = (
		frappe.db.get_single_value("Configuracoes de Recepcao", "grupo_recados_gerais_whatsapp") or ""
	).strip()
	if grupo_geral and not settings.grupos_permitidos:
		settings.append("grupos_permitidos", {"rotulo": "Recados gerais", "grupo_jid": grupo_geral})
	settings.save(ignore_permissions=True)


def execute():
	_garantir_papel()
	_semear_card_de_acesso()
	_semear_categorias()
	_semear_configuracoes()
