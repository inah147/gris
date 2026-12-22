"""Push das notificações: cifra, VAPID, inscrições, envio, recibo e regras de canal.

Spec: docs/specs/central-de-notificacoes/spec.md — RF-08 a RF-10 (os testes citam os CA).
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from unittest.mock import MagicMock, patch

import frappe
import jwt
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from frappe.tests.utils import FrappeTestCase
from frappe.utils import now_datetime

from gris.api.notificacoes import push as api
from gris.utils import notificacoes as central
from gris.utils import push, whatsapp
from gris.utils.service_worker import ServiceWorkerPage

CONFIG_WHATSAPP = {"url_api": "http://evolution.falsa", "api_key": "chave", "nome_instancia": "instancia"}
USUARIO_A = "push-a@teste.gris"
USUARIO_B = "push-b@teste.gris"
NUMERO = "5511900000002"
ENDPOINT = "https://fcm.googleapis.com/fcm/send/aparelho-{}"


def _usuario(email: str) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Push",
				"user_type": "Website User",
				"send_welcome_email": 0,
			}
		).insert(ignore_permissions=True)
	return email


class AparelhoFalso:
	"""O lado do navegador: par de chaves P-256 e segredo ``auth``, para decifrar o que chega."""

	def __init__(self, sufixo: str = "1"):
		self.privada = ec.generate_private_key(ec.SECP256R1())
		self.publica = self.privada.public_key().public_bytes(
			serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
		)
		self.auth = os.urandom(16)
		self.endpoint = ENDPOINT.format(sufixo)

	@property
	def p256dh(self) -> str:
		return push.b64url(self.publica)

	@property
	def auth_b64(self) -> str:
		return push.b64url(self.auth)

	def decifrar(self, corpo: bytes) -> bytes:
		sal, tamanho_id = corpo[:16], corpo[20]
		as_publica = corpo[21 : 21 + tamanho_id]
		cifrado = corpo[21 + tamanho_id :]
		segredo = self.privada.exchange(
			ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_publica)
		)

		def mac(chave, dados):
			h = hmac.HMAC(chave, hashes.SHA256())
			h.update(dados)
			return h.finalize()

		ikm = mac(mac(self.auth, segredo), b"WebPush: info\x00" + self.publica + as_publica + b"\x01")
		prk = mac(sal, ikm)
		cek = mac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
		nonce = mac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
		claro = AESGCM(cek).decrypt(nonce, cifrado, None)
		assert claro.endswith(b"\x02")
		return claro[:-1]


class _Base(FrappeTestCase):
	def setUp(self):
		self._patch(frappe.db, "commit")
		self._patch(whatsapp, "_get_config", return_value=CONFIG_WHATSAPP)
		self._patch(whatsapp, "_logger")
		self.enqueue = self._patch(frappe, "enqueue")
		self.a = _usuario(USUARIO_A)
		self.b = _usuario(USUARIO_B)
		for usuario in (self.a, self.b):
			frappe.db.delete(central.DOCTYPE, {"usuario": usuario})
			push.apagar_inscricoes_de(usuario)
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_central", 1)
		self.config = self._ligar_push()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.local.flags.pop("commit", None)
		frappe.db.rollback()

	def _patch(self, alvo, nome, **kwargs):
		patcher = patch.object(alvo, nome, **kwargs)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _ligar_push(self, papeis=()):
		doc = frappe.get_single(central.SETTINGS_DOCTYPE)
		doc.habilitar_push = 1
		doc.vapid_subject = "mailto:administrativo@gris.org"
		doc.set("push_somente_papeis", [{"role": papel} for papel in papeis])
		doc.save(ignore_permissions=True)
		return push.configuracao()

	def _inscrever(self, usuario, aparelho: AparelhoFalso, **extra) -> str:
		frappe.set_user(usuario)
		try:
			return api.inscrever(
				endpoint=aparelho.endpoint,
				p256dh=aparelho.p256dh,
				auth=aparelho.auth_b64,
				dispositivo=extra.get("dispositivo", "Android · Chrome"),
				plataforma=extra.get("plataforma", "Android"),
			)["aparelho"]
		finally:
			frappe.set_user("Administrator")


# ─── Cifra e VAPID ────────────────────────────────────────────────────────────


class TestCifra(FrappeTestCase):
	def test_vetor_do_rfc_8291(self):
		# RFC 8291, Apêndice A: mesma chave efêmera e mesmo sal → mesmo corpo, byte a byte.
		efemera = ec.derive_private_key(
			int.from_bytes(push.de_b64url("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
			ec.SECP256R1(),
		)
		corpo = push.cifrar(
			b"When I grow up, I want to be a watermelon",
			"BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
			"BTBZMqHH6r4Tts7J_aSIgg",
			sal=push.de_b64url("DGv6ra1nlYgDCS1FRnbzlw"),
			efemera=efemera,
		)
		self.assertEqual(
			push.b64url(corpo),
			"DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmY"
			"WAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexS"
			"gSxsj_Qulcy4a-fN",
		)

	def test_ida_e_volta(self):
		aparelho = AparelhoFalso()
		carga = json.dumps({"titulo": "Olá, ção"}).encode()
		corpo = push.cifrar(carga, aparelho.p256dh, aparelho.auth_b64)
		self.assertEqual(aparelho.decifrar(corpo), carga)
		# Sal e chave efêmera novos a cada envio.
		self.assertNotEqual(corpo, push.cifrar(carga, aparelho.p256dh, aparelho.auth_b64))


class TestVapid(FrappeTestCase):
	def test_cabecalho_assinado_com_a_chave_do_gris(self):
		publica, privada = push.gerar_chaves_vapid()
		config = {"publica": publica, "privada": privada, "subject": "mailto:adm@gris.org"}
		cabecalho = push.cabecalho_vapid(
			"https://fcm.googleapis.com/fcm/send/abc", config, agora=1_800_000_000
		)
		token = cabecalho.split("t=")[1].split(",")[0]
		self.assertTrue(cabecalho.endswith(f"k={publica}"))
		chave = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.de_b64url(publica))
		claims = jwt.decode(
			token,
			chave,
			algorithms=["ES256"],
			audience="https://fcm.googleapis.com",
			options={"verify_exp": False},
		)
		self.assertEqual(claims["sub"], "mailto:adm@gris.org")
		# No máximo 24 h (RFC 8292).
		self.assertLessEqual(claims["exp"] - 1_800_000_000, 24 * 3600)


class TestServicosDePush(FrappeTestCase):
	def test_so_os_servicos_conhecidos(self):
		# CA-S: o servidor nunca faz POST para uma URL qualquer que o navegador mandar (SSRF).
		for valido in (
			"https://fcm.googleapis.com/fcm/send/x",
			"https://updates.push.services.mozilla.com/wpush/v2/x",
			"https://web.push.apple.com/QGx",
			"https://wns2-bl2p.notify.windows.com/w/?token=x",
		):
			self.assertTrue(push.endpoint_valido(valido), valido)
		for invalido in (
			"http://fcm.googleapis.com/fcm/send/x",
			"https://fcm.googleapis.com.evil.com/x",
			"https://evilfcm.googleapis.com.br/x",
			"https://fcm.googleapis.com:8443/x",
			"https://127.0.0.1/x",
			"https://dev.gris/api/method/logout",
			"",
			None,
		):
			self.assertFalse(push.endpoint_valido(invalido), invalido)


# ─── Configurações ────────────────────────────────────────────────────────────


class TestConfiguracoes(_Base):
	def test_ligar_gera_as_chaves_uma_vez_so(self):
		publica = self.config["publica"]
		self.assertEqual(len(push.de_b64url(publica)), 65)
		self.assertEqual(len(push.de_b64url(self.config["privada"])), 32)
		self._ligar_push()
		self.assertEqual(push.configuracao()["publica"], publica)

	def test_remetente_precisa_de_contato_real(self):
		doc = frappe.get_single(central.SETTINGS_DOCTYPE)
		for subject in ("adm@gris.org", "mailto:adm@localhost", "https://localhost"):
			doc.vapid_subject = subject
			with self.assertRaises(frappe.ValidationError, msg=subject):
				doc.save(ignore_permissions=True)

	def test_liberacao_gradual_por_papel(self):
		self.assertTrue(push.liberado_para(self.a))
		self._ligar_push(papeis=["System Manager"])
		self.assertFalse(push.liberado_para(self.a))
		self.assertTrue(push.liberado_para("Administrator"))
		self.assertFalse(push.liberado_para("Guest"))

	def test_desligado_nao_libera(self):
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_push", 0)
		self.assertFalse(push.liberado_para(self.a))

	def test_pagina_leva_chave_e_marca_da_pessoa_sem_o_email(self):
		from gris.api.notificacoes.central import _contexto_do_push

		de_a, de_b = _contexto_do_push(self.a), _contexto_do_push(self.b)
		self.assertTrue(de_a["liberado"])
		self.assertEqual(de_a["chave"], push.configuracao()["publica"])
		# A marca separa as pessoas no mesmo navegador (ressincroniza na troca) sem expor o e-mail.
		self.assertEqual(len(de_a["marca"]), 16)
		self.assertNotEqual(de_a["marca"], de_b["marca"])
		self.assertNotIn("teste.gris", de_a["marca"])
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_push", 0)
		self.assertEqual(_contexto_do_push(self.a), {"liberado": False, "chave": "", "marca": ""})


# ─── API dos aparelhos ────────────────────────────────────────────────────────


class TestApiDeAparelhos(_Base):
	def test_inscrever_grava_do_usuario_da_sessao(self):
		aparelho = AparelhoFalso()
		nome = self._inscrever(self.a, aparelho)
		doc = frappe.get_doc(push.INSCRICAO, nome)
		self.assertEqual(doc.usuario, self.a)
		self.assertEqual(doc.endpoint_hash, push.hash_do_endpoint(aparelho.endpoint))
		self.assertEqual(doc.get_password("auth"), aparelho.auth_b64)
		self.assertTrue(doc.ativa)
		self.assertTrue(doc.ultimo_contato_em)

	def test_visitante_nao_inscreve(self):
		aparelho = AparelhoFalso()
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.inscrever(endpoint=aparelho.endpoint, p256dh=aparelho.p256dh, auth=aparelho.auth_b64)

	def test_recusa_servico_desconhecido_e_chave_quebrada(self):
		aparelho = AparelhoFalso()
		frappe.set_user(self.a)
		with self.assertRaises(frappe.ValidationError):
			api.inscrever(endpoint="https://evil.example/x", p256dh=aparelho.p256dh, auth=aparelho.auth_b64)
		with self.assertRaises(frappe.ValidationError):
			api.inscrever(endpoint=aparelho.endpoint, p256dh="abc", auth=aparelho.auth_b64)

	def test_sem_liberacao_nao_inscreve(self):
		self._ligar_push(papeis=["System Manager"])
		with self.assertRaises(frappe.ValidationError):
			self._inscrever(self.a, AparelhoFalso())

	def test_mesmo_navegador_passa_para_quem_ativou(self):
		aparelho = AparelhoFalso()
		self._inscrever(self.a, aparelho)
		self._inscrever(self.b, aparelho)
		self.assertFalse(frappe.db.exists(push.INSCRICAO, {"usuario": self.a}))
		self.assertEqual(frappe.db.count(push.INSCRICAO, {"usuario": self.b}), 1)

	def test_teto_de_aparelhos(self):
		for i in range(push.APARELHOS_POR_PESSOA + 2):
			self._inscrever(self.a, AparelhoFalso(str(i)))
		self.assertEqual(frappe.db.count(push.INSCRICAO, {"usuario": self.a}), push.APARELHOS_POR_PESSOA)

	def test_ressincronizar(self):
		aparelho = AparelhoFalso()
		nome = self._inscrever(self.a, aparelho)
		frappe.db.set_value(push.INSCRICAO, nome, "ultimo_contato_em", now_datetime() - timedelta(days=20))
		frappe.set_user(self.a)
		self.assertTrue(api.ressincronizar(aparelho.endpoint)["existe"])
		self.assertGreater(
			frappe.db.get_value(push.INSCRICAO, nome, "ultimo_contato_em"),
			now_datetime() - timedelta(minutes=1),
		)
		self.assertFalse(api.ressincronizar(AparelhoFalso("outro").endpoint)["existe"])

	def test_ressincronizar_de_outra_pessoa_desliga_o_aparelho(self):
		# A não saiu do Gris neste navegador e B entrou: os avisos de A param de chegar aqui.
		aparelho = AparelhoFalso()
		nome = self._inscrever(self.a, aparelho)
		frappe.set_user(self.b)
		self.assertFalse(api.ressincronizar(aparelho.endpoint)["existe"])
		self.assertFalse(frappe.db.exists(push.INSCRICAO, nome))
		self.assertFalse(frappe.db.exists("__Auth", {"doctype": push.INSCRICAO, "name": nome}))

	def test_desinscrever_e_remover_so_os_proprios(self):
		do_a = self._inscrever(self.a, AparelhoFalso("a"))
		aparelho_b = AparelhoFalso("b")
		do_b = self._inscrever(self.b, aparelho_b)
		frappe.set_user(self.a)
		api.desinscrever(aparelho_b.endpoint)
		self.assertTrue(frappe.db.exists(push.INSCRICAO, do_b))
		with self.assertRaises(frappe.DoesNotExistError):
			api.remover_aparelho(do_b)
		api.remover_aparelho(do_a)
		self.assertFalse(frappe.db.exists(push.INSCRICAO, do_a))
		self.assertFalse(frappe.db.exists("__Auth", {"doctype": push.INSCRICAO, "name": do_a}))

	def test_meus_aparelhos_marca_este_e_nao_mostra_os_de_outros(self):
		este = AparelhoFalso("este")
		self._inscrever(self.a, este, dispositivo="iPhone · app na Tela de Início", plataforma="iOS")
		self._inscrever(self.a, AparelhoFalso("outro"), dispositivo="Windows · Edge", plataforma="Computador")
		self._inscrever(self.b, AparelhoFalso("b"))
		frappe.set_user(self.a)
		aparelhos = api.meus_aparelhos(endpoint_hash=push.hash_do_endpoint(este.endpoint))["aparelhos"]
		self.assertEqual(len(aparelhos), 2)
		self.assertEqual(
			[a["dispositivo"] for a in aparelhos if a["este"]], ["iPhone · app na Tela de Início"]
		)
		self.assertNotIn("endpoint", aparelhos[0])
		self.assertNotIn("endpoint_hash", aparelhos[0])

	def test_rotulo_do_aparelho_sem_marcacao(self):
		self._inscrever(self.a, AparelhoFalso(), dispositivo='<img src=x onerror="alert(1)">Android')
		rotulo = frappe.db.get_value(push.INSCRICAO, {"usuario": self.a}, "dispositivo")
		self.assertNotIn("<", rotulo)
		self.assertNotIn('"', rotulo)

	def test_estado(self):
		frappe.set_user(self.a)
		self.assertEqual(api.estado(), {"liberado": True, "chave": self.config["publica"]})

	def test_teste_exige_aparelho(self):
		frappe.set_user(self.a)
		with self.assertRaises(frappe.ValidationError):
			api.enviar_teste()
		frappe.set_user("Administrator")
		self._inscrever(self.a, AparelhoFalso())
		frappe.set_user(self.a)
		nome = api.enviar_teste()["notificacao"]
		self.assertEqual(frappe.db.get_value(central.DOCTYPE, nome, "usuario"), self.a)


# ─── Envio ────────────────────────────────────────────────────────────────────


def _resposta(status):
	return MagicMock(status_code=status)


class TestEntregar(_Base):
	def _notificacao(self, **kwargs) -> str:
		kwargs.setdefault("titulo", "Contribuição de dezembro")
		kwargs.setdefault("resumo", "O link para pagar já está disponível.")
		return central.notificar(self.a, kwargs.pop("tipo", "sistema.teste"), **kwargs).notificacao

	def test_aceito_grava_enviada_e_carga_minima(self):
		aparelho = AparelhoFalso()
		nome_aparelho = self._inscrever(self.a, aparelho)
		nome = self._notificacao(
			tipo="contribuicao.cobranca",
			link="/contribuicao/token-secreto",
			rotulo_acao="Pagar",
			whatsapp={"numero": NUMERO, "mensagem": "Oi"},
		)
		with patch("gris.utils.push.requests.post", return_value=_resposta(201)) as post:
			self.assertEqual(push.entregar(nome), "Enviada")
		(url,) = post.call_args.args
		cabecalhos = post.call_args.kwargs["headers"]
		self.assertEqual(url, aparelho.endpoint)
		self.assertEqual(cabecalhos["Content-Encoding"], "aes128gcm")
		self.assertEqual(cabecalhos["Urgency"], "high")
		self.assertTrue(cabecalhos["Authorization"].startswith("vapid t="))

		carga = json.loads(aparelho.decifrar(post.call_args.kwargs["data"]))
		# CA-09: o link real (com token) nunca vai no push; só o caminho de abrir.
		self.assertEqual(carga["url"], f"/notificacoes/abrir/{nome}")
		self.assertNotIn("token-secreto", json.dumps(carga))
		self.assertEqual(carga["titulo"], "Contribuição de dezembro")
		self.assertEqual(carga["acao"], "Pagar")
		self.assertEqual(carga["aparelho"], nome_aparelho)
		self.assertEqual(carga["recibo"], frappe.db.get_value(central.DOCTYPE, nome, "token_recebimento"))

		doc = frappe.db.get_value(central.DOCTYPE, nome, ["push_status", "push_enviado_em"], as_dict=True)
		self.assertEqual(doc.push_status, "Enviada")
		self.assertTrue(doc.push_enviado_em)
		self.assertEqual(frappe.db.get_value(push.INSCRICAO, nome_aparelho, "pushes_sem_recibo"), 1)

	def test_informativa_sai_com_urgencia_normal(self):
		self._inscrever(self.a, AparelhoFalso())
		nome = self._notificacao()
		with patch("gris.utils.push.requests.post", return_value=_resposta(201)) as post:
			push.entregar(nome)
		self.assertEqual(post.call_args.kwargs["headers"]["Urgency"], "normal")

	def test_410_apaga_o_aparelho(self):
		nome_aparelho = self._inscrever(self.a, AparelhoFalso())
		nome = self._notificacao()
		with patch("gris.utils.push.requests.post", return_value=_resposta(410)):
			self.assertEqual(push.entregar(nome), "Falhou")
		self.assertFalse(frappe.db.exists(push.INSCRICAO, nome_aparelho))
		self.assertFalse(frappe.db.exists("__Auth", {"doctype": push.INSCRICAO, "name": nome_aparelho}))

	def test_cinco_falhas_desativam(self):
		nome_aparelho = self._inscrever(self.a, AparelhoFalso())
		nome = self._notificacao()
		with patch("gris.utils.push.requests.post", return_value=_resposta(500)):
			for _ in range(push.FALHAS_PARA_DESATIVAR):
				push.entregar(nome)
		self.assertEqual(frappe.db.get_value(push.INSCRICAO, nome_aparelho, "ativa"), 0)

	def test_sem_aparelho(self):
		nome = self._notificacao()
		self.assertEqual(push.entregar(nome), "Sem aparelho")

	def test_whatsapp_de_reserva_quando_nenhum_aparelho_aceita(self):
		# CA-06.4: informativo sem push entregue cai no WhatsApp.
		self._inscrever(self.a, AparelhoFalso())
		nome = self._notificacao()
		reserva = {"numero": NUMERO, "mensagem": "Mudou o calendário", "contexto": {"assunto": "Teste"}}
		with patch("gris.utils.push.requests.post", return_value=_resposta(500)):
			push.entregar(nome, reserva)
		log = frappe.db.get_value(
			central.LOG_DOCTYPE, {"notificacao": nome}, ["status", "assunto"], as_dict=True
		)
		self.assertEqual(log.status, "Na fila")
		self.assertEqual(
			frappe.db.get_value(central.DOCTYPE, nome, "log_whatsapp"),
			frappe.db.get_value(central.LOG_DOCTYPE, {"notificacao": nome}, "name"),
		)

	def test_reserva_nao_sai_se_o_push_foi_aceito(self):
		self._inscrever(self.a, AparelhoFalso())
		nome = self._notificacao()
		with patch("gris.utils.push.requests.post", return_value=_resposta(201)):
			push.entregar(nome, {"numero": NUMERO, "mensagem": "Oi"})
		self.assertFalse(frappe.db.exists(central.LOG_DOCTYPE, {"notificacao": nome}))


# ─── notificar com push ───────────────────────────────────────────────────────


class TestNotificarComPush(_Base):
	def _jobs(self):
		return [c for c in self.enqueue.call_args_list if c.args and c.args[0] == "gris.utils.push.entregar"]

	def _whats(self):
		return {"numero": NUMERO, "mensagem": "Olá!", "contexto": {"assunto": "Teste"}}

	def test_informativa_com_aparelho_confiavel_vai_so_pelo_push(self):
		self._inscrever(self.a, AparelhoFalso())
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertIsNone(envio.log_whatsapp)
		(job,) = self._jobs()
		self.assertEqual(job.kwargs["notificacao"], envio.notificacao)
		self.assertEqual(job.kwargs["whatsapp_reserva"]["numero"], NUMERO)
		self.assertTrue(job.kwargs["enqueue_after_commit"])

	def test_essencial_vai_pelos_dois_sem_reserva(self):
		self._inscrever(self.a, AparelhoFalso())
		envio = central.notificar(
			self.a, "contribuicao.cobranca", titulo="Contribuição", whatsapp=self._whats()
		)
		self.assertTrue(envio.log_whatsapp)
		(job,) = self._jobs()
		self.assertIsNone(job.kwargs["whatsapp_reserva"])

	def test_aparelho_sem_recibo_nao_e_confiavel(self):
		# CA-09: o iPhone aceita push de inscrição morta; sem recibo, volta o WhatsApp.
		nome = self._inscrever(self.a, AparelhoFalso())
		frappe.db.set_value(push.INSCRICAO, nome, "pushes_sem_recibo", push.PUSHES_SEM_RECIBO_TOLERADOS)
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertTrue(envio.log_whatsapp)
		(job,) = self._jobs()
		self.assertIsNone(job.kwargs["whatsapp_reserva"])

	def test_aparelho_sem_contato_ha_um_mes_nao_e_confiavel(self):
		nome = self._inscrever(self.a, AparelhoFalso())
		frappe.db.set_value(push.INSCRICAO, nome, "ultimo_contato_em", now_datetime() - timedelta(days=31))
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertTrue(envio.log_whatsapp)

	def test_sem_aparelho_nao_enfileira(self):
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertTrue(envio.log_whatsapp)
		self.assertEqual(self._jobs(), [])

	def test_push_desligado_volta_ao_whatsapp(self):
		self._inscrever(self.a, AparelhoFalso())
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_push", 0)
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertTrue(envio.log_whatsapp)
		self.assertEqual(self._jobs(), [])

	def test_central_desligada_sempre_whatsapp(self):
		self._inscrever(self.a, AparelhoFalso())
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_central", 0)
		envio = central.notificar(self.a, "calendario.alteracao", titulo="Mudou", whatsapp=self._whats())
		self.assertIsNone(envio.notificacao)
		self.assertTrue(envio.log_whatsapp)

	def test_cada_notificacao_tem_token_proprio(self):
		um = central.notificar(self.a, "sistema.teste", titulo="Um").notificacao
		dois = central.notificar(self.a, "sistema.teste", titulo="Dois").notificacao
		tokens = frappe.get_all(
			central.DOCTYPE, filters={"name": ["in", [um, dois]]}, pluck="token_recebimento"
		)
		self.assertEqual(len(set(tokens)), 2)
		self.assertTrue(all(len(t) >= 30 for t in tokens))


# ─── Chamadas do service worker ───────────────────────────────────────────────


class TestServiceWorkerChama(_Base):
	def _enviada(self):
		nome_aparelho = self._inscrever(self.a, AparelhoFalso())
		nome = central.notificar(self.a, "sistema.teste", titulo="Oi").notificacao
		frappe.db.set_value(push.INSCRICAO, nome_aparelho, "pushes_sem_recibo", 2)
		token = frappe.db.get_value(central.DOCTYPE, nome, "token_recebimento")
		return nome, nome_aparelho, token

	def test_recibo(self):
		nome, nome_aparelho, token = self._enviada()
		frappe.set_user("Guest")
		self.assertTrue(api.recibo(t=token, i=nome_aparelho)["ok"])
		self.assertEqual(frappe.db.get_value(central.DOCTYPE, nome, "push_status"), "Recebida")
		self.assertEqual(frappe.db.get_value(push.INSCRICAO, nome_aparelho, "pushes_sem_recibo"), 0)
		self.assertTrue(frappe.local.flags.commit)

	def test_recibo_com_token_errado_ou_aparelho_de_outro(self):
		_nome, _nome_aparelho, token = self._enviada()
		do_b = self._inscrever(self.b, AparelhoFalso("b"))
		frappe.db.set_value(push.INSCRICAO, do_b, "pushes_sem_recibo", 2)
		frappe.set_user("Guest")
		self.assertFalse(api.recibo(t="x" * 32)["ok"])
		self.assertFalse(api.recibo(t="")["ok"])
		api.recibo(t=token, i=do_b)
		self.assertEqual(frappe.db.get_value(push.INSCRICAO, do_b, "pushes_sem_recibo"), 2)

	def test_marcar_como_lida_pelo_botao_do_aviso(self):
		nome, _aparelho, token = self._enviada()
		frappe.set_user("Guest")
		self.assertTrue(api.lida_pelo_aviso(t=token)["ok"])
		self.assertTrue(frappe.db.get_value(central.DOCTYPE, nome, "lida_em"))
		self.assertFalse(api.lida_pelo_aviso(t="curto")["ok"])

	def test_renovar_exige_o_segredo_da_inscricao_antiga(self):
		antigo = AparelhoFalso("antigo")
		nome = self._inscrever(self.a, antigo)
		novo = AparelhoFalso("novo")
		frappe.set_user("Guest")
		recusado = api.renovar(
			anterior=antigo.endpoint,
			auth_anterior=push.b64url(os.urandom(16)),
			endpoint=novo.endpoint,
			p256dh=novo.p256dh,
			auth=novo.auth_b64,
		)
		self.assertFalse(recusado["ok"])
		aceito = api.renovar(
			anterior=antigo.endpoint,
			auth_anterior=antigo.auth_b64,
			endpoint=novo.endpoint,
			p256dh=novo.p256dh,
			auth=novo.auth_b64,
		)
		self.assertTrue(aceito["ok"])
		frappe.set_user("Administrator")
		doc = frappe.get_doc(push.INSCRICAO, nome)
		self.assertEqual(doc.endpoint, novo.endpoint)
		self.assertEqual(doc.get_password("auth"), novo.auth_b64)
		self.assertEqual(doc.usuario, self.a)


# ─── Limpeza e service worker ─────────────────────────────────────────────────


class TestLimpezaDeAparelhos(_Base):
	def test_ocioso_e_desativado_saem(self):
		ocioso = self._inscrever(self.a, AparelhoFalso("ocioso"))
		desativado = self._inscrever(self.a, AparelhoFalso("desativado"))
		em_uso = self._inscrever(self.a, AparelhoFalso("em-uso"))
		frappe.db.set_value(push.INSCRICAO, ocioso, "ultimo_contato_em", now_datetime() - timedelta(days=61))
		frappe.db.set_value(push.INSCRICAO, desativado, "ativa", 0)
		push.limpar_inscricoes_ociosas()
		self.assertFalse(frappe.db.exists(push.INSCRICAO, ocioso))
		self.assertFalse(frappe.db.exists(push.INSCRICAO, desativado))
		self.assertTrue(frappe.db.exists(push.INSCRICAO, em_uso))

	def test_usuario_desativado_perde_os_aparelhos(self):
		self._inscrever(self.a, AparelhoFalso())
		usuario = frappe.get_doc("User", self.a)
		usuario.enabled = 0
		usuario.save(ignore_permissions=True)
		self.assertFalse(frappe.db.exists(push.INSCRICAO, {"usuario": self.a}))


class TestServiceWorkerNaRaiz(FrappeTestCase):
	def test_serve_sw_js_sem_cache(self):
		pagina = ServiceWorkerPage("sw.js")
		self.assertTrue(pagina.can_render())
		self.assertFalse(ServiceWorkerPage("assets/gris/js/service-worker.js").can_render())
		resposta = pagina.render()
		self.assertEqual(resposta.status_code, 200)
		self.assertIn("javascript", resposta.headers["Content-Type"])
		self.assertIn("no-cache", resposta.headers["Cache-Control"])
		corpo = resposta.get_data(as_text=True)
		self.assertIn('addEventListener("push"', corpo)
		# Página autenticada nunca vai para o cache do aparelho (LGPD).
		self.assertIn('pathname.startsWith("/assets/")', corpo)
