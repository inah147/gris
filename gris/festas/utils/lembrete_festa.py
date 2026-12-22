# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Lembrete da festa pelo WhatsApp, disparado pela aba Convites de /festas/festa.

Cada número recebe uma única mensagem:

- quem comprou mais de um convite (somando todos os pedidos com o mesmo telefone) recebe o
  texto do comprador, com os convites que estão no telefone dele anexados e a lista de para
  onde foram os convites dos demais convidados;
- todo outro convidado com telefone recebe o texto do convidado, com o próprio convite.

Ficam de fora os pedidos não pagos, as vendas na porta (presencial ou Opção de portaria) e
quem já entrou na festa.
"""

from __future__ import annotations

import base64
import re
from collections import defaultdict

import frappe
from frappe.utils import add_days, get_datetime, getdate, today

TIPO_CONVIDADO = "convidado"
TIPO_COMPRADOR = "comprador"
STATUS_ENTROU = "Entrou"
DIAS_DA_SEMANA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


# ---------- Destinatários ----------


def _chave_telefone(telefone: str | None) -> str:
	"""Telefone no formato da Evolution: é o que diz se duas linhas são o mesmo WhatsApp."""
	from gris.utils.whatsapp import _normalize_phone

	digitos = re.sub(r"\D", "", telefone or "")
	return _normalize_phone(digitos) if digitos else ""


def _convidados_da_festa(festa_name: str) -> list[frappe._dict]:
	return frappe.db.sql(
		"""
		SELECT cf.name AS convite,
		       cf.nome_pagador,
		       cf.telefone_pagador,
		       ccf.name AS convidado_row,
		       ccf.nome,
		       ccf.email,
		       ccf.telefone,
		       lef.status AS status_entrada
		  FROM `tabConvite Festa` cf
		  JOIN `tabCobranca Infinitepay` ci ON ci.name = cf.cobranca_infinitepay
		  JOIN `tabConvidado Convite Festa` ccf
		    ON ccf.parent = cf.name
		   AND ccf.parenttype = 'Convite Festa'
		   AND ccf.parentfield = 'convidados'
		  LEFT JOIN `tabLista Entrada Festa` lef ON lef.convidado_row = ccf.name
		 WHERE cf.festa = %(festa)s
		   AND IFNULL(cf.presencial, 0) = 0
		   AND ci.status = 'Pago'
		   AND NOT EXISTS (
		       SELECT 1
		         FROM `tabItem Convite Festa` it
		         JOIN `tabOpcao Convite Festa` op ON op.name = it.opcao_convite
		        WHERE it.parent = cf.name
		          AND it.parenttype = 'Convite Festa'
		          AND it.eh_convite = 1
		          AND op.portaria = 1
		   )
		 ORDER BY cf.creation, ccf.idx
		""",
		{"festa": festa_name},
		as_dict=True,
	)


def montar_lembretes(festa_name: str) -> dict:
	"""Decide quem recebe qual mensagem, sem enviar nada.

	Returns:
		`{"destinatarios": [...], "sem_telefone": int}`. Cada destinatário tem `telefone`
		(normalizado), `tipo` (convidado/comprador), `nome`, `anexos` (linhas cujo PDF vai
		junto) e `lista` (convidados citados na mensagem do comprador).
	"""
	linhas = _convidados_da_festa(festa_name)

	compradas: dict[str, list] = defaultdict(list)
	proprias: dict[str, list] = defaultdict(list)
	ordem: dict[str, None] = {}
	sem_telefone = 0
	for linha in linhas:
		linha.chave = _chave_telefone(linha.telefone)
		linha.entrou = linha.status_entrada == STATUS_ENTROU
		chave_pagador = _chave_telefone(linha.telefone_pagador)
		if chave_pagador:
			compradas[chave_pagador].append(linha)
			ordem.setdefault(chave_pagador)
		if linha.chave:
			proprias[linha.chave].append(linha)
			ordem.setdefault(linha.chave)
		elif not linha.entrou:
			sem_telefone += 1

	destinatarios = []
	for chave in ordem:
		minhas = proprias.get(chave, [])
		anexos = [linha for linha in minhas if not linha.entrou]
		if minhas and not anexos:
			# Já está na festa.
			continue
		pedidos = compradas.get(chave, [])
		if len(pedidos) > 1:
			destinatarios.append(
				frappe._dict(
					telefone=chave,
					tipo=TIPO_COMPRADOR,
					nome=pedidos[0].nome_pagador,
					anexos=anexos,
					lista=[linha for linha in pedidos if linha.chave != chave],
				)
			)
		elif anexos:
			destinatarios.append(
				frappe._dict(
					telefone=chave,
					tipo=TIPO_CONVIDADO,
					nome=anexos[0].nome,
					anexos=anexos,
					lista=[],
				)
			)
	return {"destinatarios": destinatarios, "sem_telefone": sem_telefone}


# ---------- Textos ----------


def quando_e_a_festa(festa, hoje=None) -> str:
	"""'é hoje, às 19:00' / 'é amanhã (25/10), às 19:00' / 'é no dia 25/10 (sábado), às 19:00'."""
	from gris.www.festas.convite_confirmado import _formatar_horario

	hoje = getdate(hoje or today())
	data = getdate(festa.data)
	if data == hoje:
		quando = "é hoje"
	elif data == getdate(add_days(hoje, 1)):
		quando = f"é amanhã ({data:%d/%m})"
	else:
		quando = f"é no dia {data:%d/%m} ({DIAS_DA_SEMANA[data.weekday()]})"
	horario = _formatar_horario(festa.horario_inicio)
	if horario:
		quando += f", às {horario}"
	return quando


def mascarar_email(email: str | None) -> str:
	if not email or "@" not in email:
		return ""
	local, _, dominio = email.partition("@")
	return f"{local[:3]}***@{dominio}"


def mascarar_telefone(telefone: str | None) -> str:
	digitos = re.sub(r"\D", "", telefone or "")
	if len(digitos) <= 4:
		return "*" * len(digitos)
	return f"{digitos[:2]}{'*' * (len(digitos) - 4)}{digitos[-2:]}"


def _linha_da_lista(convidado) -> str:
	from gris.festas.doctype.convite_festa.convite_festa import _primeiro_nome

	contatos = [c for c in (mascarar_email(convidado.email), mascarar_telefone(convidado.telefone)) if c]
	linha = f"- {_primeiro_nome(convidado.nome)}"
	if contatos:
		linha += f" - {' | '.join(contatos)}"
	return linha


def texto_do_lembrete(festa, destinatario, hoje=None) -> str:
	from gris.festas.doctype.convite_festa.convite_festa import _primeiro_nome

	festa_nome = festa.nome_festa or festa.name
	lembrete = f"Passando para te lembrar que a festa {festa_nome} {quando_e_a_festa(festa, hoje)}!"
	paragrafos = [f"Oi, {_primeiro_nome(destinatario.nome)}!"]

	varios = len(destinatario.anexos) > 1
	if destinatario.tipo == TIPO_CONVIDADO:
		convite = "aqui estão seus convites" if varios else "aqui está seu convite"
		paragrafos.append(f"{lembrete} Para facilitar, {convite}.")
	else:
		if destinatario.anexos:
			convite = "aqui estão os seus convites" if varios else "aqui está o seu convite"
			lembrete += f" Para te ajudar, {convite}."
		paragrafos.append(lembrete)
		if destinatario.lista:
			paragrafos.append(
				"Além disso, os convites dos seus convidados foram enviados para:\n"
				+ "\n".join(_linha_da_lista(c) for c in destinatario.lista)
			)

	paragrafos.append("Te esperamos lá para se divertir com a gente ❤️")
	return "\n\n".join(paragrafos)


# ---------- Envio ----------


def enviar_lembrete_festa(festa_name: str) -> None:
	"""Job de background: manda o lembrete a todos os destinatários de `montar_lembretes`.

	Não grava nada no Convite Festa nem nas linhas de convidado (o job do e-mail e o do
	WhatsApp gravam nelas por linha); o histórico fica no Log de Mensagem.
	"""
	from gris.utils.whatsapp_errors import WhatsAppConfigurationError, WhatsAppDesconectadoError

	festa = frappe.db.get_value(
		"Festa", festa_name, ["name", "nome_festa", "data", "horario_inicio"], as_dict=True
	)
	if not festa:
		return

	destinatarios = montar_lembretes(festa_name)["destinatarios"]
	convites: dict = {}
	falhas: list[str] = []
	# Sem pausa aqui: tudo entra na fila do WhatsApp, que manda no ritmo que protege o número
	# (`gris.utils.whatsapp_fila`). Foi uma rajada deste lembrete (~150 PDFs em dois minutos,
	# 24/10/2026) que antecedeu a primeira queda do número do grupo.
	for destinatario in destinatarios:
		try:
			_enviar_lembrete(festa, destinatario, convites)
		except (WhatsAppConfigurationError, WhatsAppDesconectadoError):
			# Integração desligada, incompleta ou sem sessão: nenhum envio vai passar.
			frappe.log_error(
				message=frappe.get_traceback(),
				title=f"WhatsApp indisponível para o lembrete da festa ({festa_name})",
			)
			return
		except Exception as exc:
			falhas.append(f"- {destinatario.nome} ({mascarar_telefone(destinatario.telefone)}): {exc}")
		# Commit por número: as mensagens já saíram, e o Log de Mensagem de cada uma precisa
		# sobreviver se o job morrer no meio.
		frappe.db.commit()  # nosemgrep

	if falhas:
		frappe.log_error(
			message="\n".join(falhas),
			title=f"Lembrete da festa não chegou a {len(falhas)} número(s) ({festa_name})",
		)


def inicio_da_festa(festa):
	"""Data e hora em que a festa começa; sem horário, o fim do dia da festa."""
	horario = festa.get("horario_inicio")
	if horario in (None, ""):
		return get_datetime(f"{getdate(festa.data)} 23:59:59")
	return get_datetime(f"{getdate(festa.data)} {horario}")


def _enviar_lembrete(festa, destinatario, convites: dict) -> None:
	"""Uma notificação por destinatário; os PDFs dele saem em sequência.

	A primeira mensagem (o texto do lembrete, sozinho ou como legenda do primeiro PDF) passa
	por ``notificar`` e entra na central de quem tem login; os demais PDFs são só mais
	mensagens do mesmo aviso, ligadas à mesma notificação pelo contexto.
	"""
	from gris.api.festas.convite_publico import url_convite
	from gris.festas.doctype.convite_festa.convite_festa import DESTINATARIO_CONVIDADO
	from gris.utils import whatsapp as transporte
	from gris.utils.notificacoes import caminho, notificar
	from gris.utils.notificacoes_usuarios import usuario_do_contato
	from gris.utils.whatsapp_errors import (
		WhatsAppConfigurationError,
		WhatsAppDesconectadoError,
		WhatsAppNumberNotFoundError,
	)

	festa_nome = festa.nome_festa or festa.name
	texto = texto_do_lembrete(festa, destinatario)
	contexto = {
		"assunto": f"Lembrete da festa {festa_nome}",
		"destinatario_tipo": DESTINATARIO_CONVIDADO,
		"destinatario_nome": destinatario.nome,
	}
	# Lembrete que não saiu até a festa começar não serve mais.
	fila = {"expira_em": inicio_da_festa(festa)}
	anexos = destinatario.anexos or []
	envio_whatsapp = {"numero": destinatario.telefone, "enqueue": False, "contexto": contexto, "fila": fila}
	if anexos:
		envio_whatsapp.update(_whatsapp_do_anexo(festa_nome, anexos[0], texto, convites))
	else:
		envio_whatsapp["mensagem"] = texto

	unico = anexos[0] if len(anexos) == 1 else None
	envio = notificar(
		usuario_do_contato(anexos[0].email if anexos else None, destinatario.telefone),
		"festas.lembrete",
		titulo=f"A festa {festa_nome} {quando_e_a_festa(festa)}",
		resumo=(
			"Seus convites seguem no WhatsApp: apresente o QR code na entrada."
			if anexos
			else "Os convites dos seus convidados já foram enviados para eles."
		),
		link=caminho(url_convite(unico.convidado_row)) if unico else None,
		rotulo_acao="Ver convite" if unico else None,
		referencia=("Festa", festa.name),
		whatsapp=envio_whatsapp,
	)

	contexto_dos_demais = {**contexto, "notificacao": envio.notificacao}
	for linha in anexos[1:]:
		extra = _whatsapp_do_anexo(festa_nome, linha, f"🎟️ Convite de {linha.nome}", convites)
		if "midia" in extra:
			try:
				midia = dict(extra["midia"])
				transporte.enviar_midia(
					destinatario.telefone,
					midia.pop("tipo"),
					midia.pop("url_ou_base64"),
					**midia,
					enqueue=False,
					contexto=contexto_dos_demais,
					**fila,
				)
				continue
			except (WhatsAppConfigurationError, WhatsAppDesconectadoError, WhatsAppNumberNotFoundError):
				raise
			except Exception:
				# Mídia recusada: vai o texto com o link do convite, logo abaixo.
				pass
		transporte.enviar_texto(
			destinatario.telefone,
			extra.get("mensagem") or extra["texto_de_reserva"],
			enqueue=False,
			contexto=contexto_dos_demais,
			**fila,
		)


def _whatsapp_do_anexo(festa_nome: str, linha, legenda: str, convites: dict) -> dict:
	"""O PDF do convite de ``linha`` com ``legenda``; sem o PDF, o texto com o link do convite."""
	from gris.api.festas.convite_publico import url_convite
	from gris.festas.doctype.convite_festa.convite_festa import _safe_filename
	from gris.festas.utils import convite_qr

	so_o_link = (
		f"{legenda}\n\nVeja o QR code do convite de {linha.nome} em:\n"
		f"{url_convite(linha.convidado_row)}\n"
		"(confirme com os 4 últimos dígitos deste WhatsApp)"
	)
	if linha.convite not in convites:
		convites[linha.convite] = frappe.get_doc("Convite Festa", linha.convite)
	convite = convites[linha.convite]
	convidado = next(c for c in convite.convidados if c.name == linha.convidado_row)
	try:
		pdf = convite_qr.gerar_pdf_convite(convite, convidado)
	except Exception:
		# Sem o PDF, vai o texto com o link do convite (como no envio do convite).
		return {"mensagem": so_o_link}
	return {
		"midia": {
			"tipo": "document",
			"url_ou_base64": base64.b64encode(pdf).decode(),
			"caption": legenda,
			"nome_arquivo": _safe_filename(festa_nome, linha.nome),
			"mimetype": "application/pdf",
		},
		"texto_de_reserva": so_o_link,
	}
