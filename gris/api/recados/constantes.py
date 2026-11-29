"""Nomes compartilhados pelo mural de recados."""

ROLE_GESTOR = "Gestor de Recados"
ROLE_SYSTEM_MANAGER = "System Manager"

RECADO_DOCTYPE = "Recado"
CATEGORIA_DOCTYPE = "Categoria de Recado"
SETTINGS_DOCTYPE = "Configuracoes de Recados"

ROTA_MURAL = "/recados"
ROTA_GESTAO = "/recados/gestao"

STATUS_RASCUNHO = "Rascunho"
STATUS_PUBLICADO = "Publicado"
STATUS_ARQUIVADO = "Arquivado"
STATUS = (STATUS_RASCUNHO, STATUS_PUBLICADO, STATUS_ARQUIVADO)

# Os tipos de público de `Publico do Recado.tipo`, na ordem do Select.
PUBLICO_RESPONSAVEIS = "Responsáveis"
PUBLICO_ESCOTISTAS = "Escotistas"
PUBLICO_CHEFES = "Chefes de seção"
PUBLICO_DIRIGENTES = "Dirigentes"
PUBLICO_JOVENS = "Jovens"
PUBLICO_ASSOCIADOS = "Associados ativos"
PUBLICO_PAPEL = "Papel"
TIPOS_DE_PUBLICO = (
	PUBLICO_RESPONSAVEIS,
	PUBLICO_ESCOTISTAS,
	PUBLICO_CHEFES,
	PUBLICO_DIRIGENTES,
	PUBLICO_JOVENS,
	PUBLICO_ASSOCIADOS,
	PUBLICO_PAPEL,
)

# Os tipos que se recortam por ramo/seção. "Papel" não tem seção.
TIPOS_COM_RECORTE = (
	PUBLICO_RESPONSAVEIS,
	PUBLICO_ESCOTISTAS,
	PUBLICO_CHEFES,
	PUBLICO_DIRIGENTES,
	PUBLICO_JOVENS,
	PUBLICO_ASSOCIADOS,
)

# `Associado.categoria` de cada tipo que se resolve pela categoria.
CATEGORIA_DO_TIPO = {
	PUBLICO_ESCOTISTAS: "Escotista",
	PUBLICO_DIRIGENTES: "Dirigente",
	PUBLICO_JOVENS: "Beneficiário",
}

RAMOS = ("Filhotes", "Lobinho", "Escoteiro", "Sênior", "Pioneiro")

CORES_DE_CATEGORIA = ("primary", "info", "success", "warning", "destructive", "muted")

# Papéis que não fazem sentido como público de recado.
PAPEIS_FORA_DO_PUBLICO = frozenset({"Administrator", "Guest", "All", "Desk User"})

LIMITE_INDIVIDUAL_PADRAO = 30
# O WhatsApp corta mensagens longas na pré-visualização; o texto completo fica no mural.
LIMITE_DO_TEXTO_NO_WHATSAPP = 900

# Tipo do `Log de Mensagem.destinatario_tipo` de cada envio.
LOG_GRUPO = "Grupo de recados gerais"
LOG_POR_TIPO = {
	PUBLICO_RESPONSAVEIS: "Responsável",
	PUBLICO_CHEFES: "Chefe de seção",
}
LOG_PADRAO = "Associado"
