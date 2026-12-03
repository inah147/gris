import frappe

from gris.api.ficha_associado import montar_ficha
from gris.api.portal_access import _responsavel_has_associado_access, enrich_context

no_cache = 1


def get_context(context):
	# Permissões iguais à lista de associados (rota '/associados/detalhe')
	if frappe.session.user == "Guest":
		# Sanitiza redirect_to para evitar open redirect
		redirect_path = "/associados/detalhe"
		frappe.local.flags.redirect_location = f"/login?redirect-to={redirect_path}"
		raise frappe.Redirect

	name = frappe.form_dict.get("name")
	context.active_link = "/associados"  # mantém grupo aberto
	enrich_context(context, "/associados/detalhe")

	if not name:
		context.not_found = True
		context.missing_reason = "Parâmetro 'name' não informado."
		return context

	try:
		doc = frappe.get_doc("Associado", name)
	except frappe.DoesNotExistError:
		context.not_found = True
		context.missing_reason = "Associado não encontrado."
		return context
	except Exception as e:  # pragma: no cover
		context.not_found = True
		context.missing_reason = f"Erro ao carregar associado: {e}"
		return context

	try:
		user_roles = set(frappe.get_roles())
	except Exception:
		user_roles = set()

	can_manage_member_admin = "Gestor de Associados" in user_roles
	is_linked_responsavel = "Responsavel" in user_roles and _responsavel_has_associado_access(doc.name)
	if "Responsavel" in user_roles and not can_manage_member_admin and not is_linked_responsavel:
		context.access_denied = True
		return context

	montar_ficha(
		context,
		doc,
		user_roles,
		can_manage_member_admin=can_manage_member_admin,
		is_linked_responsavel=is_linked_responsavel,
	)
	return context
