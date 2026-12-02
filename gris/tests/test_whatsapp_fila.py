"""Fila de envio do WhatsApp: entrada, ritmo, disjuntores, novas tentativas e agrupamento.

Em 01/12/2026 a fila antiga (um envio a cada 4-6 s) mandou 101 mensagens em nove minutos para
80 números frios, e o WhatsApp desvinculou o aparelho. Os testes daqui cobrem o que impede
isso de novo: tetos por hora e por dia, contato frio contando à parte, intervalo maior para
quem nunca falou com o GRIS e as pausas automáticas.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from gris.utils import whatsapp, whatsapp_fila
from gris.utils.whatsapp_errors import (
	WhatsAppConfigurationError,
	WhatsAppDesconectadoError,
	WhatsAppNumberNotFoundError,
	WhatsAppRequestError,
)

CONFIG = {"url_api": "http://evolution.falsa", "api_key": "chave", "nome_instancia": "instancia"}
AGORA = datetime(2026, 12, 2, 10, 0, 0)
FRIO = "5511900000001"
CONHECIDO = "5511900000002"
GRUPO = "120363000000000001@g.us"


class _FilaBase(FrappeTestCase):
	def setUp(self):
		# O drenador e o transporte comitam; no teste isso gravaria tudo de vez.
		self._patch(frappe.db, "commit")
		self._patch(whatsapp, "_get_config", return_value=CONFIG)
		self._patch(whatsapp_fila, "_get_config", return_value=CONFIG)
		self._patch(whatsapp, "_logger")
		self._patch(whatsapp, "_registrar_erro")
		self.post = self._patch(
			whatsapp, "_post", return_value={"key": {"id": "EVO-1", "remoteJid": "1@s.whatsapp.net"}}
		)
		self.estado = self._patch(whatsapp_fila, "estado_da_conexao", return_value="open")
		# `_explicar_falha` consulta a conexão quando a Evolution responde com erro HTTP.
		self._patch(whatsapp, "estado_da_conexao", return_value="open")
		self.sleep = self._patch(whatsapp_fila.time, "sleep")
		frappe.db.delete("Log de Mensagem")
		frappe.db.set_single_value(
			"Configuracoes WhatsApp",
			{
				"habilitar_integracao": 1,
				"ultimo_envio_em": None,
				"pausado_ate": None,
				"aquecimento_ate": None,
				"desconectado_desde": None,
				"sorteio_intervalo": 0,
				"envios_desde_pausa": 0,
			},
		)

	def tearDown(self):
		frappe.db.rollback()

	def _patch(self, alvo, nome, **kwargs):
		patcher = patch.object(alvo, nome, **kwargs)
		self.addCleanup(patcher.stop)
		return patcher.start()

	def _na_fila(self, numero=FRIO, mensagem="Oi", **fila) -> str:
		fila.setdefault("nao_antes_de", AGORA - timedelta(minutes=1))
		fila.setdefault("expira_em", AGORA + timedelta(days=3))
		return whatsapp.enviar_texto(numero, mensagem, **fila)

	def _enviada(self, numero, *, quando, entrega="Entregue", frio=0, id_mensagem=None):
		doc = frappe.get_doc(
			{
				"doctype": "Log de Mensagem",
				"status": "Enviada",
				"enviada_em": quando,
				"destinatario_numero": numero,
				"destino": numero,
				"conteudo": "Antiga",
				"entrega": entrega,
				"tentativas": 1,
				"contato_frio": frio,
				"id_mensagem": id_mensagem or frappe.generate_hash(length=10),
			}
		).insert(ignore_permissions=True)
		return doc.name

	def _linha(self, name):
		return frappe.db.get_value(
			"Log de Mensagem",
			name,
			[
				"name",
				"status",
				"tentativas",
				"payload",
				"nao_antes_de",
				"erro",
				"id_mensagem",
				"contato_frio",
			],
			as_dict=True,
		)

	def _candidata(self, name):
		return frappe.get_all(
			"Log de Mensagem",
			filters={"name": name},
			fields=[
				"name",
				"tipo_envio",
				"destino",
				"destinatario_numero",
				"payload",
				"tentativas",
				"chave_agrupamento",
				"retorno",
				"referencia_name",
			],
		)[0]


class TestEntradaNaFila(_FilaBase):
	def test_mensagem_entra_na_fila_e_nao_sai_na_hora(self):
		name = whatsapp.enviar_texto("(11) 90000-0001", "Oi", contexto={"assunto": "Teste"})

		linha = frappe.get_doc("Log de Mensagem", name)
		self.assertEqual(linha.status, "Na fila")
		self.assertEqual(linha.destino, FRIO)
		self.assertEqual(linha.tipo_envio, "Texto")
		self.assertEqual(json.loads(linha.payload)["mensagem"], "Oi")
		self.post.assert_not_called()

	def test_prazo_padrao_e_de_72_horas(self):
		name = whatsapp.enviar_texto(FRIO, "Oi")

		linha = frappe.get_doc("Log de Mensagem", name)
		prazo = frappe.utils.get_datetime(linha.expira_em) - frappe.utils.get_datetime(linha.nao_antes_de)
		self.assertEqual(prazo, timedelta(hours=72))

	def test_integracao_desligada_nao_enfileira(self):
		"""Se entrasse, tudo sairia de uma vez quando alguém ligasse a integração."""
		whatsapp._get_config.side_effect = WhatsAppConfigurationError("Integração desabilitada.")

		self.assertIsNone(whatsapp.enviar_texto(FRIO, "Oi"))
		with self.assertRaises(WhatsAppConfigurationError):
			whatsapp.enviar_texto(FRIO, "Oi", enqueue=False)

		status = frappe.get_all("Log de Mensagem", pluck="status")
		self.assertEqual(status, ["Falhou", "Falhou"])

	def test_retorno_desconhecido_e_recusado(self):
		with self.assertRaises(ValueError):
			whatsapp.enviar_texto(FRIO, "Oi", retorno="qualquer.coisa")


class TestRitmo(_FilaBase):
	def test_campos_vazios_usam_o_padrao(self):
		ritmo = whatsapp_fila.ritmo_configurado({}, AGORA.date())

		self.assertEqual((ritmo.teto_hora, ritmo.teto_frios_hora), (40, 15))
		self.assertEqual((ritmo.teto_dia, ritmo.teto_frios_dia), (150, 50))
		self.assertEqual(ritmo.frio, (60.0, 150.0))
		self.assertFalse(ritmo.aquecendo)

	def test_aquecimento_corta_tetos_e_dobra_intervalos(self):
		ritmo = whatsapp_fila.ritmo_configurado({"aquecimento_ate": "2026-12-05"}, AGORA.date())

		self.assertTrue(ritmo.aquecendo)
		self.assertEqual((ritmo.teto_hora, ritmo.teto_frios_hora), (16, 6))
		self.assertEqual((ritmo.teto_dia, ritmo.teto_frios_dia), (60, 20))
		self.assertEqual(ritmo.frio, (120.0, 300.0))

	def test_intervalo_de_contato_frio_e_maior(self):
		frappe.db.set_single_value("Configuracoes WhatsApp", "ultimo_envio_em", AGORA)
		config = {"sorteio_intervalo": 0.5}
		ritmo = whatsapp_fila.ritmo_configurado({}, AGORA.date())

		frio = whatsapp_fila.liberado_em(config, ritmo, True, AGORA)
		conhecido = whatsapp_fila.liberado_em(config, ritmo, False, AGORA)

		self.assertEqual(frio, AGORA + timedelta(seconds=105))
		self.assertEqual(conhecido, AGORA + timedelta(seconds=30))

	def test_pausa_longa_depois_de_tantas_mensagens(self):
		frappe.db.set_single_value("Configuracoes WhatsApp", "ultimo_envio_em", AGORA)
		config = {"sorteio_intervalo": 0, "envios_desde_pausa": 15}
		ritmo = whatsapp_fila.ritmo_configurado({}, AGORA.date())

		self.assertEqual(whatsapp_fila.liberado_em(config, ritmo, False, AGORA), AGORA + timedelta(minutes=5))


class TestContatoFrio(_FilaBase):
	def test_quem_leu_nos_ultimos_120_dias_e_conhecido(self):
		self._enviada(CONHECIDO, quando=AGORA - timedelta(days=30), entrega="Lida")
		self._enviada(FRIO, quando=AGORA - timedelta(days=30), entrega="Entregue")

		conhecidos = whatsapp_fila.contatos_conhecidos([CONHECIDO, FRIO], AGORA)

		self.assertEqual(conhecidos, {CONHECIDO})

	def test_conversa_das_ultimas_horas_nao_e_contato_novo(self):
		"""O PDF que vem depois do texto da compra não conta de novo como contato frio."""
		self._enviada(FRIO, quando=AGORA - timedelta(hours=1), entrega="Aguardando confirmação")

		self.assertEqual(whatsapp_fila.contatos_conhecidos([FRIO], AGORA), {FRIO})

	def test_grupo_nunca_e_frio(self):
		linha = frappe._dict(tipo_envio="Grupo", destino=GRUPO)

		self.assertFalse(whatsapp_fila.e_contato_frio(linha, set()))


class TestTetos(_FilaBase):
	def test_teto_de_frios_por_hora_deixa_passar_o_conhecido(self):
		ritmo = whatsapp_fila.ritmo_configurado({"teto_frios_por_hora": 2}, AGORA.date())
		for indice in range(2):
			self._enviada(f"55119000001{indice}", quando=AGORA - timedelta(minutes=10), frio=1)
		self._enviada(CONHECIDO, quando=AGORA - timedelta(days=2), entrega="Lida")
		self._na_fila(FRIO)
		conhecido = self._na_fila(CONHECIDO)

		linha, frio = whatsapp_fila.proxima_linha(ritmo, AGORA)

		self.assertEqual(linha.name, conhecido)
		self.assertFalse(frio)

	def test_novo_frio_esbarra_no_teto_mas_o_mesmo_numero_passa(self):
		ritmo = whatsapp_fila.ritmo_configurado({"teto_frios_por_hora": 1}, AGORA.date())
		self._enviada(FRIO, quando=AGORA - timedelta(hours=7), frio=1)
		# Fora da janela de 6 h da conversa, mas o número já está entre os frios do dia.
		with patch.object(whatsapp_fila, "contatos_conhecidos", return_value=set()):
			self._na_fila("5511900000099")
			mesmo = self._na_fila(FRIO)
			with patch.object(
				whatsapp_fila,
				"uso_do_ritmo",
				return_value={"hora": 1, "dia": 1, "frios_hora": {FRIO}, "frios_dia": {FRIO}},
			):
				linha, frio = whatsapp_fila.proxima_linha(ritmo, AGORA)

		self.assertEqual(linha.name, mesmo)
		self.assertTrue(frio)

	def test_teto_por_hora_para_a_rodada(self):
		ritmo = whatsapp_fila.ritmo_configurado({"teto_por_hora": 3}, AGORA.date())
		for indice in range(3):
			self._enviada(
				GRUPO, quando=AGORA - timedelta(minutes=indice + 1), entrega="Não rastreável (grupo)"
			)
		self._na_fila(GRUPO)

		with self.assertRaises(whatsapp_fila._Parar) as ctx:
			whatsapp_fila.proxima_linha(ritmo, AGORA)
		self.assertIn("por hora", str(ctx.exception))

	def test_mensagens_agrupadas_contam_uma_vez(self):
		self._enviada(CONHECIDO, quando=AGORA - timedelta(minutes=5), id_mensagem="MESMO")
		self._enviada(CONHECIDO, quando=AGORA - timedelta(minutes=5), id_mensagem="MESMO")

		self.assertEqual(whatsapp_fila.uso_do_ritmo(AGORA)["hora"], 1)

	def test_prioridade_sai_antes(self):
		ritmo = whatsapp_fila.ritmo_configurado({}, AGORA.date())
		self._na_fila(GRUPO, "automática")
		manual = self._na_fila(GRUPO, "manual", prioridade=whatsapp.PRIORIDADE_MANUAL)

		linha, _frio = whatsapp_fila.proxima_linha(ritmo, AGORA)

		self.assertEqual(linha.name, manual)


class TestDisjuntorDeEntrega(_FilaBase):
	def test_maioria_sem_confirmacao_pausa(self):
		for indice in range(10):
			entrega = "Aguardando confirmação" if indice < 7 else "Entregue"
			self._enviada(f"5511900001{indice:02d}", quando=AGORA - timedelta(hours=1), entrega=entrega)

		self.assertTrue(whatsapp_fila.entrega_degradada({}, AGORA))

	def test_amostra_pequena_nao_julga(self):
		for indice in range(5):
			self._enviada(
				f"5511900001{indice:02d}", quando=AGORA - timedelta(hours=1), entrega="Aguardando confirmação"
			)

		self.assertFalse(whatsapp_fila.entrega_degradada({}, AGORA))

	def test_o_que_saiu_antes_da_ultima_pausa_nao_conta_de_novo(self):
		for indice in range(10):
			self._enviada(
				f"5511900001{indice:02d}", quando=AGORA - timedelta(hours=8), entrega="Sem confirmação"
			)

		config = {"pausado_ate": AGORA - timedelta(hours=2)}
		self.assertFalse(whatsapp_fila.entrega_degradada(config, AGORA))


class TestEnviarLinha(_FilaBase):
	def test_sucesso_marca_enviada_e_apaga_o_payload(self):
		name = self._na_fila(FRIO)

		self.assertTrue(whatsapp_fila.enviar_linha(self._candidata(name), True))

		linha = self._linha(name)
		self.assertEqual(linha.status, "Enviada")
		self.assertEqual(linha.id_mensagem, "EVO-1")
		self.assertIsNone(linha.payload)
		self.assertEqual((linha.tentativas, linha.contato_frio), (1, 1))

	def test_evolution_fora_do_ar_volta_para_a_fila_com_espera(self):
		self.post.side_effect = WhatsAppRequestError("Falha de conexão ao chamar Evolution API: recusada")
		name = self._na_fila(FRIO)

		self.assertFalse(whatsapp_fila.enviar_linha(self._candidata(name), True))

		linha = self._linha(name)
		self.assertEqual(linha.status, "Na fila")
		self.assertEqual(linha.tentativas, 1)
		self.assertTrue(linha.payload)
		self.assertGreater(frappe.utils.get_datetime(linha.nao_antes_de), frappe.utils.now_datetime())

	def test_500_nao_e_repetido(self):
		"""A Evolution responde 500 também depois de a mensagem sair."""
		self.post.side_effect = WhatsAppRequestError("HTTP 500", status_code=500)
		name = self._na_fila(FRIO)

		with patch.object(whatsapp, "estado_da_conexao", return_value="open"):
			whatsapp_fila.enviar_linha(self._candidata(name), True)

		linha = self._linha(name)
		self.assertEqual(linha.status, "Falhou")
		self.assertIsNone(linha.payload)

	def test_desconexao_devolve_sem_gastar_tentativa_e_para(self):
		self.post.side_effect = WhatsAppDesconectadoError("caiu", status_code=500)
		name = self._na_fila(FRIO)

		with self.assertRaises(whatsapp_fila._Parar):
			whatsapp_fila.enviar_linha(self._candidata(name), True)

		linha = self._linha(name)
		self.assertEqual((linha.status, linha.tentativas), ("Na fila", 0))

	def test_numero_sem_whatsapp_falha_e_avisa_o_retorno(self):
		self.post.side_effect = WhatsAppNumberNotFoundError("não existe")
		name = self._na_fila(FRIO, retorno="cobranca", referencia=("Cobranca Infinitepay", "CM-1"))

		with patch("gris.api.financeiro.cobranca_contribuicao.retorno_whatsapp_cobranca") as retorno:
			whatsapp_fila.enviar_linha(self._candidata(name), True)

		self.assertEqual(self._linha(name).status, "Falhou")
		referencia, resultado = retorno.call_args.args
		self.assertEqual(referencia, "CM-1")
		self.assertFalse(resultado["enviado"])
		self.assertIn("não existe", resultado["erro"])

	def test_midia_recusada_vira_texto_alternativo(self):
		def post(rota, payload, **kwargs):
			if "sendMedia" in rota:
				raise WhatsAppRequestError("HTTP 413", status_code=413)
			return {"key": {"id": "EVO-2"}}

		self.post.side_effect = post
		name = whatsapp.enviar_midia(
			FRIO,
			"document",
			"JVBERi0=",
			nome_arquivo="convite.pdf",
			texto_alternativo="Veja o convite no link",
			retorno="convite_festa",
			referencia=("Convidado Convite Festa", "ROW-1"),
		)

		with (
			patch.object(whatsapp, "estado_da_conexao", return_value="open"),
			patch("gris.festas.doctype.convite_festa.convite_festa.retorno_whatsapp_convite") as retorno,
		):
			self.assertTrue(whatsapp_fila.enviar_linha(self._candidata(name), True))

		self.assertEqual(self.post.call_args.args[1]["text"], "Veja o convite no link")
		linha = self._linha(name)
		self.assertEqual((linha.status, linha.id_mensagem), ("Enviada", "EVO-2"))
		resultado = retorno.call_args.args[1]
		self.assertTrue(resultado["enviado"])
		self.assertIn("só o texto", resultado["observacao"])


class TestAgrupamento(_FilaBase):
	def test_mesma_chave_sai_numa_mensagem_so(self):
		primeira = self._na_fila(CONHECIDO, "🗓️ Novo evento A", chave_agrupamento="calendario:x")
		segunda = self._na_fila(CONHECIDO, "🗓️ Novo evento B", chave_agrupamento="calendario:x")
		outra_chave = self._na_fila(CONHECIDO, "Outro", chave_agrupamento="calendario:y")

		whatsapp_fila.enviar_linha(self._candidata(primeira), False)

		self.post.assert_called_once()
		texto = self.post.call_args.args[1]["text"]
		self.assertIn("Novo evento A", texto)
		self.assertIn("Novo evento B", texto)
		self.assertNotIn("Outro", texto)
		self.assertEqual(self._linha(segunda).status, "Enviada")
		self.assertEqual(self._linha(segunda).id_mensagem, "EVO-1")
		self.assertEqual(self._linha(outra_chave).status, "Na fila")

	def test_texto_longo_demais_fica_para_a_proxima(self):
		primeira = self._na_fila(CONHECIDO, "a" * 3000, chave_agrupamento="calendario:x")
		segunda = self._na_fila(CONHECIDO, "b" * 1000, chave_agrupamento="calendario:x")

		whatsapp_fila.enviar_linha(self._candidata(primeira), False)

		self.assertEqual(self._linha(segunda).status, "Na fila")


class TestVencidas(_FilaBase):
	def test_passou_do_prazo_e_cancelada_e_avisa_o_retorno(self):
		name = self._na_fila(
			FRIO,
			expira_em=AGORA - timedelta(minutes=1),
			retorno="convite_festa",
			referencia=("Convidado Convite Festa", "ROW-1"),
		)

		with patch("gris.festas.doctype.convite_festa.convite_festa.retorno_whatsapp_convite") as retorno:
			self.assertEqual(whatsapp_fila.cancelar_vencidas(AGORA), 1)

		linha = self._linha(name)
		self.assertEqual(linha.status, "Cancelada")
		self.assertIsNone(linha.payload)
		self.assertFalse(retorno.call_args.args[1]["enviado"])


class TestRodada(_FilaBase):
	def setUp(self):
		super().setUp()
		self._patch(whatsapp_fila, "now_datetime", return_value=AGORA)
		self._patch(whatsapp_fila, "cancelar_vencidas", return_value=0)

	def _drenar(self):
		return whatsapp_fila._drenar(whatsapp_fila.time.monotonic() + 50)

	def test_manda_e_respeita_o_intervalo(self):
		self._na_fila(GRUPO, "primeira")
		self._na_fila(GRUPO, "segunda")
		frappe.db.set_single_value(
			"Configuracoes WhatsApp",
			{
				"ultimo_envio_em": AGORA - timedelta(minutes=5),
				# Maior que a rodada de 50 s: a segunda fica para a próxima rodada.
				"intervalo_quente_min": 60,
				"intervalo_quente_max": 60,
			},
		)

		enviadas, motivo = self._drenar()

		self.assertEqual(enviadas, 1)
		self.assertIn("Próxima mensagem em 60 s", motivo)

	def test_fora_da_janela_nada_sai(self):
		whatsapp_fila.now_datetime.return_value = AGORA.replace(hour=21)
		self._na_fila(GRUPO)

		enviadas, motivo = self._drenar()

		self.assertEqual(enviadas, 0)
		self.assertIn("janela", motivo)
		self.post.assert_not_called()

	def test_desconectado_nada_sai_e_nada_falha(self):
		self.estado.return_value = "close"
		name = self._na_fila(GRUPO)

		enviadas, motivo = self._drenar()

		self.assertEqual(enviadas, 0)
		self.assertIn("desconectado", motivo)
		self.assertEqual(self._linha(name).status, "Na fila")
		self.assertTrue(frappe.db.get_single_value("Configuracoes WhatsApp", "desconectado_desde"))

	def test_reconexao_comeca_o_aquecimento(self):
		frappe.db.set_single_value("Configuracoes WhatsApp", "desconectado_desde", AGORA - timedelta(days=1))
		self._na_fila(GRUPO)

		self._drenar()

		aquecimento = frappe.db.get_single_value("Configuracoes WhatsApp", "aquecimento_ate")
		self.assertEqual(frappe.utils.getdate(aquecimento), AGORA.date() + timedelta(days=7))
		# `get_single_value` devolve datetime(1, 1, 1) para Datetime vazio; o drenador lê o dict cru.
		self.assertFalse(frappe.db.get_singles_dict("Configuracoes WhatsApp").get("desconectado_desde"))

	def test_entrega_degradada_pausa_a_fila(self):
		for indice in range(10):
			self._enviada(
				f"5511900001{indice:02d}", quando=AGORA - timedelta(hours=1), entrega="Sem confirmação"
			)
		self._na_fila(GRUPO)

		with patch("gris.utils.whatsapp_monitor.avisar_fila_pausada") as avisar:
			enviadas, motivo = self._drenar()

		self.assertEqual(enviadas, 0)
		self.assertIn("pausada", motivo)
		avisar.assert_called_once()
		self.assertTrue(frappe.db.get_single_value("Configuracoes WhatsApp", "pausado_ate"))

	def test_outra_rodada_com_o_lock_nao_envia(self):
		sql_real = frappe.db.sql

		def sql(consulta, *args, **kwargs):
			if "GET_LOCK" in consulta:
				return ((0,),)
			return sql_real(consulta, *args, **kwargs)

		with (
			patch.object(whatsapp_fila.frappe.db, "sql", side_effect=sql),
			patch.object(whatsapp_fila, "_drenar") as drenar,
		):
			whatsapp_fila.drenar_fila()

		drenar.assert_not_called()
