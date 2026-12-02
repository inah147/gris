"""Rotinas agendadas do provedor Axon. Não fazem nada se o provedor não for o Axon."""

from __future__ import annotations

import frappe
from frappe.utils import getdate, nowdate

from .config import DOCTYPE, obter_config
from .orcamento import gasto_do_mes


def _axon_configurado():
	cfg = obter_config()
	if not (cfg.usa_axon and cfg.axon_base_url and cfg.axon_api_key):
		return None
	return cfg


def sincronizar_assistants_diario() -> None:
	cfg = _axon_configurado()
	if not cfg:
		return
	from .axon_admin import sincronizar_assistants

	try:
		sincronizar_assistants(cfg)
	except Exception:
		frappe.log_error(title="Falha ao sincronizar assistants do Axon")


def verificar_alerta_de_gasto() -> None:
	"""Avisa os System Managers uma vez por mês quando o gasto passa do percentual."""
	cfg = _axon_configurado()
	if not cfg or cfg.axon_alerta_percentual <= 0 or cfg.axon_orcamento_mensal <= 0:
		return

	mes = getdate(nowdate()).strftime("%Y-%m")
	if frappe.db.get_single_value(DOCTYPE, "axon_ultimo_alerta_mes") == mes:
		return

	gasto = gasto_do_mes()
	percentual = gasto / cfg.axon_orcamento_mensal * 100
	if percentual < cfg.axon_alerta_percentual:
		return

	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	destinatarios = [
		u
		for u in frappe.get_all(
			"Has Role",
			filters={"role": "System Manager", "parenttype": "User"},
			pluck="parent",
			distinct=True,
		)
		if u not in ("Administrator", "Guest") and frappe.db.get_value("User", u, "enabled")
	]
	if destinatarios:
		enqueue_create_notification(
			destinatarios,
			{
				"type": "Alert",
				"document_type": DOCTYPE,
				"document_name": DOCTYPE,
				"subject": (
					f"Gasto de IA no Axon em {percentual:.0f}% do orçamento do mês "
					f"(US$ {gasto:.2f} de US$ {cfg.axon_orcamento_mensal:.2f})."
				),
			},
		)
	frappe.db.set_single_value(DOCTYPE, "axon_ultimo_alerta_mes", mes)
