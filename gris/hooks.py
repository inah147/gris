app_name = "gris"
app_title = "Gris"
app_publisher = "Grupo Escoteiro Professora Inah de Mello - 47/SP"
app_description = "App base para gestão complementar de Grupos Escoteiros"
app_email = "tecnologia@gepim.com.br"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "gris",
# 		"logo": "/assets/gris/logo.png",
# 		"title": "Gris",
# 		"route": "/gris",
# 		"has_permission": "gris.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/gris/css/gris.css"
app_include_js = "/assets/gris/js/pwa-init.js"

# include js, css files in header of web template
web_include_js = "/assets/gris/js/pwa-init.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "gris/public/scss/website"

# PWA: Use custom base template with PWA meta tags
base_template = "templates/base.html"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "gris/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
home_page = "/inicio"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Descoberta OAuth do transporte MCP (RFC 9728 / RFC 8414) — ver
# gris/api/mcp/oauth.py e a seção de OAuth em MCP_CLAUDE.md.
website_redirects = [
	{
		"source": "/.well-known/oauth-protected-resource",
		"target": "/api/method/gris.api.mcp.oauth.oauth_protected_resource",
	},
	{
		"source": "/.well-known/oauth-authorization-server",
		"target": "/api/method/gris.api.mcp.oauth.oauth_authorization_server",
	},
	# O módulo de insígnias virou Compras (insígnias ficam no Programa Educativo).
	# Links antigos salvos em favoritos e mensagens continuam funcionando.
	{"source": "/insignias", "target": "/compras/solicitar?area=programa_educativo"},
	{"source": "/insignias/compras", "target": "/compras/fila?area=programa_educativo"},
	{"source": "/insignias/solicitar", "target": "/compras/solicitar?area=programa_educativo"},
	{"source": "/insignias/catalogo", "target": "/compras/catalogo?area=programa_educativo"},
	{"source": "/insignias/minhas_solicitacoes", "target": "/compras/minhas_solicitacoes"},
	# As áreas deixaram de ter página própria: viraram filtros dentro de cada submódulo.
	{"source": "/compras/programa_educativo", "target": "/compras/solicitar?area=programa_educativo"},
	{"source": "/compras/manutencao", "target": "/compras/solicitar?area=manutencao"},
	{"source": "/compras/administrativo", "target": "/compras/solicitar?area=administrativo"},
	# Calendário único (12/2026): a simulação acabou e /calendario já é o calendário.
	{"source": "/calendario/visualizar", "target": "/calendario"},
	{"source": "/calendario/simulacao_calendario", "target": "/calendario"},
	# Ofícios saíram do Calendário para a Administração (12/2026). Com a query string no padrão,
	# para levar junto o `?atividade=` e o `?modelo=` dos links já enviados.
	{
		"source": r"/calendario/oficios(.*)",
		"target": r"/administracao/oficios\1",
		"match_with_query_string": True,
	},
	# Com a query string no padrão: sem ela o Frappe descartaria o `?name=` do pedido.
	{
		"source": r"/insignias/solicitacao\?name=([^&]+)",
		"target": r"/compras/solicitacao?name=\1",
		"match_with_query_string": True,
	},
]

# Páginas públicas por código: /contribuicao/<código do beneficiário> e
# /convite/<código do convidado> (link do convite da festa enviado pelo WhatsApp).
website_route_rules = [
	{"from_route": "/contribuicao/<token>", "to_route": "contribuicao"},
	{"from_route": "/convite/<token>", "to_route": "festas/meu_convite"},
	# Página da atividade do calendário (/calendario/atividades é a lista, em www).
	{"from_route": "/calendario/atividades/<id>", "to_route": "calendario/atividade"},
	# Locais de atividade (/calendario/locais é a lista, em www). A visita vem antes do detalhe.
	{"from_route": "/calendario/locais/<nome>/visita", "to_route": "calendario/visita"},
	{"from_route": "/calendario/locais/<nome>", "to_route": "calendario/local"},
	# Ofícios (/administracao/oficios é a lista, em www); "novo" é o formulário em branco.
	{"from_route": "/administracao/oficios/<oficio>", "to_route": "administracao/oficio"},
	# Pagamento de atividades sem login: o link que o WhatsApp leva, um código por família.
	{"from_route": "/atividade/pagar/<token>", "to_route": "atividade_pagar"},
	# Abrir uma notificação: marca como lida e leva ao link dela (o push aponta para cá).
	{"from_route": "/notificacoes/abrir/<name>", "to_route": "notificacoes/abrir"},
]

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"gris.utils.phone_countries.get_phone_countries",
	],
}

# Installation
# ------------

# before_install = "gris.install.before_install"
after_install = "gris.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "gris.uninstall.before_uninstall"
# after_uninstall = "gris.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "gris.utils.before_app_install"
# after_app_install = "gris.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "gris.utils.before_app_uninstall"
# after_app_uninstall = "gris.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "gris.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

permission_query_conditions = {
	"Board": "gris.gris.doctype.board.board_permissions.board_permission_query_conditions",
	"Gestao de Tarefas": "gris.gris.doctype.board.board_permissions.gestao_de_tarefas_permission_query_conditions",
}

has_permission = {
	"Board": "gris.gris.doctype.board.board_permissions.board_has_permission",
	"Gestao de Tarefas": "gris.gris.doctype.board.board_permissions.gestao_de_tarefas_has_permission",
}

# DocType Class
# ---------------
# Override standard doctype classes

# override_doctype_class = {
# 	"ToDo": "custom_app.overrides.CustomToDo"
# }

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"Cobranca Infinitepay": {
		"on_update": [
			"gris.festas.doctype.convite_festa.convite_festa.on_cobranca_atualizada",
			"gris.api.financeiro.cobranca_contribuicao.on_cobranca_atualizada",
			"gris.api.atividades.cobranca.on_cobranca_atualizada",
		],
	},
	"User": {
		"after_insert": [
			"gris.gestao_de_tarefas.user_board.criar_board_pessoal",
		],
		# A central de notificações da pessoa vai junto com o usuário (LGPD).
		"on_trash": [
			"gris.utils.notificacoes.ao_apagar_usuario",
		],
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_sugestoes.on_user_update",
			# Perdeu o papel do assistente ou foi desativado: revoga a chave no Axon.
			"gris.api.llm.contas.ao_atualizar_usuario",
			# Desativado: os aparelhos dele param de receber push (inscrições apagadas).
			"gris.utils.push.ao_atualizar_usuario",
		],
	},
	"Projeto": {
		"on_update": [
			"gris.gestao_de_tarefas.board_sync.sync_projeto_envolvidos",
			# Imagens do editor na pauta/ata das reuniões: anexa ao projeto.
			"gris.api.editor_imagens.vincular_imagens_do_texto",
		],
	},
	"Novo Associado": {
		"on_update": [
			"gris.api.recepcao_mensagens.on_novo_associado_atualizado",
		],
	},
	# A lotação automática do escotista (área da seção + Chefe/Assistente de Seção)
	# nascia só na importação do Paxtu. O handler se protege por
	# `frappe.flags.gris_sync_secoes` — ele grava no próprio Associado.
	"Associado": {
		"on_update": [
			"gris.api.gestao_adultos.secoes.on_associado_atualizado",
			# Ficar inativo deixa as licenças de Canva/Microsoft 365 pendentes de revogação.
			"gris.api.acessos.inatividade.ao_atualizar_associado",
		],
	},
	# Responsável que também é associado é uma pessoa só: o perfil migra para o cadastro de
	# associado e ela acumula a função no Conselho de Responsáveis. Os dois handlers se
	# protegem por `frappe.flags.gris_sync_pessoas` — eles gravam nos dois cadastros.
	"Responsavel": {
		"on_update": [
			"gris.api.pessoas.on_responsavel_atualizado",
		],
	},
	# Ser responsável é ter beneficiário, então é o vínculo que liga e desliga a função.
	"Responsavel Vinculo": {
		"after_insert": [
			"gris.api.pessoas.on_vinculo_atualizado",
		],
		"on_update": [
			"gris.api.pessoas.on_vinculo_atualizado",
		],
		"on_trash": [
			"gris.api.pessoas.on_vinculo_removido",
		],
	},
	"Festa": {
		"after_insert": [
			"gris.api.festas.avaliacao.criar_avaliacao_festa_automatica",
		],
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_festa.sync_from_festa",
		],
	},
	"Area da Festa": {
		"after_insert": [
			"gris.gestao_de_tarefas.board_sync_festa.sync_from_area",
		],
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_festa.sync_from_area",
		],
	},
	"Barraca da Festa": {
		"after_insert": [
			"gris.gestao_de_tarefas.board_sync_festa.sync_from_barraca",
		],
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_festa.sync_from_barraca",
		],
	},
	# Sync bidirecional entre a solicitação e a tarefa espelho. Os dois handlers
	# se protegem por `frappe.flags.gris_sync_sugestao_tarefa` — ver
	# `board_sync_sugestoes`.
	"Sugestao ou Problema": {
		"after_insert": [
			"gris.api.sugestoes.notificacoes.on_sugestao_criada",
		],
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_sugestoes.sincronizar_tarefa_da_sugestao",
			"gris.api.sugestoes.notificacoes.on_sugestao_atualizada",
			"gris.api.editor_imagens.vincular_imagens_do_texto",
		],
	},
	"Gestao de Tarefas": {
		"on_update": [
			"gris.gestao_de_tarefas.board_sync_sugestoes.sincronizar_sugestao_da_tarefa",
			"gris.api.editor_imagens.vincular_imagens_do_texto",
		],
		"on_trash": [
			"gris.gestao_de_tarefas.board_sync_sugestoes.soltar_vinculo_da_tarefa",
		],
	},
	# Hooks em `Comment`, filtrados por `reference_doctype` dentro do handler,
	# cobrem os tres jeitos de comentar numa Sugestao ou Problema (portal, MCP e
	# Desk) sem duplicar o aviso nem a baixa da pendencia em cada endpoint de
	# escrita.
	"Comment": {
		"after_insert": [
			"gris.api.sugestoes.notificacoes.on_comentario_criado",
			"gris.api.sugestoes.portal.limpar_esclarecimento_ao_responder",
		],
	},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"cron": {
		"0 3 * * *": ["gris.gris.doctype.gestao_de_tarefas.gestao_de_tarefas.validar_tarefas_atrasadas"],
		"0 5 * * *": ["gris.api.users.user_manager.manage_associate_users"],
		"0 9 * * *": [
			"gris.gestao_de_projetos.doctype.projeto.projeto.enviar_lembretes_whatsapp_aprovacao_projetos",
			"gris.api.associados_notificacoes.enviar_lembrete_atualizacao_associados",
			"gris.api.associados_vencimento_notificacoes.enviar_lembretes_vencimento_registro_associados",
			# Prazo do edital das assembleias, no grupo da Diretoria.
			"gris.api.assembleias.lembretes.enfileirar_lembretes",
			"gris.api.registro_provisorio_notificacoes.enviar_avisos_seguimento_registro_provisorio",
			"gris.api.recepcao_mensagens.enviar_lembretes_dados_registro",
			"gris.api.recepcao_mensagens.enviar_lembretes_pesquisa_novos_associados",
			"gris.api.recepcao_mensagens.enviar_lembretes_ficha_medica",
			"gris.api.recepcao_mensagens.enviar_lembretes_id_escoteiros",
			"gris.api.recepcao_mensagens.enviar_lembretes_acolhida_lenco",
			# Era "daily" (meia-noite): o lembrete chegava às famílias de madrugada.
			"gris.api.recepcao_notificacoes.enviar_lembretes_visita",
			# Às 9h e não no "daily" (meia-noite): o link vai para o WhatsApp das famílias.
			"gris.api.financeiro.cobranca_contribuicao_automatica.enqueue_cobrancas_automaticas",
			# Depois das rodadas do Workspace (meia-noite): fecha os pedidos de drive que elas
			# concederam e avisa o grupo de tecnologia das licenças de inativos.
			"gris.api.acessos.provisionamento.reconciliar_concessoes_drive",
			"gris.api.acessos.inatividade.processar_inativos",
		],
		# A fila de envio do WhatsApp: manda o que o ritmo permitir (tetos, intervalo, janela).
		"* * * * *": ["gris.utils.whatsapp_fila.drenar_fila"],
		# O que o WhatsApp confirmou das mensagens que a Evolution aceitou (Log de Mensagem.entrega).
		# A cada 15 minutos: o disjuntor da fila pausa os envios quando a entrega degrada.
		"5,20,35,50 * * * *": ["gris.utils.whatsapp_entrega.conciliar_entregas"],
		# Alerta por e-mail quando o WhatsApp cai; com a conexão aberta não faz nada.
		"0 8,20 * * *": ["gris.utils.whatsapp_monitor.verificar_conexao_whatsapp"],
		# Sábado de manhã, antes da reunião: as visitas do dia no grupo de chefes de seção.
		"0 10 * * 6": ["gris.api.recepcao_mensagens.notificar_visitas_do_dia"],
	},
	# "all": [
	# 	"gris.tasks.all"
	# ],
	"daily": [
		# Central de notificações: apaga o que passou da retenção (padrão 12 meses).
		"gris.utils.notificacoes.limpar_antigas",
		# Aparelhos de push desativados ou sem contato há 60 dias (LGPD).
		"gris.utils.push.limpar_inscricoes_ociosas",
		"gris.api.financeiro.infinitepay_email_import.enqueue_infinitepay_email_import",
		# A baixa do webhook pode chegar depois da importação que trouxe a mesma venda;
		# sem uma nova passada, as duas ficam contando até a próxima importação.
		"gris.api.financeiro.cobranca_contribuicao.conciliar_baixas_de_cobranca",
		# Pagamento de atividade cujo crédito no extrato falhou na hora do webhook.
		"gris.api.atividades.cobranca.lancar_creditos_pendentes",
		# Repasse de atividade registrado só com a saída: vincula a chegada quando o extrato do
		# destino trouxer exatamente um crédito do mesmo valor.
		"gris.api.atividades.financeiro.vincular_chegadas_pendentes",
		"gris.api.financeiro.monthly_payments.update_status_monthly_payment",
		# A partir do dia configurado (padrão 20) já cria as contribuições do mês seguinte.
		"gris.api.financeiro.monthly_payments.gerar_contribuicoes_antecipadas",
		"gris.gris.doctype.novo_associado.novo_associado.atualizar_ramos_por_idade",
		"gris.api.calendario.sync_feriados.sync_feriados",
		"gris.api.backup.google_shared_drive.enqueue_daily_backup",
		"gris.api.google_workspace.access_manager.enqueue_daily_global_access_sync",
		"gris.api.google_workspace.access_manager.enqueue_daily_restricted_access_cleanup",
		"gris.api.google_workspace.access_manager.enqueue_daily_inactive_access_cleanup",
		"gris.festas.doctype.festa.festa.marcar_festas_realizadas",
		"gris.festas.doctype.opcao_convite_festa.opcao_convite_festa.atualizar_lotes_opcoes_convite",
		# Provedor Axon: espelha os assistants e avisa quando o gasto passa do percentual.
		"gris.api.llm.tarefas.sincronizar_assistants_diario",
		"gris.api.llm.tarefas.verificar_alerta_de_gasto",
		# Tokens curtos que o Gris emite para o Axon usar o MCP com a identidade de cada pessoa.
		"gris.api.mcp.delegacao.limpar_tokens_vencidos",
	],
	"hourly": [
		# Cobrança de atividades: abre e fecha a janela de pagamento e manda as mensagens
		# (abertura às famílias, encerramento ao financeiro), uma vez só por atividade.
		"gris.api.atividades.mensagens.processar_janelas",
	],
	# "weekly": [
	# 	"gris.tasks.weekly"
	# ],
	"monthly": [
		"gris.api.financeiro.monthly_payments.generate_monthly_payments",
		"gris.api.financeiro.conta_fixa.generate_monthly_fixed_payments",
	],
}

# Testing
# -------

# before_tests = "gris.install.before_tests"

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
	"frappe.core.doctype.user.user.update_password": "gris.api.auth.update_password",
	# "frappe.desk.doctype.event.event.get_events": "gris.event.get_events"
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "gris.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
before_request = [
	"gris.api.auth.enforce_no_desk_redirect",
	# Token OAuth só com escopo gris.mcp vale apenas no endpoint MCP.
	"gris.api.mcp.oauth.restringir_token_mcp_ao_endpoint",
]
after_request = [
	"gris.api.mcp.oauth.anunciar_recurso_protegido",
	"gris.api.financeiro.contribuicao_publica.proteger_resposta",
	"gris.api.festas.convite_publico.proteger_resposta",
	"gris.api.atividades.pagamento_publico.proteger_resposta",
]

# Job Events
# ----------
# Abrem e fecham um "Log de Execucao de Job" para cada job rodado por um worker
# (agendado ou enfileirado). Detalhes em gris/utils/job_logger.py.
before_job = ["gris.utils.job_logger.before_job"]
after_job = ["gris.utils.job_logger.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"gris.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# Retencao dos logs de execucao de jobs (dias). Ajustavel em "Log Settings".
default_log_clearing_doctypes = {
	"Log de Execucao de Job": 90,
}


# Fixtures
# --------

fixtures = [
	{
		"dt": "Role Profile",
	},
	{
		"dt": "Role",
		"filters": [
			[
				"name",
				"in",
				[
					"Editor de Parecer",
					"Editor de projetos",
					"Equipe de Metodos",
					"Gestor Contribuição Mensal",
					"Gestor de Adultos",
					"Gestor de Associados",
					"Gestor Financeiro",
					"Gestor de Metodos",
					"Gestor de Manutencao",
					"Gestor Administrativo",
					"Visualizador Associados",
					"Visualizador de projetos",
					"Visualizador Contribuição Mensal",
					"Visualizador Contribuição Mensal da Seção",
					"Visualizador Financeiro",
					"Gestor da UEL",
					"Acesso ao Desk",
					"Visualizador Calendario",
					"Gestor Calendario",
					"Editor Calendario",
					"Oficios",
					"Recepcao",
					"Responsavel",
					"Gestor de festas",
					"Visualizador de festas",
					"Portaria",
					"Desenvolvedor",
					"Acompanhamento de Sugestoes",
					"Gestor de Acessos",
					"Gestor de Assembleias",
					"Usuário Assistente IA",
				],
			]
		],
	},
	{
		"dt": "Centro de Custo",
	},
	{
		"dt": "Categoria de Transacao",
	},
	# "Unidade Organizacional" saiu das fixtures: a Gestão de Adultos edita as áreas
	# pela interface e o import de fixtures sobrescrevia essas edições a cada
	# migrate. As sementes iniciais vivem em gris.patches.semear_unidades_organizacionais.
	{
		"dt": "Email Template",
	},
	{
		"dt": "Mapeamento de perguntas e respostas da entrevista",
	},
	{
		"dt": "ODS Projeto",
	},
]


# Contexto global para o site (sidebar centralizada)
# website_context = {
# 	"associados_subitems": [
# 		{"label": "Visão Geral", "href": "/associados"},
# 		{"label": "Lista de Associados", "href": "/app/associado"},
# 		{"label": "Novo Associado", "href": "/app/associado/new"},
# 		{"label": "Relatório Ativos", "href": "/app/query-report/Associados Ativos"},
# 	]
# }

# Service worker na raiz (/sw.js): escopo "/" para o push das notificações.
page_renderer = ["gris.utils.service_worker.ServiceWorkerPage"]

update_website_context = [
	"gris.api.gestao_de_tarefas.minhas_tarefas.context_inject",
	# Contagem inicial do sino de notificações (uma consulta indexada).
	"gris.api.notificacoes.central.contexto_do_sino",
	"gris.api.assistente.chat.contexto_portal",
]
