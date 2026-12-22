# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Notificacoes WhatsApp para alteracoes no Calendario."""

from __future__ import annotations

import frappe
from frappe.utils import add_to_date, now_datetime

from gris.utils.notificacoes import notificar
from gris.utils.whatsapp import _normalize_phone

_ROLES_METODOS = ("Gestor de Metodos", "Equipe de Metodos")
ESPERA_PARA_AGRUPAR_MINUTOS = 30

_LABEL_CAMPOS = {
	"atividade": "Atividade",
	"inicio": "Início",
	"termino": "Término",
	"local": "Local",
	"endereco": "Endereço",
	"ponto_de_encontro": "Saída e retorno",
	"secao": "Seção",
	"nivel": "Nível",
	"sem_atividade": "Sem Atividade",
	"abertura_geral": "Abertura Geral",
	"todo_o_grupo": "Todo o grupo",
	"permite_visita_novos_associados": "Permite Visita de Novos Associados",
}

# Campos que são listas de seções: o aviso diz quem entrou e quem saiu, em vez de
# despejar as duas listas inteiras.
_LABEL_LISTAS = {"secoes": "Seções", "visitas": "Recebem visita"}


def _buscar_telefones_por_roles(roles: tuple[str, ...]) -> list[dict]:
	"""Retorna lista de {"nome": ..., "telefone": ...} para usuarios com as roles informadas.

	Utiliza query agregada para evitar N+1: primeiro obtém todos os emails via Has Role,
	depois busca os Associados correspondentes em uma única consulta.
	"""
	user_emails = frappe.get_all(
		"Has Role",
		filters={"role": ["in", list(roles)], "parenttype": "User"},
		fields=["parent"],
		distinct=True,
	)
	if not user_emails:
		return []

	emails = [r.parent for r in user_emails]

	associados = frappe.get_all(
		"Associado",
		filters={"id_escoteiros": ["in", emails]},
		fields=["nome_completo", "telefone", "id_escoteiros"],
	)

	return [
		{"nome": a.nome_completo, "telefone": a.telefone, "usuario": a.id_escoteiros}
		for a in associados
		if (a.telefone or "").strip()
	]


def _formatar_detalhes_alteracao(changed_fields: dict[str, tuple]) -> str:
	"""Formata os campos alterados no estilo 'Campo: valor_antigo → valor_novo'."""
	if not changed_fields:
		return ""

	linhas = []
	for campo, (antes, depois) in changed_fields.items():
		if campo in _LABEL_LISTAS:
			entraram = [s for s in (depois or []) if s not in (antes or [])]
			sairam = [s for s in (antes or []) if s not in (depois or [])]
			partes = [f"+{s}" for s in entraram] + [f"-{s}" for s in sairam]
			linhas.append(f"  • {_LABEL_LISTAS[campo]}: {', '.join(partes)}")
			continue
		label = _LABEL_CAMPOS.get(campo, campo)
		antes_str = str(antes) if antes is not None else "—"
		depois_str = str(depois) if depois is not None else "—"
		linhas.append(f"  • {label}: {antes_str} → {depois_str}")

	return "\n".join(linhas)


def notificar_alteracao_calendario(
	evento_name: str,
	tipo_alteracao: str,
	atividade: str = "",
	inicio: str = "",
	secao: str = "",
	local: str = "",
	changed_fields: dict | None = None,
	secoes: list[str] | None = None,
	todo_o_grupo: bool = False,
) -> None:
	"""Envia notificacao WhatsApp para Gestor de Metodos e Equipe de Metodos.

	Args:
		evento_name: Name do documento Calendario.
		tipo_alteracao: "criado", "atualizado" ou "excluido".
		atividade: Nome da atividade do evento.
		inicio: Data/hora de início do evento (string formatada).
		secao: Seção do evento (formato antigo, um documento por seção).
		secoes: Seções participantes da atividade.
		todo_o_grupo: A atividade vale para o grupo todo.
		local: Local do evento.
		changed_fields: Dict {campo: (valor_antes, valor_depois)} para tipo "atualizado".
	"""
	logger = frappe.logger("calendario_notificacoes", allow_site=True)

	try:
		destinatarios = _buscar_telefones_por_roles(_ROLES_METODOS)
		if not destinatarios:
			logger.info(
				f"Notificacao de calendario '{evento_name}' nao enviada: "
				"nenhum destinatario com Gestor de Metodos ou Equipe de Metodos possui telefone."
			)
			return

		icone = {
			"criado": "🗓️ Novo evento",
			"atualizado": "✏️ Evento atualizado",
			"excluido": "🗑️ Evento removido",
		}.get(tipo_alteracao, "📅 Alteração no calendário")

		linhas = [icone, ""]

		if atividade:
			linhas.append(f"*Atividade:* {atividade}")
		if inicio:
			linhas.append(f"*Data/Hora:* {inicio}")
		if todo_o_grupo:
			linhas.append("*Seções:* Todo o grupo")
		elif secoes:
			linhas.append(f"*{'Seção' if len(secoes) == 1 else 'Seções'}:* {', '.join(secoes)}")
		elif secao:
			linhas.append(f"*Seção:* {secao}")
		if local:
			linhas.append(f"*Local:* {local}")

		if tipo_alteracao == "atualizado" and changed_fields:
			detalhes = _formatar_detalhes_alteracao(changed_fields)
			if detalhes:
				linhas.append("")
				linhas.append("*Alterações:*")
				linhas.append(detalhes)

		mensagem = "\n".join(linhas)
		# Uma importação ou edição em lote mexe em dezenas de eventos de uma vez: em 28/11/2026
		# foram 623 avisos num dia para as mesmas 7 pessoas. Cada aviso espera 30 minutos na fila
		# e sai junto com os outros da mesma pessoa, numa mensagem só.
		nao_antes_de = add_to_date(now_datetime(), minutes=ESPERA_PARA_AGRUPAR_MINUTOS)

		verbo = {"criado": "entrou no", "excluido": "saiu do"}.get(tipo_alteracao, "mudou no")
		titulo = f"{atividade or 'Atividade'} {verbo} calendário"
		removida = tipo_alteracao == "excluido"
		for dest in destinatarios:
			try:
				notificar(
					dest.get("usuario"),
					"calendario.alteracao",
					titulo=titulo,
					resumo=" · ".join(x for x in (inicio, local) if x),
					link=None if removida else f"/calendario/atividades/{evento_name}",
					rotulo_acao=None if removida else "Ver atividade",
					referencia=("Calendario", evento_name),
					# Edição em lote: a central junta os avisos da mesma hora num só, como a fila
					# do WhatsApp junta as mensagens.
					agrupar={
						"titulo": "Mudanças no calendário",
						"resumo": "{n} atividades mudaram na última hora.",
						"link": "/calendario/atividades",
						"rotulo_acao": "Ver calendário",
					},
					whatsapp={
						"numero": dest["telefone"],
						"mensagem": mensagem,
						"contexto": {
							"assunto": "Alteração no calendário",
							"destinatario_nome": dest.get("nome"),
						},
						"fila": {
							"chave_agrupamento": f"calendario:{_normalize_phone(dest['telefone'])}",
							"nao_antes_de": nao_antes_de,
						},
					},
				)
			except Exception:
				frappe.log_error(
					frappe.get_traceback(),
					f"Notificacao calendario para {dest.get('nome')} ({dest.get('telefone')})",
				)

		logger.info(
			f"Notificacao de calendario '{evento_name}' ({tipo_alteracao}) "
			f"enfileirada para {len(destinatarios)} destinatario(s)."
		)

	except Exception:
		frappe.log_error(frappe.get_traceback(), f"Notificacao calendario {evento_name}")
