"""Chat do Assistente no Portal, servido pelo Axon.

Cada pessoa conversa com a própria chave delegada ``user:<servico>/<username>`` (o Axon separa as conversas
por dono); o Gris guarda o índice local (dono, título) em "Conversa Assistente" e o
custo de cada resposta em "Uso de LLM".

Quando o assistant usa o MCP do Gris por pessoa (``gris.api.mcp.delegacao``), o Axon só
aceita pedido efêmero, sem ``conversation_id``. Nesse caso a conversa fica no Gris
(``historico_local`` e a tabela ``mensagens``), vai inteira a cada pergunta e leva o token
curto da pessoa. Uma conversa antiga do Axon é trazida para o Gris na primeira pergunta
nova e apagada de lá.

``enviar_mensagem`` devolve um ``text/event-stream``. O commit da conversa acontece
antes do stream; o uso é gravado no fim do stream, ainda dentro da requisição: o
Frappe só destrói a conexão quando o iterador da resposta termina.
"""

from __future__ import annotations

import json

import frappe
import requests
from frappe.utils import now_datetime
from werkzeug.wrappers import Response

from gris.api.llm.config import OPCOES_CHAT, PROVEDOR_AXON, SUBTITULO_CHAT_PADRAO, ConfigLLM, obter_config
from gris.api.llm.contas import garantir_conta, usuario_tem_acesso
from gris.api.llm.errors import LLMBudgetError, LLMConfigurationError, LLMRequestError
from gris.api.llm.orcamento import situacao, verificar_orcamento
from gris.api.llm.providers import axon
from gris.api.llm.uso import interpretar_usage_axon, registrar_uso
from gris.api.mcp import delegacao as mcp_delegado

DOCTYPE_CONVERSA = "Conversa Assistente"
DOCTYPE_MENSAGEM = "Mensagem Conversa Assistente"
# Mensagens anteriores que vão em cada pergunta de uma conversa guardada no Gris.
LIMITE_HISTORICO = 40
TAMANHO_MAXIMO_MENSAGEM = 4000
TAMANHO_TITULO = 80
LIMITE_CONVERSAS = 50
FUNCIONALIDADE = "chat"

MENSAGEM_FALHA = "Não consegui responder agora. Tente de novo em instantes."
MENSAGEM_INDISPONIVEL = "O assistente não está disponível no momento."


class ErroChat(Exception):
	def __init__(self, codigo: str, mensagem: str, status: int = 400, **extra):
		super().__init__(mensagem)
		self.codigo = codigo
		self.mensagem = mensagem
		self.status = status
		self.extra = extra

	def como_dict(self) -> dict:
		return {"ok": False, "error": {"code": self.codigo, "message": self.mensagem, **self.extra}}


# ---------------------------------------------------------------- acesso


def _exigir_acesso() -> tuple[str, ConfigLLM]:
	usuario = frappe.session.user
	if not usuario or usuario == "Guest":
		raise ErroChat("nao_autenticado", "Entre no portal para usar o assistente.", 401)
	cfg = obter_config()
	if not (cfg.usa_axon and cfg.assistants_chat):
		raise ErroChat("indisponivel", MENSAGEM_INDISPONIVEL, 503)
	if not usuario_tem_acesso(usuario, cfg):
		raise ErroChat("sem_acesso", "Você não tem acesso ao assistente.", 403)
	return usuario, cfg


def _dono(conversation_id: str | None) -> str | None:
	if not conversation_id:
		return None
	return frappe.db.get_value(DOCTYPE_CONVERSA, {"conversation_id": conversation_id}, "usuario")


def _exigir_dono(conversation_id: str, usuario: str) -> None:
	# Mesma resposta para "não existe" e "é de outra pessoa", como o próprio Axon.
	if not conversation_id or _dono(conversation_id) != usuario:
		raise ErroChat("conversa_nao_encontrada", "Conversa não encontrada.", 404)


def contexto_portal(context) -> None:
	"""Hook ``update_website_context``: liga o widget só para quem pode usá-lo."""
	context.assistente_habilitado = False
	usuario = frappe.session.user
	if not usuario or usuario == "Guest":
		return
	try:
		valores = frappe.db.get_values_from_single(
			[
				"provedor",
				*(campo for _rotulo, campo in OPCOES_CHAT.values()),
				"axon_papel_usuarios",
				"axon_chat_subtitulo",
				"axon_chat_sugestoes",
			],
			None,
			"Configuracoes LLM",
			as_dict=True,
		)
		cfg = valores[0] if valores else {}
		opcoes = [
			{"chave": chave, "rotulo": rotulo}
			for chave, (rotulo, campo) in OPCOES_CHAT.items()
			if cfg.get(campo)
		]
		if cfg.get("provedor") != PROVEDOR_AXON or not opcoes:
			return
		papel = cfg.get("axon_papel_usuarios") or "Usuário Assistente IA"
		if papel not in frappe.get_roles(usuario):
			return
		context.assistente_habilitado = True
		context.assistente = {
			"subtitulo": cfg.get("axon_chat_subtitulo") or SUBTITULO_CHAT_PADRAO,
			"sugestoes": [
				linha.strip()
				for linha in (cfg.get("axon_chat_sugestoes") or "").splitlines()
				if linha.strip()
			][:6],
			"opcoes": opcoes,
		}
	except Exception:
		context.assistente_habilitado = False


# ---------------------------------------------------------------- endpoints


def _responder_erro(erro: ErroChat) -> Response:
	return Response(
		json.dumps(erro.como_dict(), ensure_ascii=False), status=erro.status, mimetype="application/json"
	)


def _traduzir_erro_axon(exc: LLMRequestError) -> ErroChat:
	if isinstance(exc, LLMBudgetError):
		return ErroChat("orcamento_esgotado", str(exc), 403)
	status = getattr(exc, "status", None)
	if status == 429:
		return ErroChat(
			"limite_de_uso",
			"Muitas mensagens seguidas. Espere um pouco e tente de novo.",
			429,
			retry_after=getattr(exc, "retry_after", None),
		)
	if status == 404 or getattr(exc, "code", None) == "conversation_assistant_mismatch":
		return ErroChat("conversa_nao_encontrada", "Essa conversa não está mais disponível.", 404)
	frappe.log_error(title="Chat do assistente: falha no Axon", message=str(exc))
	return ErroChat("falha", MENSAGEM_FALHA, 502)


@frappe.whitelist()
def estado() -> dict:
	try:
		usuario, cfg = _exigir_acesso()
	except ErroChat as erro:
		return {"ok": True, "habilitado": False, "motivo": erro.codigo}
	orcamento = situacao(usuario, cfg)
	return {
		"ok": True,
		"habilitado": True,
		"subtitulo": cfg.axon_chat_subtitulo,
		"sugestoes": cfg.axon_chat_sugestoes,
		"opcoes": cfg.opcoes_chat,
		# Só o que a pessoa precisa saber; valores do orçamento ficam no Desk.
		"bloqueado": orcamento["bloqueado"],
		"mensagem_orcamento": orcamento["mensagem"] if orcamento["bloqueado"] else None,
	}


@frappe.whitelist(methods=["POST"])
def enviar_mensagem(mensagem: str, conversation_id: str | None = None, opcao: str | None = None) -> Response:
	texto = (mensagem or "").strip()
	conversation_id = (conversation_id or "").strip() or None
	opcao = (opcao or "").strip() or None
	try:
		usuario, cfg = _exigir_acesso()
		if not texto:
			raise ErroChat("mensagem_vazia", "Escreva uma mensagem.")
		if len(texto) > TAMANHO_MAXIMO_MENSAGEM:
			raise ErroChat(
				"mensagem_longa",
				f"A mensagem passou de {TAMANHO_MAXIMO_MENSAGEM} caracteres. Resuma e envie de novo.",
			)
		if conversation_id:
			_exigir_dono(conversation_id, usuario)
		assistant, opcao = _assistant_da_conversa(cfg, conversation_id, opcao)
		verificar_orcamento(usuario, cfg)
		_username, chave = garantir_conta(usuario, cfg)
		delegacao = mcp_delegado.delegacao_do_assistant(assistant)
		if delegacao:
			mcp_delegado.exigir_destino_confiavel(assistant, delegacao)
		local = bool(delegacao) or _historico_local(conversation_id)
		if not local:
			resposta_axon = axon.abrir_stream(
				cfg, assistant=assistant, chave=chave, mensagem=texto, conversation_id=conversation_id
			)
			token = None
		else:
			if conversation_id and not _historico_local(conversation_id):
				_trazer_do_axon(cfg, chave, conversation_id)
			conversation_id = conversation_id or _novo_id()
			resposta_axon, token = _abrir_efemero(
				cfg,
				assistant=assistant,
				chave=chave,
				texto=texto,
				historico=_historico(conversation_id),
				usuario=usuario if delegacao else None,
			)
	except ErroChat as erro:
		return _responder_erro(erro)
	except frappe.PermissionError:
		return _responder_erro(ErroChat("sem_acesso", "Você não tem acesso ao assistente.", 403))
	except LLMConfigurationError as exc:
		frappe.log_error(title="Chat do assistente: configuração", message=str(exc))
		return _responder_erro(ErroChat("indisponivel", MENSAGEM_INDISPONIVEL, 503))
	except LLMRequestError as exc:
		return _responder_erro(_traduzir_erro_axon(exc))

	novo_id = (
		conversation_id if local else (resposta_axon.headers.get("X-Conversation-Id") or conversation_id)
	)
	if novo_id:
		_registrar_conversa(novo_id, usuario, texto, assistant, historico_local=local, opcao=opcao)
	if local:
		_gravar_mensagem(novo_id, "user", texto)
	# A conversa precisa existir antes do stream: a página pode ser fechada no meio.
	frappe.db.commit()  # nosemgrep

	return Response(
		_eventos(
			resposta_axon,
			usuario=usuario,
			cfg=cfg,
			assistant=assistant,
			conversation_id=novo_id,
			historico_local=local,
			token_mcp=token,
		),
		mimetype="text/event-stream",
		headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Conversation-Id": novo_id or ""},
	)


@frappe.whitelist()
def listar_conversas() -> dict:
	try:
		usuario, _cfg = _exigir_acesso()
	except ErroChat as erro:
		return erro.como_dict()
	conversas = frappe.get_all(
		DOCTYPE_CONVERSA,
		filters={"usuario": usuario},
		fields=["conversation_id", "titulo", "ultima_atividade"],
		order_by="ultima_atividade desc",
		limit_page_length=LIMITE_CONVERSAS,
	)
	return {"ok": True, "conversas": conversas}


@frappe.whitelist()
def abrir_conversa(conversation_id: str) -> dict:
	try:
		usuario, cfg = _exigir_acesso()
		_exigir_dono(conversation_id, usuario)
		if _historico_local(conversation_id):
			return {
				"ok": True,
				"conversation_id": conversation_id,
				"opcao": _opcao_da_conversa(cfg, conversation_id),
				"mensagens": _mensagens_locais(conversation_id),
			}
		_username, chave = garantir_conta(usuario, cfg)
		dados = axon.obter_conversa(cfg, chave=chave, conversation_id=conversation_id)
	except ErroChat as erro:
		return erro.como_dict()
	except frappe.PermissionError:
		return ErroChat("sem_acesso", "Você não tem acesso ao assistente.", 403).como_dict()
	except LLMConfigurationError:
		return ErroChat("indisponivel", MENSAGEM_INDISPONIVEL, 503).como_dict()
	except LLMRequestError as exc:
		erro = _traduzir_erro_axon(exc)
		if erro.codigo == "conversa_nao_encontrada":
			# Expirou no Axon (180 dias sem uso): tira do histórico local também.
			_apagar_indice(conversation_id)
		return erro.como_dict()

	mensagens = [
		{
			"role": m.get("role"),
			"content": _texto_da_mensagem(m.get("content")),
			"at": m.get("at"),
			"citacoes": _citacoes(m.get("citations")) if m.get("role") == "assistant" else [],
		}
		for m in (dados.get("messages") or [])
		if isinstance(m, dict) and m.get("role") in ("user", "assistant")
	]
	return {
		"ok": True,
		"conversation_id": conversation_id,
		"opcao": _opcao_da_conversa(cfg, conversation_id),
		"mensagens": mensagens,
	}


@frappe.whitelist(methods=["POST"])
def excluir_conversa(conversation_id: str) -> dict:
	try:
		usuario, cfg = _exigir_acesso()
		_exigir_dono(conversation_id, usuario)
		if not _historico_local(conversation_id):
			_username, chave = garantir_conta(usuario, cfg)
			axon.excluir_conversa(cfg, chave=chave, conversation_id=conversation_id)
	except ErroChat as erro:
		return erro.como_dict()
	except frappe.PermissionError:
		return ErroChat("sem_acesso", "Você não tem acesso ao assistente.", 403).como_dict()
	except LLMConfigurationError:
		return ErroChat("indisponivel", MENSAGEM_INDISPONIVEL, 503).como_dict()
	except LLMRequestError as exc:
		return _traduzir_erro_axon(exc).como_dict()

	_apagar_indice(conversation_id)
	return {"ok": True}


# ---------------------------------------------------------------- auxiliares


def _texto_da_mensagem(conteudo) -> str:
	if isinstance(conteudo, str):
		return conteudo
	if isinstance(conteudo, list):
		return "\n".join(
			parte.get("text", "")
			for parte in conteudo
			if isinstance(parte, dict) and parte.get("type") == "text"
		)
	return ""


def _titulo(texto: str) -> str:
	linha = " ".join(texto.split())
	return linha if len(linha) <= TAMANHO_TITULO else linha[: TAMANHO_TITULO - 1].rstrip() + "…"


def _registrar_conversa(
	conversation_id: str,
	usuario: str,
	texto: str,
	assistant: str,
	*,
	historico_local: bool = False,
	opcao: str | None = None,
) -> None:
	if frappe.db.exists(DOCTYPE_CONVERSA, conversation_id):
		frappe.db.set_value(DOCTYPE_CONVERSA, conversation_id, "ultima_atividade", now_datetime())
		return
	# Índice de sistema; a posse já foi validada (a conversa acabou de ser criada por esta pessoa).
	frappe.get_doc(
		{
			"doctype": DOCTYPE_CONVERSA,
			"conversation_id": conversation_id,
			"usuario": usuario,
			"titulo": _titulo(texto),
			"assistant": assistant,
			"ultima_atividade": now_datetime(),
			"historico_local": 1 if historico_local else 0,
			"opcao": opcao,
		}
	).insert(ignore_permissions=True)


# ---------------------------------------------------------------- opção do chat


def _assistant_da_conversa(
	cfg: ConfigLLM, conversation_id: str | None, opcao: str | None
) -> tuple[str, str | None]:
	"""Assistant e opção da pergunta.

	Conversa nova usa a opção escolhida (ou a padrão). Conversa existente fica no
	assistant em que começou, mesmo que a configuração da opção mude depois: a conversa
	guardada no Axon é presa ao assistant, e trocar no meio misturaria acervos.
	"""
	if conversation_id:
		assistant = frappe.db.get_value(DOCTYPE_CONVERSA, conversation_id, "assistant")
		if assistant:
			return assistant, _opcao_da_conversa(cfg, conversation_id)
	if opcao and opcao not in cfg.assistants_chat:
		raise ErroChat(
			"opcao_indisponivel",
			"Essa opção do assistente não está mais disponível. Recarregue a página.",
			409,
		)
	opcao = cfg.opcao_do_chat(opcao)
	return cfg.assistants_chat[opcao], opcao


def _opcao_da_conversa(cfg: ConfigLLM, conversation_id: str) -> str | None:
	valores = frappe.db.get_value(DOCTYPE_CONVERSA, conversation_id, ["opcao", "assistant"], as_dict=True)
	if not valores:
		return None
	return valores.opcao or cfg.opcao_do_assistant(valores.assistant)


# ---------------------------------------------------------------- conversa guardada no Gris


def _novo_id() -> str:
	return f"gris-{frappe.generate_hash(length=24)}"


def _historico_local(conversation_id: str | None) -> bool:
	if not conversation_id:
		return False
	return bool(frappe.db.get_value(DOCTYPE_CONVERSA, conversation_id, "historico_local"))


def _linhas(conversation_id: str, limite: int | None = None) -> list[dict]:
	linhas = frappe.get_all(
		DOCTYPE_MENSAGEM,
		filters={"parent": conversation_id, "parenttype": DOCTYPE_CONVERSA, "parentfield": "mensagens"},
		fields=["papel", "conteudo", "citacoes", "enviada_em"],
		order_by="idx desc",
		limit_page_length=limite or 0,
	)
	return list(reversed(linhas))


def _historico(conversation_id: str) -> list[dict]:
	"""Texto das últimas mensagens, no formato da OpenAI, para o pedido efêmero."""
	return [
		{"role": linha.papel, "content": linha.conteudo or ""}
		for linha in _linhas(conversation_id, LIMITE_HISTORICO)
		if linha.papel in ("user", "assistant")
	]


def _mensagens_locais(conversation_id: str) -> list[dict]:
	mensagens = []
	for linha in _linhas(conversation_id):
		citacoes = linha.citacoes
		if isinstance(citacoes, str):
			try:
				citacoes = json.loads(citacoes)
			except ValueError:
				citacoes = []
		mensagens.append(
			{
				"role": linha.papel,
				"content": linha.conteudo or "",
				"at": str(linha.enviada_em) if linha.enviada_em else None,
				"citacoes": citacoes if isinstance(citacoes, list) else [],
			}
		)
	return mensagens


def _gravar_mensagem(
	conversation_id: str, papel: str, conteudo: str, citacoes: list | None = None, enviada_em=None
) -> None:
	# Linha inserida sozinha: salvar a conversa inteira regravaria as outras linhas.
	idx = frappe.db.count(DOCTYPE_MENSAGEM, {"parent": conversation_id, "parenttype": DOCTYPE_CONVERSA}) + 1
	frappe.get_doc(
		{
			"doctype": DOCTYPE_MENSAGEM,
			"parent": conversation_id,
			"parenttype": DOCTYPE_CONVERSA,
			"parentfield": "mensagens",
			"idx": idx,
			"papel": papel,
			"conteudo": conteudo,
			"citacoes": json.dumps(citacoes or [], ensure_ascii=False),
			"enviada_em": enviada_em or now_datetime(),
		}
	).insert(ignore_permissions=True)


def _trazer_do_axon(cfg: ConfigLLM, chave: str, conversation_id: str) -> None:
	"""Conversa antiga, guardada no Axon: copia para o Gris e apaga de lá.

	O assistant passou a usar o MCP por pessoa, que não aceita ``conversation_id``.
	"""
	dados = axon.obter_conversa(cfg, chave=chave, conversation_id=conversation_id)
	for m in dados.get("messages") or []:
		if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
			continue
		_gravar_mensagem(
			conversation_id,
			m["role"],
			_texto_da_mensagem(m.get("content")),
			_citacoes(m.get("citations")) if m["role"] == "assistant" else [],
			enviada_em=None,
		)
	frappe.db.set_value(DOCTYPE_CONVERSA, conversation_id, "historico_local", 1)
	frappe.db.commit()  # nosemgrep
	try:
		axon.excluir_conversa(cfg, chave=chave, conversation_id=conversation_id)
	except LLMRequestError:
		# A cópia já está no Gris; a do Axon expira sozinha (180 dias sem uso).
		frappe.log_error(title="Chat do assistente: conversa antiga não apagada no Axon")


def _abrir_efemero(
	cfg: ConfigLLM, *, assistant: str, chave: str, texto: str, historico: list[dict], usuario: str | None
):
	"""Abre o stream efêmero. Com ``usuario``, emite o token do MCP e o revoga se a abertura falhar."""
	token = mcp_delegado.emitir_token(usuario) if usuario else None
	if token:
		# O Axon chama o MCP do Gris em outra requisição, que só enxerga o token já gravado.
		frappe.db.commit()  # nosemgrep
	try:
		resposta = axon.abrir_stream(
			cfg, assistant=assistant, chave=chave, mensagem=texto, historico=historico, token_mcp=token
		)
	except Exception:
		_revogar(token)
		raise
	return resposta, token


def _revogar(token: str | None) -> None:
	if token:
		mcp_delegado.revogar_token(token)
		frappe.db.commit()  # nosemgrep


def _apagar_indice(conversation_id: str) -> None:
	if frappe.db.exists(DOCTYPE_CONVERSA, conversation_id):
		# A posse foi conferida por quem chama; o DocType é só de System Manager.
		frappe.delete_doc(DOCTYPE_CONVERSA, conversation_id, ignore_permissions=True, force=True)


def _sse(evento: dict) -> str:
	return f"data: {json.dumps(evento, ensure_ascii=False)}\n\n"


ETAPAS = {
	"retrieve": "Procurando nas fontes…",
	"rerank": "Escolhendo o que é relevante…",
	"tool": "Consultando os dados…",
	"generate": "Escrevendo…",
}


def _texto_progresso(progresso) -> str:
	if not isinstance(progresso, dict):
		return "Pensando…"
	detalhe = progresso.get("detail")
	if isinstance(detalhe, str) and detalhe.strip():
		return detalhe.strip()[:120]
	return ETAPAS.get(str(progresso.get("stage") or ""), "Pensando…")


def _eventos(
	resposta_axon,
	*,
	usuario: str,
	cfg: ConfigLLM,
	assistant: str,
	conversation_id: str | None,
	historico_local: bool = False,
	token_mcp: str | None = None,
):
	x_axon_final: dict = {}
	finish_reason = None
	erro_conexao = False
	partes: list[str] = []

	yield _sse({"tipo": "inicio", "conversation_id": conversation_id})
	try:
		for chunk in axon.iterar_chunks(resposta_axon):
			escolha = ((chunk.get("choices") or [{}])[0]) or {}
			delta = escolha.get("delta") or {}
			x_axon = chunk.get("x_axon") if isinstance(chunk.get("x_axon"), dict) else {}

			if delta.get("content"):
				partes.append(delta["content"])
				yield _sse({"tipo": "texto", "texto": delta["content"]})
			elif x_axon.get("progress") or delta.get("reasoning_content"):
				yield _sse({"tipo": "progresso", "texto": _texto_progresso(x_axon.get("progress"))})

			if escolha.get("finish_reason"):
				finish_reason = escolha["finish_reason"]
				x_axon_final = x_axon
	except GeneratorExit:
		# A página fechou no meio: o Axon segue cobrando, então registra o que se sabe.
		resposta_axon.close()
		_fechar_uso(
			usuario, assistant, conversation_id, x_axon_final, "Erro", "Stream interrompido pelo cliente."
		)
		return
	except requests.RequestException:
		erro_conexao = True
	finally:
		resposta_axon.close()
		# Qualquer saída do stream encerra o acesso do Axon ao MCP em nome da pessoa.
		_revogar(token_mcp)

	sucesso = finish_reason == "stop" and not erro_conexao
	citacoes = _citacoes(x_axon_final.get("citations"))
	if sucesso and historico_local and conversation_id:
		_gravar_mensagem(conversation_id, "assistant", "".join(partes), citacoes)
	detalhe_erro = None
	if not sucesso:
		erros = x_axon_final.get("errors") if isinstance(x_axon_final.get("errors"), list) else []
		detalhe_erro = "; ".join(str(e) for e in erros)[:500] or (
			"Conexão perdida" if erro_conexao else "Sem finish_reason"
		)

	_fechar_uso(
		usuario, assistant, conversation_id, x_axon_final, "Sucesso" if sucesso else "Erro", detalhe_erro
	)
	orcamento = situacao(usuario, cfg)
	yield _sse(
		{
			"tipo": "fim",
			"ok": sucesso,
			"conversation_id": conversation_id,
			"erro": None if sucesso else MENSAGEM_FALHA,
			"citacoes": citacoes,
			"bloqueado": orcamento["bloqueado"],
			"mensagem_orcamento": orcamento["mensagem"] if orcamento["bloqueado"] else None,
		}
	)


def _url_segura(valor) -> str | None:
	url = str(valor or "").strip()
	return url if url.lower().startswith(("https://", "http://")) else None


def _citacoes(bruto) -> list[dict]:
	"""Fontes da resposta, na ordem do Axon: a marca ``[n]`` do texto é a n-ésima.

	Só passa adiante o que a tela mostra, e o link só se for http(s) (vem do pack, mas vai
	parar num href).
	"""
	if not isinstance(bruto, list):
		return []
	citacoes = []
	for item in bruto:
		item = item if isinstance(item, dict) else {}
		pagina = item.get("page")
		citacoes.append(
			{
				"documento": str(item.get("document") or "Fonte")[:200],
				"secao": str(item.get("section") or "")[:200] or None,
				"pagina": pagina if isinstance(pagina, int) and not isinstance(pagina, bool) else None,
				"versao": str(item.get("version") or "")[:40] or None,
				"vigencia": str(item.get("status") or "")[:40] or None,
				"url": _url_segura(item.get("url")),
			}
		)
	return citacoes


def _fechar_uso(usuario, assistant, conversation_id, x_axon_final, status, erro) -> None:
	registrar_uso(
		provedor=PROVEDOR_AXON,
		funcionalidade=FUNCIONALIDADE,
		usuario=usuario,
		assistant=assistant,
		status=status,
		uso=interpretar_usage_axon(x_axon_final),
		request_id=x_axon_final.get("request_id"),
		conversation_id=conversation_id,
		erro=erro,
	)
	if conversation_id and frappe.db.exists(DOCTYPE_CONVERSA, conversation_id):
		frappe.db.set_value(DOCTYPE_CONVERSA, conversation_id, "ultima_atividade", now_datetime())
	# A requisição já foi confirmada antes do stream; este trecho roda depois e precisa do próprio commit.
	frappe.db.commit()  # nosemgrep
