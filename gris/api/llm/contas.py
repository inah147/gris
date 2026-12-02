"""Contas e chaves pessoais no Axon para os usuários do Gris com o papel do assistente.

Cada pessoa tem uma chave delegada ``user:<servico>/<username>`` (``user:gris/ana``), emitida
pela chave do sistema ``svc:<servico>`` com o escopo ``keys``. A chave delegada só tem
``inference`` e só os grupos da chave do sistema; o próprio Axon separa as conversas por dono e
aplica o limite de requisições por pessoa. A conta ``<username>`` no Axon (escopo ``users``) é
criada à parte, com o mesmo nome.
"""

from __future__ import annotations

import re

import frappe

from .axon_admin import (
	adicionar_ao_grupo,
	ativar_usuario,
	criar_chave,
	criar_usuario,
	desativar_usuario,
	garantir_grupo,
	me,
	obter_usuario,
	revogar_chave,
	servico_da_chave,
)
from .config import PAPEL_PADRAO, ConfigLLM, obter_config
from .errors import LLMConfigurationError

DOCTYPE = "Conta Axon"
TAMANHO_MAXIMO_USERNAME = 48


def usuario_tem_acesso(usuario: str | None, cfg: ConfigLLM | None = None) -> bool:
	if not usuario or usuario == "Guest":
		return False
	cfg = cfg or obter_config()
	if not frappe.db.get_value("User", usuario, "enabled"):
		return False
	return cfg.axon_papel_usuarios in frappe.get_roles(usuario)


def username_base(email: str | None, usuario: str) -> str:
	"""Parte local do e-mail, limpa para ``[a-z0-9._-]`` e começando por letra ou número."""
	origem = (email or usuario or "").split("@")[0].lower()
	limpo = re.sub(r"[^a-z0-9._-]+", "-", origem)
	limpo = re.sub(r"^[^a-z0-9]+", "", limpo).strip("-.")
	return (limpo or "usuario")[:TAMANHO_MAXIMO_USERNAME]


def _candidatos(base: str):
	yield base
	for sufixo in range(2, 100):
		yield f"{base[: TAMANHO_MAXIMO_USERNAME - len(str(sufixo)) - 1]}-{sufixo}"


def _username_livre_no_gris(username: str, usuario: str) -> bool:
	dono = frappe.db.get_value(DOCTYPE, {"username_axon": username}, "usuario")
	return not dono or dono == usuario


def _criar_ou_reaproveitar_usuario_axon(cfg: ConfigLLM, usuario: str, email: str, nome: str) -> str:
	grupos = [cfg.axon_grupo] if cfg.axon_grupo else []
	for candidato in _candidatos(username_base(email, usuario)):
		if not _username_livre_no_gris(candidato, usuario):
			continue
		if criar_usuario(cfg, username=candidato, email=email, nome=nome, grupos=grupos) is not None:
			return candidato
		# 409: o nome já existe no Axon. Reaproveita se for a mesma pessoa (mesmo e-mail).
		existente = obter_usuario(cfg, candidato) or {}
		if (existente.get("email") or "").lower() == (email or "").lower():
			if not existente.get("active", True):
				ativar_usuario(cfg, candidato)
			for grupo in grupos:
				if grupo not in (existente.get("groups") or []):
					adicionar_ao_grupo(cfg, candidato, grupo)
			return candidato
	raise LLMConfigurationError(f"Não foi possível escolher um username livre no Axon para {usuario}.")


def garantir_conta(usuario: str, cfg: ConfigLLM | None = None) -> tuple[str, str]:
	"""Devolve ``(username_axon, chave)``, criando conta e chave no Axon se preciso."""
	cfg = cfg or obter_config()
	cfg.exigir_axon()
	if not usuario_tem_acesso(usuario, cfg):
		raise frappe.PermissionError("Você não tem acesso ao assistente.")

	conta = frappe.get_doc(DOCTYPE, usuario) if frappe.db.exists(DOCTYPE, usuario) else None
	if conta and conta.ativa and conta.key_id:
		chave = conta.get_password("api_key", raise_exception=False)
		if chave:
			return conta.username_axon, chave

	email, nome = frappe.db.get_value("User", usuario, ["email", "full_name"]) or (None, None)
	email = email or usuario
	nome = nome or email

	try:
		sessao = me(cfg)
		servico = servico_da_chave(sessao)
		if not servico:
			raise LLMConfigurationError(
				"A chave do Axon precisa ser de sistema (svc:…) e ter o escopo keys para emitir as chaves pessoais."
			)
		if cfg.axon_grupo:
			garantir_grupo(cfg, cfg.axon_grupo)
		if conta and conta.username_axon:
			username = conta.username_axon
			if not obter_usuario(cfg, username):
				username = _criar_ou_reaproveitar_usuario_axon(cfg, usuario, email, nome)
			else:
				ativar_usuario(cfg, username)
		else:
			username = _criar_ou_reaproveitar_usuario_axon(cfg, usuario, email, nome)

		# A chave delegada só pode receber grupos que a chave do sistema tem.
		grupos_da_chave = [
			grupo for grupo in [cfg.axon_grupo] if grupo and grupo in (sessao.get("groups") or [])
		]
		emitida = criar_chave(
			cfg,
			subject=f"user:{servico}/{username}",
			grupos=grupos_da_chave,
			rotulo=f"gris:{usuario}"[:120],
		)
	except Exception as exc:
		_registrar_erro(conta, usuario, str(exc))
		raise

	chave = emitida.get("key")
	if not chave:
		raise LLMConfigurationError("O Axon não devolveu a chave emitida.")

	conta = conta or frappe.new_doc(DOCTYPE)
	conta.update(
		{
			"usuario": usuario,
			"username_axon": username,
			"key_id": emitida.get("key_id"),
			"api_key": chave,
			"ativa": 1,
			"ultimo_erro": None,
		}
	)
	# Registro de sistema (só System Manager acessa o DocType); o acesso já foi conferido acima.
	conta.save(ignore_permissions=True)
	# A chave já existe no Axon: o vínculo precisa sobreviver mesmo se a requisição falhar depois.
	frappe.db.commit()  # nosemgrep
	return username, chave


def _registrar_erro(conta, usuario: str, mensagem: str) -> None:
	if conta:
		frappe.db.set_value(DOCTYPE, conta.name, "ultimo_erro", mensagem[:1000])
	frappe.log_error(title=f"Falha ao provisionar conta no Axon: {usuario}", message=mensagem)


def revogar_conta(usuario: str) -> None:
	"""Revoga a chave e desativa a conta no Axon. Idempotente."""
	if not frappe.db.exists(DOCTYPE, usuario):
		return
	cfg = obter_config()
	conta = frappe.get_doc(DOCTYPE, usuario)
	if conta.key_id:
		revogar_chave(cfg, conta.key_id)
	if conta.username_axon:
		desativar_usuario(cfg, conta.username_axon)
	conta.update({"ativa": 0, "key_id": None, "api_key": None, "ultimo_erro": None})
	conta.save(ignore_permissions=True)


def usuarios_com_papel(papel: str) -> list[str]:
	return frappe.get_all(
		"Has Role",
		filters={"role": papel, "parenttype": "User"},
		pluck="parent",
		distinct=True,
	)


def sincronizar_usuarios() -> dict:
	"""Job: cria contas para quem tem o papel e revoga quem perdeu o acesso."""
	cfg = obter_config()
	cfg.exigir_axon()
	ativos = set(frappe.get_all("User", filters={"enabled": 1}, pluck="name"))
	com_papel = [u for u in usuarios_com_papel(cfg.axon_papel_usuarios) if u in ativos and u != "Guest"]
	resultado = {"criadas": 0, "revogadas": 0, "erros": 0}

	for usuario in com_papel:
		ja_ativa = frappe.db.get_value(DOCTYPE, usuario, "ativa")
		if ja_ativa:
			continue
		try:
			garantir_conta(usuario, cfg)
			resultado["criadas"] += 1
		except Exception:
			resultado["erros"] += 1

	for usuario in frappe.get_all(DOCTYPE, filters={"ativa": 1}, pluck="usuario"):
		if usuario not in com_papel:
			try:
				revogar_conta(usuario)
				resultado["revogadas"] += 1
			except Exception:
				resultado["erros"] += 1
				frappe.log_error(title=f"Falha ao revogar conta no Axon: {usuario}")
	return resultado


def sincronizar_conta(usuario: str) -> None:
	"""Job: deixa a conta no Axon de acordo com o papel — cria se tem, revoga se perdeu.

	Não faz nada enquanto o provedor não for o Axon ou faltar URL/chave: a conta nasce
	no primeiro uso ou no botão "Sincronizar usuários".
	"""
	cfg = obter_config()
	if not (cfg.usa_axon and cfg.axon_base_url and cfg.axon_api_key):
		return
	ativa = frappe.db.get_value(DOCTYPE, usuario, "ativa")
	if usuario_tem_acesso(usuario, cfg):
		if not ativa:
			garantir_conta(usuario, cfg)
	elif ativa:
		revogar_conta(usuario)


def agendar_sincronizacao(usuarios) -> None:
	for usuario in {u for u in usuarios or [] if u and u != "Guest"}:
		frappe.enqueue(
			"gris.api.llm.contas.sincronizar_conta",
			queue="short",
			usuario=usuario,
			job_id=f"axon-conta::{usuario}",
			deduplicate=True,
			enqueue_after_commit=True,
		)


def papel_do_assistente() -> str:
	return frappe.db.get_single_value("Configuracoes LLM", "axon_papel_usuarios") or PAPEL_PADRAO


def ao_mudar_papeis(papeis, usuarios) -> None:
	"""Chamado pelo portal de acessos, que grava em Has Role sem passar pelo User.save()."""
	if papel_do_assistente() in set(papeis or []):
		agendar_sincronizacao(usuarios)


def ao_atualizar_usuario(doc, method=None) -> None:
	"""Hook de User: ganhou o papel → cria a conta; perdeu ou foi desativado → revoga."""
	papel = papel_do_assistente()
	tem_papel = bool(doc.enabled) and any(
		getattr(linha, "role", None) == papel for linha in (doc.get("roles") or [])
	)
	ativa = frappe.db.get_value(DOCTYPE, doc.name, "ativa")
	if tem_papel != bool(ativa):
		agendar_sincronizacao([doc.name])
