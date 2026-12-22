"""Portal access helpers (role-based) under API namespace.

Exposed as gris.api.portal_access.* so pages and potential client code
can import a single stable module. Not whitelisted because these
helpers are server-side; whitelist only if you need to call from client.
"""

from __future__ import annotations

from collections.abc import Iterable

import frappe

from gris.api.portal_cache_utils import get_uel_cached

# Sidebar logical structure (order preserved)
SIDEBAR_STRUCTURE: list[dict[str, object]] = [
	{"label": "Início", "path": "/inicio"},
	{
		"label": "Meu Painel",
		"path": "/meu_painel",
		"children": [
			{"label": "Minha ficha", "path": "/meu_painel/minha_ficha"},
			{"label": "Contribuição Mensal", "path": "/meu_painel/contribuicao"},
			{"label": "Atividades", "path": "/meu_painel/atividades"},
		],
	},
	{
		"label": "Associados",
		"path": "/associados",
		"children": [
			{"label": "Visão Geral", "path": "/associados/dashboard"},
			{"label": "Lista de Associados", "path": "/associados/lista"},
			{"label": "Importar Associados", "path": "/associados/importar"},
		],
	},
	{
		"label": "Novos Associados",
		"path": "/recepcao",
		"children": [
			{"label": "Visão Geral", "path": "/recepcao/visao_geral"},
			{"label": "Lista de Novos Associados", "path": "/recepcao/novos_associados"},
			{"label": "Agenda de Visitas", "path": "/recepcao/agenda_visitas"},
			{"label": "Fila de espera", "path": "/recepcao/fila_espera"},
			{"label": "Respostas da Pesquisa", "path": "/recepcao/pesquisa_novos_respostas"},
		],
	},
	{
		"label": "Financeiro",
		"path": "/financeiro",
		"children": [
			{"label": "Visão Geral", "path": "/financeiro/dashboard"},
			{"label": "Contribuições Mensais", "path": "/financeiro/contribuicoes"},
			{"label": "Pagamentos de atividades", "path": "/financeiro/atividades"},
			{"label": "Contas e Carteiras", "path": "/financeiro/contas"},
			{"label": "Extrato", "path": "/financeiro/extrato"},
			{"label": "Conciliação", "path": "/financeiro/conciliacao"},
			{"label": "Despesas Mensais", "path": "/financeiro/despesas"},
			{"label": "Previsão Orçamentária", "path": "/financeiro/previsao_orcamentaria"},
			{"label": "Relatórios", "path": "/financeiro/relatorios"},
			{"label": "Pareceres", "path": "/financeiro/pareceres"},
		],
	},
	{
		"label": "Calendário",
		"path": "/calendario",
		"children": [
			{"label": "Calendário", "path": "/calendario"},
			{"label": "Atividades", "path": "/calendario/atividades"},
			{"label": "Locais", "path": "/calendario/locais"},
		],
	},
	{
		"label": "Gestão de Adultos",
		"path": "/gestao_adultos",
		"children": [
			{"label": "Organograma", "path": "/gestao_adultos/organograma"},
			{"label": "ATVs", "path": "/gestao_adultos/atvs"},
			{"label": "Minha Entrevista", "path": "/gestao_adultos/minha_entrevista"},
			{"label": "Entrevistas", "path": "/gestao_adultos/entrevista_competencias"},
		],
	},
	{
		"label": "Compras",
		"path": "/compras",
		"children": [
			{"label": "Comprar", "path": "/compras/solicitar"},
			{"label": "Minhas solicitações", "path": "/compras/minhas_solicitacoes"},
			{"label": "Lista de compras", "path": "/compras/fila"},
			{"label": "Catálogo", "path": "/compras/catalogo"},
		],
	},
	{
		"label": "Manutenção",
		"path": "/manutencao",
		"children": [
			{"label": "Solicitar manutenção", "path": "/manutencao/solicitar"},
			{"label": "Próximas manutenções", "path": "/manutencao/acompanhamento"},
			{"label": "Gestão", "path": "/manutencao/gestao"},
		],
	},
	{
		"label": "Projetos",
		"path": "/projetos",
		"children": [
			{"label": "Projetos", "path": "/projetos/visao_geral"},
			{"label": "Novo projeto", "path": "/projetos/cadastrar_novo_projeto"},
		],
	},
	{
		"label": "Captação de Recursos",
		"path": "/captacao",
		"children": [
			{"label": "Acompanhamento", "path": "/captacao/acompanhamento"},
			{"label": "Nova ideia", "path": "/captacao/nova_ideia"},
			{"label": "Documentos", "path": "/captacao/documentos"},
		],
	},
	{
		"label": "Gestão de Tarefas",
		"path": "/gestao_tarefas",
		"children": [
			{"label": "Quadros", "path": "/gestao_tarefas"},
			{"label": "Minhas tarefas", "path": "/gestao_tarefas/tarefas"},
		],
	},
	{
		"label": "Festas",
		"path": "/festas",
		"children": [
			{"label": "Nova festa", "path": "/festas/nova_festa"},
			{"label": "Todas as festas", "path": "/festas/todas_festas"},
			{"label": "Portaria", "path": "/festas/portaria"},
		],
	},
	{
		"label": "Painel do Responsável",
		"path": "/responsavel",
		"children": [
			{"label": "Meus dados", "path": "/responsavel/meus_dados"},
			{"label": "Beneficiários", "path": "/responsavel/beneficiarios"},
			{"label": "Contribuições", "path": "/responsavel/contribuicoes"},
			{"label": "Atividades", "path": "/responsavel/atividades"},
			{"label": "Pesquisa de Novos Associados", "path": "/responsavel/pesquisa_novos"},
		],
	},
	{
		"label": "Administração",
		"path": "/administracao",
		"children": [
			{"label": "Unidades Organizacionais", "path": "/administracao/unidades_organizacionais"},
			{"label": "Funções", "path": "/administracao/funcoes"},
			{"label": "Documentos", "path": "/administracao/transparencia"},
			{"label": "Assembleias", "path": "/administracao/assembleias"},
			{"label": "Ofícios", "path": "/administracao/oficios"},
		],
	},
	{
		"label": "Sugestões e Problemas",
		"path": "/sugestoes",
		"children": [
			{"label": "Nova solicitação", "path": "/sugestoes/nova"},
			{"label": "Acompanhamento", "path": "/sugestoes/acompanhamento"},
		],
	},
	{"label": "Transparência", "path": "/portal_transparencia"},
]

PORTAL_MODULE_ICON_MAP: dict[str, str] = {
	"/meu_painel": "circle-user",
	"/administracao": "building-2",
	"/captacao": "hand-coins",
	"/associados": "users",
	"/calendario": "calendar-days",
	"/financeiro": "banknote",
	"/projetos": "folder-kanban",
	"/recepcao": "user-plus",
	"/gestao_adultos": "graduation-cap",
	"/compras": "shopping-cart",
	"/manutencao": "wrench",
	"/responsavel": "user",
	"/portal_transparencia": "file-text",
	"/festas": "party-popper",
	"/gestao_tarefas": "list-checks",
	"/sugestoes": "message-square-warning",
}

SIDEBAR_ICON_MAP: dict[str, str] = {
	"/inicio": "house",
	**PORTAL_MODULE_ICON_MAP,
	"/meu_painel/minha_ficha": "id-card",
	"/meu_painel/contribuicao": "wallet-cards",
	"/meu_painel/atividades": "tent",
	"/associados/dashboard": "layout-dashboard",
	"/associados/lista": "list",
	"/associados/importar": "upload",
	"/recepcao/visao_geral": "layout-dashboard",
	"/recepcao/novos_associados": "table",
	"/recepcao/agenda_visitas": "calendar-days",
	"/recepcao/fila_espera": "clock-3",
	"/recepcao/pesquisa_novos_respostas": "clipboard-list",
	"/calendario/atividades": "tent",
	"/financeiro/dashboard": "layout-dashboard",
	"/financeiro/contribuicoes": "wallet-cards",
	"/financeiro/atividades": "tent",
	"/financeiro/contas": "landmark",
	"/financeiro/extrato": "receipt-text",
	"/financeiro/conciliacao": "arrow-left-right",
	"/financeiro/despesas": "receipt",
	"/financeiro/previsao_orcamentaria": "target",
	"/financeiro/relatorios": "clipboard-list",
	"/financeiro/pareceres": "file-search",
	"/administracao/unidades_organizacionais": "network",
	"/administracao/funcoes": "briefcase",
	"/administracao/transparencia": "folder-open",
	"/administracao/assembleias": "landmark",
	"/administracao/oficios": "file-text",
	"/captacao/acompanhamento": "square-kanban",
	"/captacao/nova_ideia": "lightbulb",
	"/captacao/documentos": "file-check",
	"/gestao_adultos/organograma": "network",
	"/gestao_adultos/atvs": "file-pen-line",
	"/gestao_adultos/minha_entrevista": "clipboard-list",
	"/gestao_adultos/entrevista_competencias": "list-check",
	"/compras/solicitar": "shopping-bag",
	"/compras/minhas_solicitacoes": "list",
	"/compras/fila": "shopping-cart",
	"/compras/catalogo": "book-open",
	"/manutencao/solicitar": "hammer",
	"/manutencao/acompanhamento": "calendar-clock",
	"/manutencao/gestao": "list-todo",
	"/projetos/visao_geral": "layout-dashboard",
	"/projetos/cadastrar_novo_projeto": "plus",
	"/responsavel/meus_dados": "shield-user",
	"/responsavel/beneficiarios": "users",
	"/responsavel/contribuicoes": "wallet-cards",
	"/responsavel/atividades": "tent",
	"/responsavel/pesquisa_novos": "search",
	"/festas/nova_festa": "calendar-plus",
	"/festas/todas_festas": "list",
	"/festas/festa": "party-popper",
	"/festas/portaria": "scan-qr-code",
	"/gestao_tarefas/tarefas": "square-check-big",
	"/sugestoes/nova": "file-plus",
	"/sugestoes/acompanhamento": "square-kanban",
}

# Mapping: path -> allowed roles.
#   "All"    = qualquer usuário autenticado
#   "Public" = acessível inclusive para Guest (sem login)
PAGE_ROLES: dict[str, list[str]] = {
	"/inicio": ["All"],
	"/403": ["All"],
	# Meu Painel: qualquer pessoa logada que tenha cadastro de Associado. O cadastro (e,
	# na contribuição, a categoria) é conferido em `_acesso_meu_painel`.
	"/meu_painel": ["All"],
	"/meu_painel/minha_ficha": ["All"],
	"/meu_painel/contribuicao": ["All"],
	"/meu_painel/atividades": ["All"],
	# Administração é aberta para leitura: a estrutura da UEL é informação de todo
	# mundo. Só editar é restrito, e isso é checado nos endpoints ("Gestor da UEL").
	"/administracao": ["All"],
	"/administracao/unidades_organizacionais": ["All"],
	"/administracao/funcoes": ["All"],
	# Esta não: mostra o que ainda não foi publicado e só serve para editar.
	"/administracao/transparencia": ["Gestor da UEL"],
	# Assembleias: o papel próprio e a gestão da UEL. Os endpoints conferem de novo.
	"/administracao/assembleias": ["Gestor de Assembleias", "Gestor da UEL"],
	"/administracao/assembleias/configuracoes": ["Gestor de Assembleias", "Gestor da UEL"],
	"/administracao/assembleias/assembleia": ["Gestor de Assembleias", "Gestor da UEL"],
	# Formulários: qualquer pessoa logada; o vínculo e a elegibilidade são checados no envio.
	"/assembleias/candidatura": ["All"],
	"/assembleias/assunto_geral": ["All"],
	"/assembleias/candidaturas": ["Public"],  # página pública de candidatos
	# Captação é aberta a quem está logado: qualquer associado ou responsável propõe
	# uma ideia. O que cada um vê e decide sai da lotação, nos endpoints.
	"/captacao": ["All"],
	"/captacao/acompanhamento": ["All"],
	"/captacao/nova_ideia": ["All"],
	"/captacao/projeto": ["All"],
	"/captacao/detalhamento": ["All"],
	"/captacao/documentos": ["All"],
	"/gestao_tarefas": ["All"],
	"/gestao_tarefas/tarefas": ["All"],
	"/responsavel": ["Responsavel"],
	"/responsavel/meus_dados": ["Responsavel"],
	"/responsavel/beneficiarios": ["Responsavel"],
	"/responsavel/contribuicoes": ["Responsavel"],
	"/responsavel/atividades": ["Responsavel"],
	"/responsavel/pesquisa_novos": ["Responsavel"],
	"/associados": [
		"Gestor de Associados",
		"Visualizador Associados",
		"Visualizador de Métricas de Associados",
	],
	"/associados/dashboard": [
		"Gestor de Associados",
		"Visualizador Associados",
		"Visualizador de Métricas de Associados",
	],
	"/associados/lista": ["Gestor de Associados", "Visualizador Associados"],
	"/associados/detalhe": [
		"Gestor de Associados",
		"Visualizador Associados",
		"Gestor de Adultos",
	],
	"/associados/responsavel": [
		"Gestor de Associados",
		"Visualizador Associados",
		"Gestor de Adultos",
	],
	"/associados/importar": ["Gestor de Associados"],
	"/recepcao": ["Recepcao"],
	"/recepcao/visao_geral": ["Recepcao"],
	"/recepcao/novos_associados": ["Recepcao"],
	"/recepcao/ficha_registro": ["Recepcao"],
	"/recepcao/agenda_visitas": ["Recepcao"],
	"/recepcao/fila_espera": ["Recepcao"],
	"/recepcao/pesquisa_novos_respostas": ["Recepcao"],
	"/financeiro": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/dashboard": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/contribuicoes": [
		"Gestor Contribuição Mensal",
		"Visualizador Contribuição Mensal",
		"Visualizador Contribuição Mensal da Seção",
	],
	"/financeiro/contribuicao": [
		"Gestor Contribuição Mensal",
		"Visualizador Contribuição Mensal",
		"Visualizador Contribuição Mensal da Seção",
	],
	# Repasses e finalização das atividades cobradas pelo Gris: o Visualizador só lê
	# (gris.api.atividades.financeiro confere de novo em cada endpoint).
	"/financeiro/atividades": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/contas": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/extrato": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/conciliacao": ["Gestor Financeiro"],
	"/financeiro/despesas": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/previsao_orcamentaria": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/relatorios": ["Visualizador Financeiro", "Gestor Financeiro"],
	"/financeiro/pareceres": ["Visualizador Financeiro", "Gestor Financeiro", "Editor de Parecer"],
	"/portal_transparencia": ["Public"],  # totalmente público
	"/calendario": ["Visualizador Calendario", "Gestor Calendario", "Editor Calendario"],
	"/calendario/importar": ["Gestor Calendario"],
	# O coordenador sem papel do calendário também abre a lista e a página das atividades que
	# coordena: a página confere isso sozinha (gris.api.atividades.permissoes).
	"/calendario/atividades": [
		"Visualizador Calendario",
		"Gestor Calendario",
		"Editor Calendario",
		"Visualizador Financeiro",
		"Gestor Financeiro",
	],
	# Locais e visitas técnicas: papéis do calendário. Quem coordena atividade por vir também
	# abre e edita (a página e os endpoints conferem: gris.api.atividades.permissoes).
	"/calendario/locais": ["Visualizador Calendario", "Gestor Calendario", "Editor Calendario"],
	# Ofícios (em Administração desde 12/2026): papel Ofícios e quem edita o calendário. O
	# coordenador sem papel também abre, pela aba Ofícios da atividade dele (a página e os
	# endpoints conferem: gris.api.oficios.permissoes).
	"/administracao/oficios": ["Oficios", "Gestor Calendario", "Editor Calendario"],
	# O organograma é a estrutura do grupo, aberta a qualquer pessoa logada. O índice
	# do módulo acompanha porque o breadcrumb da página aponta para ele — e filtra os
	# próprios cards por acesso (ver www/gestao_adultos/index.py).
	"/gestao_adultos": ["All"],
	"/gestao_adultos/organograma": ["All"],
	# Diferente do organograma: a página inteira é de gestão, e mostra pendência de
	# documento de cada voluntário.
	"/gestao_adultos/atvs": ["Gestor de Adultos", "Gestor da UEL", "Gestor de Associados"],
	"/gestao_adultos/entrevista_competencias": ["Gestor de Adultos"],
	"/gestao_adultos/respostas_entrevista": ["Gestor de Adultos"],
	"/gestao_adultos/minha_entrevista": ["All"],
	# Qualquer pessoa do grupo solicita compras e consulta o catálogo. O que cada uma
	# pode fazer em cada área (comprar, cadastrar distintivo, editar item) é decidido
	# por gris.api.compras.permissoes, nas páginas e nos endpoints.
	"/compras": ["All"],
	"/compras/solicitar": ["All"],
	"/compras/minhas_solicitacoes": ["All"],
	"/compras/solicitacao": ["All"],
	"/compras/catalogo": ["All"],
	"/compras/fila": [
		"Gestor de Metodos",
		"Gestor de Manutencao",
		"Gestor Administrativo",
		"Gestor Financeiro",
	],
	# Pedir e acompanhar manutenção é aberto a qualquer pessoa logada, responsáveis
	# inclusive: quem frequenta a sede vê o que quebrou. Organizar a fila é da equipe
	# de manutenção — e os endpoints checam o papel de novo.
	"/manutencao": ["All"],
	"/manutencao/solicitar": ["All"],
	"/manutencao/acompanhamento": ["All"],
	"/manutencao/gestao": ["Gestor de Manutencao"],
	"/projetos": ["Visualizador de projetos", "Editor de projetos"],
	"/projetos/visao_geral": ["Visualizador de projetos", "Editor de projetos"],
	"/projetos/meus_projetos": ["Visualizador de projetos", "Editor de projetos"],
	"/projetos/cadastrar_novo_projeto": ["Editor de projetos"],
	"/projetos/projeto": ["Visualizador de projetos", "Editor de projetos"],
	"/projetos/aprovacao_projeto": ["Visualizador de projetos", "Editor de projetos"],
	"/projetos/projeto_aprovado": ["Visualizador de projetos", "Editor de projetos"],
	"/festas": ["Visualizador de festas", "Gestor de festas", "Portaria"],
	"/festas/nova_festa": ["Gestor de festas"],
	"/festas/todas_festas": ["Visualizador de festas", "Gestor de festas"],
	"/festas/festa": ["Visualizador de festas", "Gestor de festas"],
	"/festas/relatorio": ["Visualizador de festas", "Gestor de festas"],
	"/festas/portaria": ["Gestor de festas", "Portaria"],
	# Reportar é aberto a qualquer pessoa autenticada; acompanhar o quadro exige
	# papel, para não expor a discussão interna aos responsáveis. A permissão de
	# triagem (mover card, alocar responsável) é verificada nos endpoints.
	"/sugestoes": ["Acompanhamento de Sugestoes", "Desenvolvedor"],
	"/sugestoes/nova": ["All"],
	"/sugestoes/acompanhamento": ["Acompanhamento de Sugestoes", "Desenvolvedor"],
	# Todo usuário logado vê os próprios acessos e pede novos, responsáveis inclusive.
	"/acessos": ["All"],
	"/acessos/gestao": ["Gestor de Acessos"],
	# Atalhos da barra inferior e da página inicial: cada um escolhe os seus.
	"/preferencias": ["All"],
	# Central de notificações: cada um vê só as próprias (as APIs filtram pela sessão).
	"/notificacoes": ["All"],
}

# Páginas marcadas como "estritas": mesmo System Manager deve ter uma das roles listadas.
STRICT_PORTAL_PAGES = {
	"/financeiro/contribuicoes",
	"/financeiro/contribuicao",
	"/responsavel",
	"/responsavel/meus_dados",
	"/responsavel/beneficiarios",
	"/responsavel/atividades",
	"/responsavel/pesquisa_novos",
	# Só o Gestor da UEL mexe na transparência, e o System Manager não é exceção.
	"/administracao/transparencia",
}


def _get_user_roles(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	try:
		return frappe.get_roles(user)
	except Exception:  # pragma: no cover
		return []


def _get_responsavel_name(user: str | None = None) -> str | None:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return None

	responsavel_name = frappe.db.get_value("Responsavel", {"email": user}, "name")
	if responsavel_name:
		return str(responsavel_name)

	associado_name = frappe.db.get_value("Associado", {"id_escoteiros": user}, "name")
	if not associado_name:
		return None

	associado_cpf_hash = frappe.db.get_value("Associado", associado_name, "cpf")
	if associado_cpf_hash and frappe.db.exists("Responsavel", associado_cpf_hash):
		return str(associado_cpf_hash)

	vinculado = frappe.db.get_value(
		"Responsavel Vinculo", {"beneficiario_associado": associado_name}, "responsavel"
	)
	return str(vinculado) if vinculado else None


def _has_beneficiario_em_integracao(user: str | None = None) -> bool:
	responsavel_name = _get_responsavel_name(user)
	if not responsavel_name:
		return False

	return bool(
		frappe.db.exists(
			"Responsavel Vinculo",
			{"responsavel": responsavel_name, "beneficiario_novo_associado": ["is", "set"]},
		)
	)


def _responsavel_has_associado_access(associado_name: str | None, user: str | None = None) -> bool:
	if not associado_name:
		return False

	responsavel_name = _get_responsavel_name(user)
	if not responsavel_name:
		return False

	return bool(
		frappe.db.exists(
			"Responsavel Vinculo",
			{"responsavel": responsavel_name, "beneficiario_associado": associado_name},
		)
	)


def _has_minha_entrevista(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False

	associado_name = frappe.db.get_value("Associado", {"id_escoteiros": user}, "name")
	if not associado_name:
		return False

	return bool(frappe.db.exists("Entrevista por Competencias", {"associado": associado_name}))


MEU_PAINEL = "/meu_painel"
MEU_PAINEL_CONTRIBUICAO = "/meu_painel/contribuicao"


def _acesso_meu_painel(path: str, user: str | None = None) -> bool:
	"""Meu Painel é a área do próprio associado: sem cadastro de Associado, não há o que mostrar.

	Vale até para o System Manager — o módulo vazio na barra lateral seria pior que nenhum.
	A contribuição mensal só existe para as categorias que contribuem (o beneficiário).
	"""
	user = user or frappe.session.user
	if not user or user == "Guest":
		return False

	categoria = frappe.db.get_value("Associado", {"id_escoteiros": user}, "categoria")
	if categoria is None:
		return False
	if path == MEU_PAINEL_CONTRIBUICAO:
		from gris.api.financeiro.contribuicoes import CATEGORIAS_CONTRIBUINTES

		return categoria in CATEGORIAS_CONTRIBUINTES
	return True


def user_has_access(path: str, user: str | None = None, roles: Iterable[str] | None = None) -> bool:
	if path == MEU_PAINEL or path.startswith(f"{MEU_PAINEL}/"):
		return _acesso_meu_painel(path, user)
	roles = list(roles) if roles else _get_user_roles(user)
	allowed = PAGE_ROLES.get(path)
	if path == "/responsavel/pesquisa_novos" and not _has_beneficiario_em_integracao(user):
		return False
	if path == "/associados/detalhe" and "Responsavel" in roles:
		form_dict = getattr(frappe.local, "form_dict", {}) or {}
		associado_name = form_dict.get("name")
		if _responsavel_has_associado_access(associado_name, user):
			return True
	# O responsável abre a própria página de detalhes, e só a própria: o telefone e os
	# hobbies das outras famílias não são dado que uma família veja da outra.
	if path == "/associados/responsavel" and "Responsavel" in roles:
		form_dict = getattr(frappe.local, "form_dict", {}) or {}
		if form_dict.get("name") and form_dict.get("name") == _get_responsavel_name(user):
			return True
	if "System Manager" in roles and (path not in STRICT_PORTAL_PAGES):
		return True
	if not allowed:
		# Página não mapeada => permitir (fail open) para não quebrar páginas novas
		return True
	if "Public" in allowed:
		return True  # disponível inclusive para Guest
	if "All" in allowed and frappe.session.user != "Guest":
		return True
	return any(r in allowed for r in roles)


@frappe.whitelist()
def _filter_items(
	items: list[dict[str, object]],
	roles: list[str],
	has_minha_entrevista: bool,
) -> list[dict[str, object]]:
	filtered: list[dict[str, object]] = []
	for item in items:
		path = item.get("path")  # type: ignore[arg-type]
		if path == "/gestao_adultos/minha_entrevista" and not has_minha_entrevista:
			continue
		children = item.get("children") or []
		has_access = user_has_access(path, roles=roles) if path else False
		filtered_children = _filter_items(children, roles, has_minha_entrevista) if children else []
		if has_access or filtered_children:
			new_item = {k: v for k, v in item.items() if k != "children"}
			if filtered_children:
				new_item["children"] = filtered_children
			filtered.append(new_item)
	return filtered


def _normalize_path(path: str | None) -> str:
	if not path:
		return "/"
	normalized = path if path.startswith("/") else f"/{path}"
	if len(normalized) > 1:
		normalized = normalized.rstrip("/")
	return normalized or "/"


def _is_current_path(target_path: str, current_path: str) -> bool:
	target = _normalize_path(target_path)
	current = _normalize_path(current_path)

	if target == "/inicio":
		return current == "/" or current == "/inicio" or current.startswith("/inicio/")

	if current == target:
		return True

	return current.startswith(f"{target}/")


def _lucide_icon_markup(icon_name: str | None) -> str | None:
	if not icon_name:
		return None

	return (
		f'<svg class="ds-lucide" aria-hidden="true" focusable="false" viewBox="0 0 24 24">'
		f'<use href="/assets/gris/design_system/icons/lucide/sprite.svg#{icon_name}" /></svg>'
	)


def _to_design_system_sidebar_items(
	items: list[dict[str, object]],
	current_path: str,
) -> list[dict[str, object]]:
	menu: list[dict[str, object]] = []
	atual = _normalize_path(current_path)
	# Quando um irmão bate exatamente com a rota, só ele é o atual: "/gestao_tarefas"
	# (Quadros) é prefixo de "/gestao_tarefas/tarefas" e não pode roubar o destaque.
	ha_exato = any(
		not item.get("children") and item.get("path") and _normalize_path(str(item.get("path"))) == atual
		for item in items
	)

	for item in items:
		label_value = item.get("label")
		path_value = item.get("path")
		children_value = item.get("children")

		label = str(label_value).strip() if label_value else ""
		path = _normalize_path(str(path_value)) if path_value else ""
		children = children_value if isinstance(children_value, list) else []
		icon = _lucide_icon_markup(SIDEBAR_ICON_MAP.get(path)) if path else None

		if not label:
			continue

		if children:
			submenu_items = _to_design_system_sidebar_items(children, current_path)
			if not submenu_items:
				continue

			submenu: dict[str, object] = {
				"type": "submenu",
				"label": label,
				"open": bool(path and _is_current_path(path, current_path)),
				"items": submenu_items,
			}

			if icon:
				submenu["icon"] = icon

			if path and _is_current_path(path, current_path):
				submenu["attrs"] = {"aria-current": "page"}

			menu.append(submenu)
			continue

		if not path:
			continue

		menu.append(
			{
				"type": "item",
				"label": label,
				"icon": icon,
				"url": path,
				"current": (path == atual) if ha_exato else _is_current_path(path, current_path),
			}
		)

	return menu


def _to_portal_breadcrumb_items(
	items: list[dict[str, object]],
	current_path: str | None,
) -> list[dict[str, str | None]]:
	target_path = _normalize_path(current_path)
	exact_match: list[dict[str, str | None]] | None = None
	prefix_match: list[dict[str, str | None]] = []

	def _walk(
		nodes: list[dict[str, object]],
		trail: list[dict[str, str | None]],
	) -> bool:
		nonlocal exact_match, prefix_match

		for item in nodes:
			children_value = item.get("children")
			children = children_value if isinstance(children_value, list) else []

			label_value = item.get("label")
			label = str(label_value).strip() if label_value else ""

			path_value = item.get("path")
			path = _normalize_path(str(path_value)) if path_value else None

			next_trail = trail
			if label and path:
				crumb = {"label": label, "url": path}
				next_trail = [*trail, crumb]

				if path == target_path:
					exact_match = next_trail
					return True

				if _is_current_path(path, target_path) and len(next_trail) > len(prefix_match):
					prefix_match = next_trail

			if children and _walk(children, next_trail):
				return True

		return False

	_walk(items, [])
	match = exact_match or prefix_match
	if not match:
		return []

	breadcrumbs = [dict(item) for item in match]
	breadcrumbs[-1]["url"] = None
	return breadcrumbs


@frappe.whitelist()
def build_sidebar(user: str | None = None) -> list[dict[str, object]]:
	roles = _get_user_roles(user)
	has_minha_entrevista = _has_minha_entrevista(user)
	return _filter_items(SIDEBAR_STRUCTURE, roles, has_minha_entrevista)


# Sem @frappe.whitelist(): recebe o objeto de contexto Jinja da página e só é
# chamada pelos controladores em gris/www.
def enrich_context(context, current_path: str):
	# Sidebar items
	sidebar_items = build_sidebar()
	breadcrumb_path = context.get("active_link") or current_path
	context.sidebar_items = sidebar_items
	context.sidebar_menu_ds = _to_design_system_sidebar_items(sidebar_items, current_path)
	context.sidebar_icons = SIDEBAR_ICON_MAP
	context.portal_breadcrumbs = _to_portal_breadcrumb_items(sidebar_items, breadcrumb_path)
	context.access_denied = not user_has_access(current_path)

	# Atalhos da barra inferior do celular, escolhidos em /preferencias.
	# Import local: preferencias importa deste módulo.
	from gris.api.preferencias import barra_inferior

	context.barra_inferior = barra_inferior(frappe.session.user, sidebar_items)

	# Descobrir filhos do grupo atual (para navegação móvel simplificada)
	current_children: list[dict[str, object]] = []
	for item in sidebar_items:
		path = item.get("path")  # type: ignore[arg-type]
		children = item.get("children") or []
		if children and isinstance(path, str) and current_path.startswith(path):
			current_children = children  # type: ignore[assignment]
			break
	context.current_group_children = current_children

	# UEL Info (Logo and Title) - Centralized
	uel_data = get_uel_cached() or {}
	if not context.get("portal_logo"):
		context.portal_logo = uel_data.get("logo")
	if uel_data.get("nome_da_uel"):
		# Nome da UEL sob a marca na barra lateral; independe do sidebar_title da página.
		context.portal_uel_nome = " ".join(
			parte for parte in (uel_data.get("tipo_uel"), uel_data.get("nome_da_uel")) if parte
		)
		if not context.get("sidebar_title"):
			context.sidebar_title = context.portal_uel_nome
	if not context.get("sidebar_title"):
		context.sidebar_title = "Portal"

	# Informações do usuário
	user = frappe.session.user
	if user and user != "Guest":
		user_data = frappe.db.get_value("User", user, ["email", "user_image"], as_dict=True) or {}
		try:
			full_name = frappe.utils.get_fullname(user)
		except Exception:  # pragma: no cover
			full_name = user
		context.user_display_name = full_name
		context.user_email = user_data.get("email") or user
		context.user_avatar_url = user_data.get("user_image")
		context.user_initial = (full_name[0] if full_name else user[0]).upper()
		roles = _get_user_roles(user)
		context.is_system_manager = "System Manager" in roles
		context.is_guest_user = False

		# Itens do portal de acessos no menu do usuário. Import local: o módulo de
		# permissões do portal não deve depender deste.
		from gris.api.acessos.permissoes import eh_gestor, pode_usar_portal

		context.pode_ver_acessos = pode_usar_portal(user)
		context.pode_gerir_acessos = eh_gestor(user)

		# Import local: busca_global importa deste módulo.
		from gris.api.busca_global import paginas_da_busca

		context.busca_paginas = paginas_da_busca(sidebar_items, roles)
	else:
		context.user_display_name = None
		context.user_email = None
		context.user_avatar_url = None
		context.user_initial = None
		context.is_system_manager = False
		context.is_guest_user = True
		context.pode_ver_acessos = False
		context.pode_gerir_acessos = False
		context.busca_paginas = []

	return context


def pode_conciliar(*doctypes: str) -> bool:
	"""True quando o usuário pode criar E editar todos os DocTypes informados.

	Usado pelas páginas de importação de extrato do /financeiro apenas para
	mostrar ou esconder as ações de upload; quem faz valer a permissão é o
	método de servidor que processa o arquivo.
	"""
	for doctype in doctypes:
		pode_criar = frappe.has_permission(doctype, ptype="create")
		pode_editar = frappe.has_permission(doctype, ptype="write")
		if not (pode_criar and pode_editar):
			return False
	return True
