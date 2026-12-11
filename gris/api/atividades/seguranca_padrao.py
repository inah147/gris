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

# (chave, risco, tipo, só para jovens) — Anexo 3, p. 368. A ação de prevenção do manual não vem
# junto: curta demais para o plano ("Plano alternativo preparado"), ela começa em branco e a
# coordenação descreve o que vai fazer nesta atividade.
RISCOS = (
	("sol", "Sol forte / calor excessivo", "Natural", False),
	("chuva", "Chuva / clima instável", "Natural", False),
	("animais", "Insetos / animais", "Natural", False),
	("perda_de_jovens", "Risco de perda de jovens", "Físico", True),
	("conflitos", "Conflitos ou choro", "Social e relacional", True),
	("terreno", "Terreno escorregadio / acidentado", "Físico", False),
	("altura", "Atividades em altura", "Físico", False),
	("aquaticas", "Atividades aquáticas", "Físico", False),
	("fogo", "Uso de fogo (fogueira / cozinha)", "Físico", False),
	("via_publica", "Deslocamento em via pública", "Físico", False),
	("desconhecidos", "Contato com desconhecidos", "Social e relacional", True),
	("alimentacao", "Alimentação inadequada / alergias", "Físico", False),
	("emergencia", "Emergência médica", "Físico", False),
	("ansiedade", "Crise de ansiedade ou pânico", "Social e relacional", False),
	("violencia", "Violência entre pares", "Social e relacional", True),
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
