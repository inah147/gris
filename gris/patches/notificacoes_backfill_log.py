"""Leva para a central de notificações o histórico pessoal do Log de Mensagem.

Spec: docs/specs/central-de-notificacoes/spec.md (RF-07). Só entra o que tem dono sem
ambiguidade:

- mensagem pessoal (nunca grupo) e com status "Enviada", desde 09/09/2026 (início do Log);
- ``assunto`` conhecido (``mapear``): as mensagens sem contexto não dizem o que eram;
- um único usuário ativo dono do telefone; para "Associado", o login do próprio associado
  serve de desempate quando o telefone não resolve.

A notificação nasce **lida** (o sino não amanhece com meses de não lidas), marcada como
``importada``, com a data da mensagem e sem link: os links antigos levavam token e expiram.
O conteúdo continua acessível em "Ver mensagem do WhatsApp", pelo Log ligado. Idempotente:
o Log que já aponta para uma notificação fica de fora.
"""

from __future__ import annotations

import frappe

from gris.utils import notificacoes_tipos as tipos
from gris.utils.notificacoes import DOCTYPE, LIMITE_TITULO, LOG_DOCTYPE, _texto
from gris.utils.notificacoes_usuarios import usuario_do_associado, usuario_por_telefone

INICIO_DO_LOG = "2026-09-09"
RESUMO_IMPORTADO = "Mensagem enviada pelo WhatsApp antes da central de notificações."

# Assunto exato → (tipo, título).
ASSUNTOS = {
	"Cobrança de contribuição mensal": ("contribuicao.cobranca", "Contribuição mensal"),
	"Atividade — abertura do pagamento": ("atividade.pagamento", "Pagamento de atividade"),
	"Atividade — inclusão": ("atividade.pagamento", "Pagamento de atividade"),
	"Atividade — reenvio do link": ("atividade.pagamento", "Pagamento de atividade"),
	"Vencimento do registro: aviso ao chefe de seção": (
		"registro.vencimento_chefe",
		"Registros da seção vencendo",
	),
	"Vencimento do registro: aviso ao gestor (envio manual)": (
		"registro.vencimento_gestor",
		"Registro escoteiro vencido",
	),
	"Visita agendada": ("recepcao.visita_agendada", "Visita agendada"),
	"Visita remarcada": ("recepcao.visita_agendada", "Visita remarcada"),
	"Lembrete de visita": ("recepcao.lembrete_visita", "Lembrete da visita"),
	"Orientação após a visita": ("recepcao.orientacao_pos_visita", "Próximos passos depois da visita"),
	"Registro criado": ("recepcao.registro_criado", "Registro escoteiro criado"),
	"Seguimento do registro provisório": ("recepcao.seguimento_provisorio", "Registro provisório parado"),
	"Alteração no calendário": ("calendario.alteracao", "Mudança no calendário"),
	"Lembrete de atualização dos associados": (
		"associados.lembrete_atualizacao",
		"Atualize os dados dos associados",
	),
}

# Prefixo → (tipo, título). Ordem importa: o mais específico primeiro.
PREFIXOS = (
	("Vencimento do registro: resumo do mês", None),
	("Vencimento do registro: ", ("registro.vencimento", "Registro escoteiro")),
	("Compra de convites confirmada", ("festas.compra_confirmada", "Compra confirmada")),
	("Convite da festa ", ("festas.convite", "Convite da festa")),
	("Lembrete da festa ", ("festas.lembrete", "Lembrete da festa")),
	# "Lembrete de ficha médica", "de pesquisa"…: o título genérico não expõe o que falta.
	("Lembrete de ", ("recepcao.pendencia", "Pendência no cadastro")),
)

DESTINO_DOS_ACESSOS = {
	"Aprovador de acesso": ("acessos.aprovacao_pendente", "Pedido de acesso para aprovar"),
	"Solicitante de acesso": ("acessos.pedido_atualizado", "Seu pedido de acesso"),
}


def mapear(assunto: str | None, destinatario_tipo: str | None = None) -> tuple[str, str] | None:
	"""O ``(tipo, título)`` da notificação de uma linha do Log, ou ``None`` se não for importável."""
	assunto = (assunto or "").strip()
	if not assunto:
		return None
	if assunto.startswith("Portal de acessos"):
		return DESTINO_DOS_ACESSOS.get(destinatario_tipo or "")
	if assunto in ASSUNTOS:
		return ASSUNTOS[assunto]
	for prefixo, alvo in PREFIXOS:
		if assunto.startswith(prefixo):
			return alvo
	return None


def _e_grupo(log) -> bool:
	return any((valor or "").endswith("@g.us") for valor in (log.jid_destino, log.destinatario_numero))


def _dono(log, por_telefone: dict) -> str | None:
	numero = log.destinatario_numero or ""
	if numero not in por_telefone:
		por_telefone[numero] = usuario_por_telefone(numero) if numero else None
	usuario = por_telefone[numero]
	if not usuario and log.destinatario_tipo == "Associado" and log.associado:
		usuario = usuario_do_associado(log.associado)
	return usuario


def importar(desde: str = INICIO_DO_LOG) -> dict:
	"""Importa o histórico e devolve as contagens (importadas, sem dono, sem assunto, grupo)."""
	logs = frappe.get_all(
		LOG_DOCTYPE,
		filters={
			"creation": [">=", desde],
			"status": "Enviada",
			"notificacao": ["is", "not set"],
		},
		fields=[
			"name",
			"creation",
			"enviada_em",
			"assunto",
			"destinatario_tipo",
			"destinatario_numero",
			"jid_destino",
			"associado",
		],
		order_by="creation asc",
	)
	contagem = {"importadas": 0, "sem_dono": 0, "sem_assunto": 0, "grupo": 0}
	por_telefone: dict[str, str | None] = {}
	for log in logs:
		if _e_grupo(log):
			contagem["grupo"] += 1
			continue
		alvo = mapear(log.assunto, log.destinatario_tipo)
		if not alvo:
			contagem["sem_assunto"] += 1
			continue
		usuario = _dono(log, por_telefone)
		if not usuario:
			contagem["sem_dono"] += 1
			continue

		tipo, titulo = alvo
		definicao = tipos.tipo(tipo)
		quando = log.enviada_em or log.creation
		doc = frappe.get_doc(
			{
				"doctype": DOCTYPE,
				"usuario": usuario,
				"tipo": tipo,
				"categoria": definicao.categoria,
				"criticidade": definicao.criticidade,
				"titulo": _texto(titulo, LIMITE_TITULO),
				"resumo": RESUMO_IMPORTADO,
				"log_whatsapp": log.name,
				"importada": 1,
				"lida_em": quando,
			}
		)
		# Registro de sistema (como em notificar): só a API da central lê, filtrando pelo dono.
		doc.insert(ignore_permissions=True)
		# A data da mensagem, não a da importação: a central ordena por creation.
		frappe.db.set_value(DOCTYPE, doc.name, "creation", quando, update_modified=False)
		frappe.db.set_value(LOG_DOCTYPE, log.name, "notificacao", doc.name, update_modified=False)
		contagem["importadas"] += 1
	return contagem


def execute():
	contagem = importar()
	print(
		"Central de notificações: {importadas} mensagens importadas; fora: {sem_dono} sem dono "
		"único, {sem_assunto} sem assunto conhecido, {grupo} de grupo.".format(**contagem)
	)
