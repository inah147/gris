"""Central de notificações: despacho, API do sino/página, rota de abertura e limpeza.

Spec: docs/specs/central-de-notificacoes/spec.md — os testes citam os critérios de aceite (CA).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_months, now_datetime

from gris.api.notificacoes import central as api
from gris.utils import notificacoes as central
from gris.utils import notificacoes_usuarios as usuarios
from gris.utils import whatsapp
from gris.utils.whatsapp_errors import WhatsAppConfigurationError
from gris.www.notificacoes import abrir

CONFIG = {"url_api": "http://evolution.falsa", "api_key": "chave", "nome_instancia": "instancia"}
NUMERO = "5511900000001"
USUARIO_A = "central-a@teste.gris"
USUARIO_B = "central-b@teste.gris"


def _usuario(email: str, **campos) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": "Teste",
				"user_type": "Website User",
				"send_welcome_email": 0,
				**campos,
			}
		).insert(ignore_permissions=True)
	return email


class _Base(FrappeTestCase):
	def setUp(self):
		self._patch(frappe.db, "commit")
		self._patch(whatsapp, "_get_config", return_value=CONFIG)
		self._patch(whatsapp, "_logger")
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, {"habilitar_central": 1, "retencao_meses": 12})
		self.a = _usuario(USUARIO_A)
		self.b = _usuario(USUARIO_B)
		frappe.db.delete(central.DOCTYPE, {"usuario": ["in", [self.a, self.b]]})

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.form_dict.pop("name", None)
		frappe.local.flags.pop("redirect_location", None)
		frappe.local.flags.pop("commit", None)
		frappe.db.rollback()

	def _patch(self, alvo, nome, **kwargs):
		patcher = patch.object(alvo, nome, **kwargs)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _avisar(self, usuario, titulo="Aviso", tipo="sistema.teste", **kwargs) -> str:
		return central.notificar(usuario, tipo, titulo=titulo, **kwargs).notificacao

	def _envelhecer(self, name, **delta):
		frappe.db.set_value(
			central.DOCTYPE,
			name,
			"creation",
			now_datetime() - timedelta(**delta),
			update_modified=False,
		)


# ─── Link interno ─────────────────────────────────────────────────────────────


class TestLinkInterno(FrappeTestCase):
	def test_aceita_caminho_do_portal(self):
		self.assertEqual(central.link_interno("/contribuicao/abc"), "/contribuicao/abc")
		self.assertEqual(central.link_interno(" /acessos?x=1:2 "), "/acessos?x=1:2")
		self.assertIsNone(central.link_interno(""))
		self.assertIsNone(central.link_interno(None))

	def test_recusa_o_que_sairia_do_portal(self):
		# CA-S4: nada de redirecionamento aberto.
		for ruim in (
			"https://outro.site",
			"//outro.site/x",
			"/\\outro.site",
			"/\t/outro.site",
			"/\n/outro.site",
			"javascript:alert(1)",
			"/javascript:alert(1)",
			"contribuicao/abc",
		):
			with self.subTest(ruim=ruim), self.assertRaises(ValueError):
				central.link_interno(ruim)


# ─── Despacho ─────────────────────────────────────────────────────────────────


class TestNotificar(_Base):
	def _whats(self, **extra):
		return {"numero": NUMERO, "mensagem": "Olá!", "contexto": {"assunto": "Teste"}, **extra}

	def test_essencial_sem_whatsapp_e_recusado(self):
		# CA-06.2: o push pode estar desligado; essencial nunca sai só pela central/push.
		with self.assertRaises(ValueError):
			central.notificar(self.a, "contribuicao.cobranca", titulo="Contribuição")

	def test_mensagem_de_grupo_e_recusada(self):
		# CA-06.1: grupo nunca vira notificação.
		with self.assertRaises(ValueError):
			central.notificar(
				self.a,
				"calendario.alteracao",
				titulo="Calendário",
				whatsapp={"numero": "120363000000000001@g.us", "mensagem": "Oi"},
			)

	def test_tipo_desconhecido_e_recusado(self):
		with self.assertRaises(ValueError):
			central.notificar(self.a, "nao.existe", titulo="x")

	def test_registra_na_central_e_liga_ao_log(self):
		envio = central.notificar(
			self.a,
			"contribuicao.cobranca",
			titulo="Contribuição de dezembro",
			resumo="O link para pagar já está disponível.",
			link="/contribuicao/tok",
			rotulo_acao="Pagar",
			referencia=("Associado", "assoc-x"),
			whatsapp=self._whats(),
		)
		doc = frappe.get_doc(central.DOCTYPE, envio.notificacao)
		self.assertEqual(doc.usuario, self.a)
		self.assertEqual(doc.categoria, "Financeiro")
		self.assertEqual(doc.criticidade, "Essencial")
		self.assertEqual(doc.link, "/contribuicao/tok")
		self.assertEqual(doc.rotulo_acao, "Pagar")
		self.assertEqual((doc.referencia_doctype, doc.referencia_name), ("Associado", "assoc-x"))
		self.assertFalse(doc.lida_em)
		# CA-06.4: o Log de Mensagem aponta para a notificação, e ela para o Log.
		self.assertTrue(envio.log_whatsapp)
		self.assertEqual(doc.log_whatsapp, envio.log_whatsapp)
		log = frappe.db.get_value(
			central.LOG_DOCTYPE, envio.log_whatsapp, ["notificacao", "assunto", "status"], as_dict=True
		)
		self.assertEqual(log.notificacao, envio.notificacao)
		self.assertEqual(log.assunto, "Teste")
		self.assertEqual(log.status, "Na fila")

	def test_sem_usuario_sai_so_pelo_whatsapp(self):
		envio = central.notificar(None, "festas.convite", titulo="Seu convite", whatsapp=self._whats())
		self.assertIsNone(envio.notificacao)
		self.assertTrue(envio.log_whatsapp)

	def test_usuario_desativado_nao_ganha_notificacao(self):
		frappe.db.set_value("User", self.a, "enabled", 0)
		envio = central.notificar(
			self.a, "contribuicao.cobranca", titulo="Contribuição", whatsapp=self._whats()
		)
		self.assertIsNone(envio.notificacao)
		self.assertTrue(envio.log_whatsapp)

	def test_central_desligada_mantem_o_whatsapp(self):
		frappe.db.set_single_value(central.SETTINGS_DOCTYPE, "habilitar_central", 0)
		envio = central.notificar(
			self.a, "contribuicao.cobranca", titulo="Contribuição", whatsapp=self._whats()
		)
		self.assertIsNone(envio.notificacao)
		self.assertTrue(envio.log_whatsapp)

	def test_informativa_sem_aparelho_vai_pelo_whatsapp(self):
		# Decisão de 22/12: quem não tem push continua recebendo pelo WhatsApp.
		envio = central.notificar(
			self.a, "calendario.alteracao", titulo="Calendário mudou", whatsapp=self._whats()
		)
		self.assertTrue(envio.notificacao)
		self.assertTrue(envio.log_whatsapp)

	def test_informativa_com_aparelho_nao_vai_pelo_whatsapp(self):
		with patch.object(central, "tem_aparelho_confiavel", return_value=True):
			envio = central.notificar(
				self.a, "calendario.alteracao", titulo="Calendário mudou", whatsapp=self._whats()
			)
		self.assertTrue(envio.notificacao)
		self.assertIsNone(envio.log_whatsapp)

	def test_essencial_vai_pelo_whatsapp_mesmo_com_aparelho(self):
		with patch.object(central, "tem_aparelho_confiavel", return_value=True):
			envio = central.notificar(
				self.a, "contribuicao.cobranca", titulo="Contribuição", whatsapp=self._whats()
			)
		self.assertTrue(envio.log_whatsapp)

	def test_integracao_desligada_registra_e_mostra_nao_enviada(self):
		with patch.object(whatsapp, "_get_config", side_effect=WhatsAppConfigurationError("desligada")):
			envio = central.notificar(
				self.a, "contribuicao.cobranca", titulo="Contribuição", whatsapp=self._whats()
			)
		self.assertIsNone(envio.log_whatsapp)
		log = frappe.db.get_value(central.DOCTYPE, envio.notificacao, "log_whatsapp")
		self.assertTrue(log)
		self.assertEqual(frappe.db.get_value(central.LOG_DOCTYPE, log, "status"), "Falhou")
		frappe.set_user(self.a)
		item = api.listar()["itens"][0]
		self.assertEqual(item["canais"][0]["estado"], "não enviada")

	def test_textos_ficam_limpos_e_curtos(self):
		name = self._avisar(
			self.a,
			titulo="*Contribuição*   de _dezembro_ " + "x" * 100,
			resumo="Linha 1\n\nLinha 2",
			rotulo_acao="Sem link não tem botão",
		)
		doc = frappe.get_doc(central.DOCTYPE, name)
		self.assertTrue(doc.titulo.startswith("Contribuição de dezembro x"))
		self.assertLessEqual(len(doc.titulo), 80)
		self.assertTrue(doc.titulo.endswith("…"))
		self.assertEqual(doc.resumo, "Linha 1 Linha 2")
		self.assertFalse(doc.rotulo_acao)


# ─── API ──────────────────────────────────────────────────────────────────────


class TestApiCentral(_Base):
	def test_visitante_nao_le(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.listar()
		with self.assertRaises(frappe.PermissionError):
			api.marcar_todas_lidas()

	def test_cada_um_ve_so_as_suas(self):
		# CA-S1.
		self._avisar(self.a, titulo="Da A")
		self._avisar(self.b, titulo="Da B")
		frappe.set_user(self.a)
		resposta = api.listar()
		self.assertEqual([i["titulo"] for i in resposta["itens"]], ["Da A"])
		self.assertEqual(resposta["nao_lidas"], 1)
		self.assertEqual(api.contar_nao_lidas(), {"nao_lidas": 1})

	def test_nao_marca_nem_le_a_dos_outros(self):
		# CA-S2: a de outra pessoa responde como inexistente.
		da_b = self._avisar(self.b, titulo="Da B")
		frappe.set_user(self.a)
		with self.assertRaises(frappe.DoesNotExistError):
			api.marcar_lida(da_b)
		with self.assertRaises(frappe.DoesNotExistError):
			api.mensagem_whatsapp(da_b)
		self.assertFalse(frappe.db.get_value(central.DOCTYPE, da_b, "lida_em"))

	def test_marcar_lida_e_todas(self):
		um = self._avisar(self.a, titulo="1")
		self._avisar(self.a, titulo="2")
		da_b = self._avisar(self.b, titulo="Da B")
		frappe.set_user(self.a)
		self.assertEqual(api.marcar_lida(um)["nao_lidas"], 1)
		self.assertTrue(frappe.db.get_value(central.DOCTYPE, um, "lida_em"))
		api.marcar_todas_lidas()
		self.assertEqual(api.contar_nao_lidas()["nao_lidas"], 0)
		self.assertFalse(frappe.db.get_value(central.DOCTYPE, da_b, "lida_em"))

	def test_paginacao_por_cursor_sem_repetir(self):
		nomes = []
		for i in range(5):
			name = self._avisar(self.a, titulo=f"N{i}")
			self._envelhecer(name, minutes=10 * (5 - i))
			nomes.append(name)
		frappe.set_user(self.a)
		primeira = api.listar(limite=2)
		self.assertEqual([i["titulo"] for i in primeira["itens"]], ["N4", "N3"])
		self.assertTrue(primeira["tem_mais"])
		self.assertEqual(primeira["categorias"], ["Sistema"])
		segunda = api.listar(limite=2, antes_de=primeira["proximo"])
		self.assertEqual([i["titulo"] for i in segunda["itens"]], ["N2", "N1"])
		self.assertNotIn("categorias", segunda)
		terceira = api.listar(limite=2, antes_de=segunda["proximo"])
		self.assertEqual([i["titulo"] for i in terceira["itens"]], ["N0"])
		self.assertFalse(terceira["tem_mais"])
		self.assertIsNone(terceira["proximo"])

	def test_limite_tem_teto(self):
		frappe.set_user(self.a)
		with patch.object(frappe, "get_all", wraps=frappe.get_all) as get_all:
			api.listar(limite=5000)
		self.assertEqual(get_all.call_args_list[0].kwargs["limit_page_length"], api.LIMITE_MAXIMO + 1)

	def test_filtros(self):
		lida = self._avisar(self.a, titulo="Lida")
		self._avisar(self.a, titulo="Nova")
		self._avisar(self.a, tipo="calendario.alteracao", titulo="Calendário")
		frappe.db.set_value(central.DOCTYPE, lida, "lida_em", now_datetime())
		frappe.set_user(self.a)
		titulos = {i["titulo"] for i in api.listar(so_nao_lidas=1)["itens"]}
		self.assertEqual(titulos, {"Nova", "Calendário"})
		titulos = [i["titulo"] for i in api.listar(categoria="Calendário")["itens"]]
		self.assertEqual(titulos, ["Calendário"])

	def test_item_serializado(self):
		name = self._avisar(
			self.a,
			tipo="acessos.pedido_atualizado",
			titulo="Pedido de acesso concedido",
			link="/acessos",
			rotulo_acao="Meus acessos",
		)
		frappe.set_user(self.a)
		item = api.listar()["itens"][0]
		self.assertEqual(item["url"], f"/notificacoes/abrir/{name}")
		self.assertEqual(item["icone"], "key-round")
		self.assertEqual(item["classe"], "acessos")
		self.assertEqual(item["rotulo_acao"], "Meus acessos")
		self.assertEqual(item["canais_texto"], "Só aqui")
		self.assertFalse(item["lida"])
		# O link real nunca vai para o navegador na lista: só a rota de abertura.
		self.assertNotIn("link", item)

	def test_mensagem_do_whatsapp_so_para_o_dono(self):
		envio = central.notificar(
			self.a,
			"contribuicao.cobranca",
			titulo="Contribuição",
			whatsapp={"numero": NUMERO, "mensagem": "Texto *completo*"},
		)
		frappe.set_user(self.a)
		self.assertEqual(api.mensagem_whatsapp(envio.notificacao)["conteudo"], "Texto *completo*")
		item = api.listar()["itens"][0]
		self.assertTrue(item["tem_mensagem_whatsapp"])
		self.assertEqual(item["canais"][0]["rotulo"], "WhatsApp · na fila")

	def test_contexto_do_sino(self):
		self._avisar(self.a)
		frappe.set_user(self.a)
		contexto = frappe._dict()
		api.contexto_do_sino(contexto)
		self.assertTrue(contexto.central_notificacoes_ativa)
		self.assertEqual(contexto.notificacoes_nao_lidas, 1)
		frappe.set_user("Guest")
		contexto = frappe._dict()
		api.contexto_do_sino(contexto)
		self.assertFalse(contexto.central_notificacoes_ativa)


class TestIconesDasCategorias(FrappeTestCase):
	def test_todo_icone_do_servidor_existe_no_mapa_do_sino(self):
		"""O sino só usa no href os ícones do próprio mapa (CodeQL js/xss-through-dom)."""
		import os
		import re

		from gris.utils import notificacoes_tipos as tipos

		caminho = os.path.join(frappe.get_app_path("gris"), "public", "js", "notificacoes_sino.js")
		with open(caminho, encoding="utf-8") as arquivo:
			codigo = arquivo.read()
		bloco = re.search(r"const ICONES_DE_CATEGORIA = \{(.*?)\};", codigo, re.S).group(1)
		no_js = set(re.findall(r'"?([a-z0-9-]+)"?:\s*"([a-z0-9-]+)"', bloco))
		self.assertTrue(all(chave == valor for chave, valor in no_js))
		self.assertLessEqual(set(tipos.ICONE_DA_CATEGORIA.values()), {valor for _chave, valor in no_js})


class TestQuando(FrappeTestCase):
	AGORA = datetime(2026, 12, 22, 15, 0)  # segunda-feira

	def test_textos_relativos(self):
		casos = {
			self.AGORA - timedelta(seconds=20): "agora",
			self.AGORA - timedelta(minutes=5): "há 5 min",
			self.AGORA - timedelta(hours=2): "há 2 h",
			datetime(2026, 12, 21, 19, 40): "ontem, 19:40",
			datetime(2026, 12, 18, 9, 0): "sex., 18/12",
			datetime(2026, 11, 2, 9, 0): "02/11",
			datetime(2025, 12, 15, 9, 0): "15/12/2025",
		}
		for momento, esperado in casos.items():
			with self.subTest(esperado=esperado):
				self.assertEqual(api.quando(momento, self.AGORA), esperado)

	def test_grupos(self):
		self.assertEqual(api.grupo_do_dia(self.AGORA, self.AGORA), "Hoje")
		self.assertEqual(api.grupo_do_dia(datetime(2026, 12, 21, 23, 0), self.AGORA), "Ontem")
		self.assertEqual(api.grupo_do_dia(datetime(2026, 12, 17), self.AGORA), "Esta semana")
		self.assertEqual(api.grupo_do_dia(datetime(2026, 12, 1), self.AGORA), "Anteriores")


# ─── Rota /notificacoes/abrir/<name> ──────────────────────────────────────────


class TestAbrir(_Base):
	def _abrir(self, name):
		frappe.form_dict["name"] = name
		frappe.local.flags.redirect_location = None
		with self.assertRaises(frappe.Redirect) as pego:
			abrir.get_context(frappe._dict())
		self.assertEqual(pego.exception.http_status_code, 302)
		return frappe.local.flags.redirect_location

	def test_dono_vai_para_o_link_e_marca_lida(self):
		name = self._avisar(self.a, link="/acessos", rotulo_acao="Ver")
		frappe.set_user(self.a)
		self.assertEqual(self._abrir(name), "/acessos")
		self.assertTrue(frappe.db.get_value(central.DOCTYPE, name, "lida_em"))
		self.assertTrue(frappe.local.flags.commit)

	def test_sem_link_volta_para_a_central_com_destaque(self):
		name = self._avisar(self.a)
		frappe.set_user(self.a)
		self.assertEqual(self._abrir(name), f"/notificacoes?n={name}")

	def test_link_gravado_fora_do_portal_nunca_redireciona_para_fora(self):
		name = self._avisar(self.a, link="/acessos")
		frappe.db.set_value(central.DOCTYPE, name, "link", "//outro.site/phishing")
		frappe.set_user(self.a)
		self.assertEqual(self._abrir(name), f"/notificacoes?n={name}")

	def test_de_outra_pessoa_e_404(self):
		name = self._avisar(self.b, link="/acessos")
		frappe.set_user(self.a)
		frappe.form_dict["name"] = name
		with self.assertRaises(frappe.PageDoesNotExistError):
			abrir.get_context(frappe._dict())
		self.assertFalse(frappe.db.get_value(central.DOCTYPE, name, "lida_em"))

	def test_visitante_vai_para_o_login(self):
		frappe.set_user("Guest")
		self.assertEqual(self._abrir("abc123"), "/login?redirect-to=%2Fnotificacoes%2Fabrir%2Fabc123")


# ─── Resolvedores ─────────────────────────────────────────────────────────────


class TestUsuarioPorTelefone(_Base):
	TELEFONE = "+55 (11) 97531-0864"

	def test_dono_unico(self):
		frappe.db.set_value("User", self.a, "mobile_no", self.TELEFONE)
		self.assertEqual(usuarios.usuario_por_telefone("11975310864"), self.a)

	def test_telefone_de_duas_pessoas_nao_resolve(self):
		# Um número compartilhado não pode mostrar a mensagem de uma pessoa para outra.
		frappe.db.set_value("User", self.a, "mobile_no", self.TELEFONE)
		frappe.db.set_value("User", self.b, "mobile_no", "11 97531-0864")
		self.assertIsNone(usuarios.usuario_por_telefone(self.TELEFONE))

	def test_vazio(self):
		self.assertIsNone(usuarios.usuario_por_telefone(""))
		self.assertIsNone(usuarios.usuario_por_telefone(None))


# ─── Limpeza ──────────────────────────────────────────────────────────────────


class TestLimpeza(_Base):
	def test_retencao_apaga_so_as_velhas(self):
		velha = self._avisar(self.a, titulo="Velha")
		nova = self._avisar(self.a, titulo="Nova")
		frappe.db.set_value(
			central.DOCTYPE,
			velha,
			"creation",
			add_months(now_datetime(), -13),
			update_modified=False,
		)
		central.limpar_antigas()
		self.assertFalse(frappe.db.exists(central.DOCTYPE, velha))
		self.assertTrue(frappe.db.exists(central.DOCTYPE, nova))

	def test_documento_apagado_leva_as_notificacoes(self):
		dele = self._avisar(self.a, referencia=("Novo Associado", "NA-1"))
		outra = self._avisar(self.a, referencia=("Novo Associado", "NA-2"))
		central.apagar_notificacoes_de("Novo Associado", "NA-1")
		self.assertFalse(frappe.db.exists(central.DOCTYPE, dele))
		self.assertTrue(frappe.db.exists(central.DOCTYPE, outra))

	def test_usuario_apagado_leva_a_central(self):
		self._avisar(self.a)
		self._avisar(self.b)
		central.ao_apagar_usuario(frappe._dict(name=self.a))
		self.assertEqual(frappe.db.count(central.DOCTYPE, {"usuario": self.a}), 0)
		self.assertEqual(frappe.db.count(central.DOCTYPE, {"usuario": self.b}), 1)


# ─── Agrupamento ──────────────────────────────────────────────────────────────


AGRUPAR_CALENDARIO = {
	"titulo": "Mudanças no calendário",
	"resumo": "{n} atividades mudaram na última hora.",
	"link": "/calendario/atividades",
}


class TestAgrupar(_Base):
	"""CA-06.8: rajadas (lote do calendário) e lembretes repetidos viram uma notificação só."""

	AGRUPAR = AGRUPAR_CALENDARIO

	def _mudanca(self, titulo="Acampamento mudou", referencia=None, **agrupar):
		return self._avisar(
			self.a,
			titulo,
			tipo="calendario.alteracao",
			link="/calendario/atividades/atv-1",
			rotulo_acao="Ver atividade",
			referencia=referencia,
			agrupar={**self.AGRUPAR, **agrupar},
		)

	def test_rajada_na_janela_vira_uma_so(self):
		primeira = self._mudanca()
		self._envelhecer(primeira, minutes=30)
		segunda = self._mudanca("Reunião mudou")
		terceira = self._mudanca("Jornada mudou")

		self.assertEqual(primeira, segunda)
		self.assertEqual(primeira, terceira)
		self.assertEqual(frappe.db.count(central.DOCTYPE, {"usuario": self.a}), 1)
		doc = frappe.get_doc(central.DOCTYPE, primeira)
		self.assertEqual(doc.agrupadas, 3)
		self.assertEqual(doc.titulo, "Mudanças no calendário")
		self.assertEqual(doc.resumo, "3 atividades mudaram na última hora.")
		self.assertEqual(doc.link, "/calendario/atividades")
		# Sobe para o topo: o aviso juntado é o mais recente.
		self.assertGreater(doc.creation, now_datetime() - timedelta(minutes=1))

	def test_a_primeira_fica_como_veio(self):
		name = self._mudanca()
		doc = frappe.get_doc(central.DOCTYPE, name)
		self.assertEqual(doc.agrupadas, 1)
		self.assertEqual(doc.titulo, "Acampamento mudou")
		self.assertEqual(doc.link, "/calendario/atividades/atv-1")

	def test_fora_da_janela_nasce_outra(self):
		primeira = self._mudanca()
		self._envelhecer(primeira, hours=2)
		self.assertNotEqual(self._mudanca(), primeira)

	def test_lida_nao_recebe_mais_avisos(self):
		primeira = self._mudanca()
		frappe.db.set_value(central.DOCTYPE, primeira, "lida_em", now_datetime())
		self.assertNotEqual(self._mudanca(), primeira)

	def test_nao_junta_com_outra_pessoa_nem_outro_tipo(self):
		primeira = self._mudanca()
		outra_pessoa = self._avisar(self.b, "Mudou", tipo="calendario.alteracao", agrupar=self.AGRUPAR)
		outro_tipo = self._avisar(self.a, "Teste", agrupar=self.AGRUPAR)
		self.assertEqual(len({primeira, outra_pessoa, outro_tipo}), 3)

	def test_mesma_referencia_e_janela_propria(self):
		# Lembrete diário de aprovação: junta por projeto, numa janela de 60 dias.
		regra = {"mesma_referencia": True, "janela": timedelta(days=60)}
		projeto_1 = self._mudanca(referencia=("Projeto", "PRJ-1"), **regra)
		self._envelhecer(projeto_1, days=10)
		projeto_2 = self._mudanca(referencia=("Projeto", "PRJ-2"), **regra)
		de_novo_o_1 = self._mudanca(referencia=("Projeto", "PRJ-1"), **regra)

		self.assertNotEqual(projeto_1, projeto_2)
		self.assertEqual(projeto_1, de_novo_o_1)
		self.assertEqual(frappe.db.get_value(central.DOCTYPE, projeto_1, "agrupadas"), 2)


# ─── Mídia com texto de reserva ───────────────────────────────────────────────


class TestMidiaComReserva(_Base):
	"""CA-06.9: o convite em PDF; se a mídia der erro, sai o texto com o link, na mesma notificação."""

	def _convite(self, **extra):
		return central.notificar(
			self.a,
			"festas.convite",
			titulo="Convite de Ana",
			link="/convite/abc",
			whatsapp={
				"numero": NUMERO,
				"midia": {"tipo": "document", "url_ou_base64": "UERG", "caption": "Seu convite"},
				"texto_de_reserva": "Veja seu convite em /convite/abc",
				**extra,
			},
		)

	def test_midia_recusada_vai_o_texto(self):
		with patch.object(whatsapp, "enviar_midia", side_effect=RuntimeError("arquivo grande")) as midia:
			envio = self._convite()
		midia.assert_called_once()
		self.assertEqual(midia.call_args.args[:3], (NUMERO, "document", "UERG"))
		self.assertEqual(envio.falha_da_midia, "arquivo grande")
		self.assertTrue(envio.log_whatsapp)
		self.assertEqual(
			frappe.db.get_value(central.LOG_DOCTYPE, envio.log_whatsapp, "notificacao"), envio.notificacao
		)
		self.assertEqual(frappe.db.count(central.DOCTYPE, {"usuario": self.a}), 1)

	def test_midia_que_saiu_nao_tem_falha(self):
		with (
			patch.object(whatsapp, "enviar_midia", return_value="log-x"),
			patch.object(whatsapp, "enviar_texto") as texto,
		):
			envio = self._convite()
		texto.assert_not_called()
		self.assertIsNone(envio.falha_da_midia)

	def test_numero_sem_whatsapp_nao_tenta_o_texto(self):
		from gris.utils.whatsapp_errors import WhatsAppNumberNotFoundError

		with (
			patch.object(whatsapp, "enviar_midia", side_effect=WhatsAppNumberNotFoundError("não existe")),
			patch.object(whatsapp, "enviar_texto") as texto,
		):
			with self.assertRaises(WhatsAppNumberNotFoundError):
				self._convite()
		texto.assert_not_called()

	def test_sem_texto_de_reserva_o_erro_sobe(self):
		with patch.object(whatsapp, "enviar_midia", side_effect=RuntimeError("falhou")):
			with self.assertRaises(RuntimeError):
				self._convite(texto_de_reserva="")


# ─── Ajudantes e resolvedores ─────────────────────────────────────────────────


class TestAjudantes(_Base):
	def test_caminho_tira_o_dominio(self):
		self.assertEqual(central.caminho("https://gris.org/contribuicao/abc?t=1"), "/contribuicao/abc?t=1")
		self.assertEqual(central.caminho("https://gris.org"), "/")
		self.assertEqual(central.caminho("/acessos"), "/acessos")
		self.assertIsNone(central.caminho(""))
		self.assertIsNone(central.caminho(None))

	def test_primeiro_nome(self):
		self.assertEqual(central.primeiro_nome("Maria da Silva"), "Maria")
		self.assertEqual(central.primeiro_nome("  Ana "), "Ana")
		self.assertEqual(central.primeiro_nome(None), "")

	def test_usuario_do_contato(self):
		self.assertEqual(usuarios.usuario_do_contato("CENTRAL-A@teste.gris", None), self.a)
		frappe.db.set_value("User", self.b, "mobile_no", "+55 11 97531-0864")
		self.assertEqual(usuarios.usuario_do_contato("", "(11) 97531-0864"), self.b)
		self.assertIsNone(usuarios.usuario_do_contato("ninguem@teste.gris", "11900000000"))
		self.assertIsNone(usuarios.usuario_do_contato(None, None))

	def test_usuario_desativado_nao_recebe(self):
		frappe.db.set_value("User", self.a, "enabled", 0)
		self.assertIsNone(usuarios.usuario_do_contato(self.a, None))


# ─── Avisos dos módulos ───────────────────────────────────────────────────────


class TestAvisosDosModulos(_Base):
	"""Título, resumo e link de cada módulo: sem valores e só com o primeiro nome (tela bloqueada)."""

	def test_cobranca_da_contribuicao(self):
		from gris.api.financeiro import cobranca_contribuicao as cobranca

		aviso = cobranca._aviso(cobranca.MENSAGEM_VENCIMENTO, "Pedro Henrique Souza")
		self.assertEqual(aviso["tipo"], "contribuicao.cobranca")
		self.assertIn("Pedro", aviso["resumo"])
		self.assertNotIn("Souza", aviso["resumo"])
		self.assertNotIn("R$", aviso["titulo"] + aviso["resumo"])
		self.assertEqual(aviso["rotulo_acao"], "Pagar")

		confirmacao = cobranca._aviso(cobranca.MENSAGEM_CONFIRMACAO, "Pedro Souza")
		self.assertEqual(confirmacao["tipo"], "contribuicao.confirmacao")
		self.assertEqual(central.tipos.tipo("contribuicao.confirmacao").criticidade, "Informativa")

	def test_vencimento_do_registro(self):
		from gris.api import associados_vencimento_notificacoes as vencimento

		associado = frappe._dict(nome_completo="Lia Duarte Costa")
		ao_responsavel = vencimento.aviso_do_associado(
			associado, frappe._dict(tipo=vencimento.DESTINATARIO_RESPONSAVEL), 7
		)
		self.assertEqual(ao_responsavel["titulo"], "Registro escoteiro vence em 7 dias")
		self.assertIn("Lia", ao_responsavel["resumo"])
		self.assertNotIn("Costa", ao_responsavel["resumo"])
		self.assertEqual(ao_responsavel["link"], "/responsavel/beneficiarios")

		ao_associado = vencimento.aviso_do_associado(associado, frappe._dict(tipo="Associado"), -3)
		self.assertEqual(ao_associado["titulo"], "Registro escoteiro está vencido")
		self.assertEqual(ao_associado["link"], "/meu_painel/minha_ficha")

	def test_convite_de_avaliacao_da_festa_entra_na_central_sem_telefone(self):
		from gris.api.festas import avaliacao

		saiu = avaliacao._avisar_avaliador(
			self.a,
			"Festa Junina",
			"https://gris.org/festas/avaliacao_individual?token=tok-1",
			"",
			"",
			nome="Ana Prado",
			lembrete=False,
		)
		self.assertFalse(saiu)
		doc = frappe.get_last_doc(central.DOCTYPE, filters={"usuario": self.a})
		self.assertEqual(doc.tipo, "festas.avaliacao")
		self.assertEqual(doc.titulo, "Avalie a festa Festa Junina")
		self.assertEqual(doc.link, "/festas/avaliacao_individual?token=tok-1")
		self.assertFalse(doc.log_whatsapp)

	def test_convite_de_avaliacao_da_festa_com_telefone(self):
		from gris.api.festas import avaliacao

		saiu = avaliacao._avisar_avaliador(
			None, "Festa Junina", "https://gris.org/x?token=t", NUMERO, "Oi!", nome="Ana", lembrete=True
		)
		self.assertTrue(saiu)
		self.assertTrue(frappe.db.exists(central.LOG_DOCTYPE, {"assunto": "Avaliação da festa Festa Junina"}))


# ─── Importação do histórico ──────────────────────────────────────────────────


class TestBackfillDoLog(_Base):
	"""RF-07: só o histórico pessoal com assunto conhecido e dono único; nasce lido."""

	TELEFONE = "5511975310864"

	def setUp(self):
		super().setUp()
		frappe.db.set_value("User", self.a, "mobile_no", "+55 11 97531-0864")

	def _log(self, assunto, numero=TELEFONE, status="Enviada", tipo="Responsável", **extra):
		doc = frappe.get_doc(
			{
				"doctype": central.LOG_DOCTYPE,
				"status": status,
				"assunto": assunto,
				"destinatario_tipo": tipo,
				"destinatario_numero": numero,
				"conteudo": "Olá!",
				"enviada_em": "2026-10-01 10:00:00",
				**extra,
			}
		).insert(ignore_permissions=True, ignore_links=True)
		return doc.name

	def _importar(self):
		from gris.patches import notificacoes_backfill_log as backfill

		# Só as linhas deste teste: o banco de desenvolvimento tem histórico de verdade.
		return backfill.importar(desde=str(now_datetime() - timedelta(minutes=5)))

	def test_mapeamento(self):
		from gris.patches.notificacoes_backfill_log import mapear

		self.assertEqual(mapear("Cobrança de contribuição mensal")[0], "contribuicao.cobranca")
		self.assertEqual(
			mapear("Vencimento do registro: 7 dias antes (envio manual)")[0], "registro.vencimento"
		)
		self.assertIsNone(mapear("Vencimento do registro: resumo do mês"))
		self.assertEqual(mapear("Lembrete de ficha médica"), ("recepcao.pendencia", "Pendência no cadastro"))
		self.assertEqual(mapear("Lembrete de visita")[0], "recepcao.lembrete_visita")
		self.assertEqual(mapear("Convite da festa Junina")[0], "festas.convite")
		self.assertEqual(
			mapear("Portal de acessos: PED-1", "Aprovador de acesso")[0], "acessos.aprovacao_pendente"
		)
		self.assertIsNone(mapear("Portal de acessos: PED-1", "Grupo de tecnologia"))
		self.assertIsNone(mapear("Nova manifestação de interesse"))
		self.assertIsNone(mapear(None))
		# Todo tipo do mapeamento existe no registro.
		from gris.patches.notificacoes_backfill_log import ASSUNTOS, DESTINO_DOS_ACESSOS, PREFIXOS

		alvos = [*ASSUNTOS.values(), *DESTINO_DOS_ACESSOS.values(), *(a for _p, a in PREFIXOS if a)]
		for tipo, _titulo in alvos:
			central.tipos.tipo(tipo)

	def test_importa_lida_com_a_data_da_mensagem(self):
		log = self._log("Visita agendada")
		self._importar()

		name = frappe.db.get_value(central.LOG_DOCTYPE, log, "notificacao")
		self.assertTrue(name)
		doc = frappe.get_doc(central.DOCTYPE, name)
		self.assertEqual(doc.usuario, self.a)
		self.assertEqual(doc.tipo, "recepcao.visita_agendada")
		self.assertTrue(doc.importada)
		self.assertTrue(doc.lida_em)
		self.assertFalse(doc.link)
		self.assertEqual(doc.log_whatsapp, log)
		self.assertEqual(str(doc.creation), "2026-10-01 10:00:00")
		self.assertEqual(central.contar_nao_lidas(self.a), 0)

	def test_fica_de_fora_o_que_nao_tem_dono_unico_ou_assunto(self):
		frappe.db.set_value("User", self.b, "mobile_no", "11 97531-0864")
		compartilhado = self._log("Visita agendada")
		sem_assunto = self._log("", numero="5511900000099")
		grupo = self._log("Alteração no calendário", numero="120363000000000001@g.us")
		falhou = self._log("Visita agendada", status="Falhou")

		self._importar()

		for log in (compartilhado, sem_assunto, grupo, falhou):
			self.assertFalse(frappe.db.get_value(central.LOG_DOCTYPE, log, "notificacao"), log)

	def test_associado_desempata_pelo_login(self):
		with patch(
			"gris.patches.notificacoes_backfill_log.usuario_do_associado", return_value=self.b
		) as do_associado:
			log = self._log(
				"Vencimento do registro: no dia",
				numero="5511900000077",
				tipo="Associado",
				associado="ASSOC-1",
			)
			self._importar()
		do_associado.assert_called_with("ASSOC-1")
		name = frappe.db.get_value(central.LOG_DOCTYPE, log, "notificacao")
		self.assertEqual(frappe.db.get_value(central.DOCTYPE, name, "usuario"), self.b)

	def test_idempotente(self):
		self._log("Registro criado")
		primeira = self._importar()
		segunda = self._importar()
		self.assertEqual(primeira["importadas"], 1)
		self.assertEqual(segunda["importadas"], 0)
		self.assertEqual(frappe.db.count(central.DOCTYPE, {"usuario": self.a}), 1)
