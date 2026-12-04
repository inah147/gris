"""Rota antiga: a entrada do módulo agora é /projetos/visao_geral."""

import frappe

no_cache = 1


def get_context(context):
	frappe.local.flags.redirect_location = "/projetos/visao_geral?escopo=meus"
	raise frappe.Redirect
