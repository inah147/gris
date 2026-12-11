"""Conteúdo padrão do plano de segurança: Anexos 1 e 3 do Manual do Escotista.

Fonte: Manual do Escotista — Ramo Pioneiro v1.3 (Cap. 10, pp. 352-370) e Ramo Escoteiro v1.2
(pp. 384-404); os anexos são iguais nos dois. Vale para todos os ramos.

Cada risco e cada item do checklist tem uma ``chave`` estável: é por ela que a semeadura sabe
o que já existe no plano (idempotente), mesmo que a coordenação reescreva o texto. Os marcados
``so_jovens`` mudam na atividade "Para adultos" (decisão do usuário em 11/12/2026): o risco
entra como "não se aplica" (recolhido, dá para reativar) e o item do checklist não entra.
"""

from __future__ import annotations

TIPOS_DE_RISCO = ("Físico", "Legal", "Institucional", "Natural", "Social e relacional")
NIVEIS = ("Baixa", "Média", "Alta")

# (chave, risco, tipo, ação de prevenção, só para jovens) — Anexo 3, p. 368.
RISCOS = (
	("sol", "Sol forte / calor excessivo", "Natural", "Protetor solar, água, pausas à sombra", False),
	("chuva", "Chuva / clima instável", "Natural", "Plano alternativo preparado", False),
	("animais", "Insetos / animais", "Natural", "Orientações dadas, ambiente inspecionado", False),
	(
		"perda_de_jovens",
		"Risco de perda de jovens",
		"Físico",
		"Identificação visível e supervisão constante",
		True,
	),
	(
		"conflitos",
		"Conflitos ou choro",
		"Social e relacional",
		"Equipe preparada para escuta e acolhimento emocional",
		True,
	),
	(
		"terreno",
		"Terreno escorregadio / acidentado",
		"Físico",
		"Orientação prévia, calçados adequados",
		False,
	),
	("altura", "Atividades em altura", "Físico", "Equipamentos certificados, instrutor habilitado", False),
	("aquaticas", "Atividades aquáticas", "Físico", "Monitoramento constante, coletes salva-vidas", False),
	("fogo", "Uso de fogo (fogueira / cozinha)", "Físico", "Área isolada, água e extintor próximos", False),
	("via_publica", "Deslocamento em via pública", "Físico", "Adultos posicionados estrategicamente", False),
	(
		"desconhecidos",
		"Contato com desconhecidos",
		"Social e relacional",
		"Instrução aos jovens e atenção da equipe",
		True,
	),
	(
		"alimentacao",
		"Alimentação inadequada / alergias",
		"Físico",
		"Ficha médica conferida, cardápio revisado",
		False,
	),
	("emergencia", "Emergência médica", "Físico", "Plano de evacuação e hospital referenciado", False),
	(
		"ansiedade",
		"Crise de ansiedade ou pânico",
		"Social e relacional",
		"Equipe treinada e ambiente seguro",
		False,
	),
	(
		"violencia",
		"Violência entre pares",
		"Social e relacional",
		"Supervisão constante e mediação ativa",
		True,
	),
)

# (chave, pergunta, só para jovens) — Anexo 1, item 3, p. 363.
CHECKLIST = (
	("visita_tecnica", "Visita técnica realizada conforme checklist de avaliação?", False),
	("estrutura", "O local possui estrutura básica?", False),
	("pontos_de_risco", "Pontos de risco identificados?", False),
	("normas", "Normas de segurança divulgadas?", False),
	("participantes_informados", "Participantes informados sobre os itens?", False),
	("materiais", "Materiais revisados?", False),
	("primeiros_socorros", "Kit de primeiros socorros verificado?", False),
	("pais_informados", "Pais informados sobre a atividade?", True),
	("equipe", "Equipe suficiente e capacitada?", False),
	("fichas_medicas", "Fichas médicas atualizadas?", False),
	("transporte", "Transporte seguro e regularizado?", False),
	("urgencia", "Locais de urgência mapeados e informados?", False),
	("socorrista", "Algum voluntário capacitado para primeiros socorros?", False),
)

# Anexo 1, item 2: vai fixo no plano e no PDF.
OBSERVACAO_ADULTOS = (
	"Todos os adultos devem estar com o registro ativo, ter feito o Curso de Proteção "
	"Infantojuvenil e firmado o Acordo de Trabalho Voluntário."
)

# Anexo 3, item 4, p. 370: lembrete no fim do PDF.
DOCUMENTOS_A_ANEXAR = (
	"Programação",
	"Lista de participantes",
	"Lista de escotistas com telefones",
	"Fichas médicas",
	"Autorizações",
	"Ofícios",
)

# Serviços buscados no Google, na ordem do plano (a de uso numa emergência). "Outro" é só à mão.
TIPOS_DE_SERVICO = ("Hospital", "UPA", "UBS", "Bombeiros", "Delegacia")
TIPOS_DE_SERVICO_COM_OUTRO = (*TIPOS_DE_SERVICO, "Outro")

# Como a lista de serviços se divide na aba e no PDF: (título, tipos, o que entra).
GRUPOS_DE_SERVICO = (
	("Saúde", ("Hospital", "UPA", "UBS"), "Hospital, pronto-socorro, UPA e UBS"),
	("Bombeiros", ("Bombeiros",), ""),
	("Polícia", ("Delegacia",), "Delegacias e batalhões"),
	("Outros", ("Outro",), "Incluídos à mão"),
)
# Nome do tipo na linha do serviço: a busca de UPA também traz pronto-socorro.
ROTULO_DO_TIPO = {"UPA": "UPA ou pronto-socorro"}
SERVICOS_POR_TIPO = 3

# Números de emergência: sempre visíveis, para qualquer pessoa (RF-50).
NUMEROS_PUBLICOS = (
	{"nome": "SAMU", "numero": "192"},
	{"nome": "Bombeiros", "numero": "193"},
	{"nome": "Polícia", "numero": "190"},
)
