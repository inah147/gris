# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt
"""Registro dos tipos de notificação da central.

Cada mensagem pessoal do Gris tem um tipo aqui. O tipo diz a **categoria** (o ícone e a cor na
central) e a **criticidade**, que decide os canais em ``gris.utils.notificacoes.notificar``:

- ``ESSENCIAL``: sai sempre pelo WhatsApp; o push (quando houver) é só reforço. O push pode ser
  desligado pela pessoa, então não serve sozinho para cobrança, pagamento, vencimento,
  convite/ingresso ou instrução da recepção.
- ``LEMBRETE``: push, com WhatsApp quando o chamador manda (o fluxo depende de a pessoa agir).
- ``INFORMATIVA``: o que não faz mal se a pessoa não vir. Push é o canal preferido; o WhatsApp
  sai só de reserva, para quem não tem aparelho com push ativo.

A criticidade é do tipo, e não de quem chama, para que ninguém rebaixe uma cobrança a "só push".
Tipo novo entra aqui, com a criticidade justificada (regra em AGENTS.md, "Comunicações com o
usuário"). Spec: ``docs/specs/central-de-notificacoes/``.
"""

from __future__ import annotations

from dataclasses import dataclass

ESSENCIAL = "Essencial"
LEMBRETE = "Lembrete"
INFORMATIVA = "Informativa"

# Categorias = opções do Select ``Notificacao.categoria``; o portal pinta o ícone pela categoria.
FINANCEIRO = "Financeiro"
REGISTRO = "Registro"
ACESSOS = "Acessos"
ATIVIDADES = "Atividades"
CALENDARIO = "Calendário"
SUGESTOES = "Sugestões"
FESTAS = "Festas"
PROJETOS = "Projetos"
RECEPCAO = "Recepção"
ASSOCIADOS = "Associados"
SISTEMA = "Sistema"

# Ícone Lucide de cada categoria (gris/public/design_system/icons) e a classe de cor do CSS.
ICONE_DA_CATEGORIA = {
	FINANCEIRO: "wallet",
	REGISTRO: "id-card",
	ACESSOS: "key-round",
	ATIVIDADES: "tent",
	CALENDARIO: "calendar",
	SUGESTOES: "lightbulb",
	FESTAS: "party-popper",
	PROJETOS: "folder-kanban",
	RECEPCAO: "hand-heart",
	ASSOCIADOS: "users",
	SISTEMA: "bell",
}
CLASSE_DA_CATEGORIA = {
	FINANCEIRO: "financeiro",
	REGISTRO: "registro",
	ACESSOS: "acessos",
	ATIVIDADES: "atividades",
	CALENDARIO: "calendario",
	SUGESTOES: "sugestoes",
	FESTAS: "festas",
	PROJETOS: "projetos",
	RECEPCAO: "recepcao",
	ASSOCIADOS: "associados",
	SISTEMA: "sistema",
}


@dataclass(frozen=True)
class TipoDeNotificacao:
	categoria: str
	criticidade: str
	descricao: str


TIPOS: dict[str, TipoDeNotificacao] = {
	# ── Financeiro ──────────────────────────────────────────────────────────────
	"contribuicao.cobranca": TipoDeNotificacao(
		FINANCEIRO, ESSENCIAL, "Link de pagamento da contribuição mensal."
	),
	"contribuicao.confirmacao": TipoDeNotificacao(
		FINANCEIRO,
		INFORMATIVA,
		"Confirmação de pagamento pelo link. Informativa: o pagamento já foi feito e o "
		"comprovante fica na página da contribuição.",
	),
	# ── Atividades ──────────────────────────────────────────────────────────────
	"atividade.pagamento": TipoDeNotificacao(
		ATIVIDADES, ESSENCIAL, "Pagamento de atividade aberto, inclusão ou reenvio do link."
	),
	# ── Registro escoteiro ──────────────────────────────────────────────────────
	"registro.vencimento": TipoDeNotificacao(
		REGISTRO, ESSENCIAL, "Régua de vencimento do registro, para o associado ou responsável."
	),
	"registro.vencimento_chefe": TipoDeNotificacao(
		REGISTRO, LEMBRETE, "Beneficiários da seção com registro vencendo, para o chefe."
	),
	"registro.vencimento_gestor": TipoDeNotificacao(
		REGISTRO, LEMBRETE, "Aviso manual de vencimento enviado ao gestor."
	),
	# ── Recepção de novos membros ───────────────────────────────────────────────
	"recepcao.visita_agendada": TipoDeNotificacao(
		RECEPCAO, ESSENCIAL, "Visita agendada ou remarcada: data, hora e local."
	),
	"recepcao.lembrete_visita": TipoDeNotificacao(RECEPCAO, LEMBRETE, "Lembrete da visita marcada."),
	"recepcao.orientacao_pos_visita": TipoDeNotificacao(
		RECEPCAO, ESSENCIAL, "Próximos passos depois da visita."
	),
	"recepcao.registro_criado": TipoDeNotificacao(
		RECEPCAO, ESSENCIAL, "Número do registro escoteiro criado."
	),
	"recepcao.pendencia": TipoDeNotificacao(
		RECEPCAO,
		LEMBRETE,
		"Dados para o registro, pesquisa, ficha médica ou id@escoteiros pendentes.",
	),
	"recepcao.seguimento_provisorio": TipoDeNotificacao(
		RECEPCAO, LEMBRETE, "Registro provisório há muitos dias: falar com a família."
	),
	# ── Associados ──────────────────────────────────────────────────────────────
	"associados.lembrete_atualizacao": TipoDeNotificacao(
		ASSOCIADOS, LEMBRETE, "Dados dos associados sem importação recente."
	),
	# ── Calendário ──────────────────────────────────────────────────────────────
	"calendario.alteracao": TipoDeNotificacao(
		CALENDARIO, INFORMATIVA, "Atividade do calendário criada, alterada ou cancelada."
	),
	# ── Acessos ─────────────────────────────────────────────────────────────────
	"acessos.aprovacao_pendente": TipoDeNotificacao(
		ACESSOS, LEMBRETE, "Pedido de acesso esperando a aprovação de quem recebe."
	),
	"acessos.pedido_atualizado": TipoDeNotificacao(
		ACESSOS, INFORMATIVA, "Pedido de acesso aprovado, concedido ou recusado."
	),
	# ── Sugestões e problemas ───────────────────────────────────────────────────
	"sugestoes.concluida": TipoDeNotificacao(SUGESTOES, INFORMATIVA, "Sugestão ou problema concluído."),
	"sugestoes.comentario": TipoDeNotificacao(SUGESTOES, INFORMATIVA, "Comentário novo no card."),
	# ── Projetos ────────────────────────────────────────────────────────────────
	"projetos.aprovacao_pendente": TipoDeNotificacao(
		PROJETOS, LEMBRETE, "Projeto esperando a aprovação de quem recebe."
	),
	"projetos.aprovado": TipoDeNotificacao(PROJETOS, INFORMATIVA, "Projeto aprovado."),
	"projetos.alteracoes_solicitadas": TipoDeNotificacao(
		PROJETOS, LEMBRETE, "Aprovador pediu alterações no projeto."
	),
	"projetos.avaliacao": TipoDeNotificacao(PROJETOS, LEMBRETE, "Convite para avaliar um projeto."),
	# ── Festas ──────────────────────────────────────────────────────────────────
	"festas.compra_confirmada": TipoDeNotificacao(FESTAS, ESSENCIAL, "Compra de convites confirmada."),
	"festas.convite": TipoDeNotificacao(FESTAS, ESSENCIAL, "O convite (ingresso) da festa."),
	"festas.falha_envio_convites": TipoDeNotificacao(
		FESTAS, LEMBRETE, "Convites que não saíram, para a portaria resolver."
	),
	"festas.lembrete": TipoDeNotificacao(FESTAS, LEMBRETE, "Lembrete da festa com os convites."),
	"festas.avaliacao": TipoDeNotificacao(FESTAS, LEMBRETE, "Convite para avaliar a festa."),
	# ── Sistema ─────────────────────────────────────────────────────────────────
	"sistema.teste": TipoDeNotificacao(SISTEMA, INFORMATIVA, "Notificação de teste."),
}


def tipo(chave: str) -> TipoDeNotificacao:
	"""O tipo registrado, ou ``ValueError`` — tipo desconhecido é erro de programação."""
	try:
		return TIPOS[chave]
	except KeyError:
		raise ValueError(
			f"Tipo de notificação desconhecido: {chave!r}. Registre em notificacoes_tipos.py."
		) from None
