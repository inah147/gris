# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Pagamento e mensagens da atividade (fase 7).

Mensagens por família, job de hora em hora, encerramento, inclusão, reenvio, link sem login
(código por família) e comprovante. Reaproveita as fixtures da fase 6: a InfinitePay é falsa,
``frappe.enqueue`` não roda nada e ``frappe.db.commit`` é no-op. O WhatsApp é "ligado" só
de mentira (``_get_config`` falso): as mensagens param na fila do Log de Mensagem, que é o
que estes testes contam; nada é enviado.
"""

from datetime import timedelta
from typing import ClassVar
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.utils import now_datetime

from gris.api.atividades import cobranca as cob
from gris.api.atividades import mensagens, pagamento_publico, participantes
from gris.tests.test_atividades_cobranca import (
	CHEFE_USER,
	COORDENADORA,
	DOMINIO,
	RESPONSAVEL_USER,
	SEM_PAPEL,
	_associado,
	_Base,
	_responsavel,
	_usuario,
	_webhook,
)

GRUPO_FINANCEIRO = "120363000000000000@g.us"
EVOLUTION_FALSA = {"url_api": "http://evolution.invalid", "api_key": "x", "nome_instancia": "teste"}
LOG = "Log de Mensagem"


# ------------------------------------------------------------------ regras puras


class TestModelos(TestCase):
	def test_aplicar_modelo_tira_linha_com_variavel_vazia(self):
		texto = mensagens.aplicar_modelo(
			"Olá, {nome}!\nLocal: {local}\nDúvidas: {coordenacao} ({telefone})",
			{"nome": "Ana", "local": "", "coordenacao": "Bia", "telefone": ""},
		)
		self.assertEqual(texto, "Olá, Ana!\nDúvidas: Bia")

	def test_lista_de_participantes_e_isento(self):
		texto = mensagens.lista_participantes(
			[
				{"nome": "Ana Exemplo", "valor": 180, "isento": False},
				{"nome": "Bia Exemplo", "valor": 0, "isento": True},
			]
		)
		self.assertIn("• Ana Exemplo — R$ 180,00", texto)
		self.assertIn("• Bia Exemplo — isento", texto)

	def test_agrupa_por_familia_e_descarta_familia_toda_isenta(self):
		vinculos = {
			"j1": [{"responsavel": "r1", "primeiro_responsavel": 1}],
			"j2": [{"responsavel": "r1", "primeiro_responsavel": 1}],
			"j3": [{"responsavel": "r2", "primeiro_responsavel": 1}],
		}

		def p(pessoa, status="Aguardando", adulto=0):
			return {
				"name": f"p-{pessoa}",
				"tipo_pessoa": "Associado",
				"pessoa": pessoa,
				"nome": pessoa.upper(),
				"adulto": adulto,
				"valor_final": 0 if status == "Isento" else 100,
				"status_pagamento": status,
			}

		grupos = mensagens.mensagens_de_abertura(
			[p("j1"), p("j2", "Isento"), p("j3", "Isento"), p("a1", adulto=1), p("a2", "Pago", adulto=1)],
			vinculos,
		)
		por_destino = {g["destinatario"]: g for g in grupos}
		# Irmãos numa mensagem só (com o isento listado); a família toda isenta e o pago ficam fora.
		self.assertEqual(set(por_destino), {("Responsavel", "r1"), ("Associado", "a1")})
		self.assertEqual([j["nome"] for j in por_destino[("Responsavel", "r1")]["jovens"]], ["J1", "J2"])
		self.assertTrue(por_destino[("Responsavel", "r1")]["de_menor"])
		self.assertFalse(por_destino[("Associado", "a1")]["de_menor"])

	def test_interruptor_ausente_conta_como_ligado(self):
		self.assertTrue(mensagens.ligada({}, mensagens.ABERTURA))
		self.assertFalse(mensagens.ligada({mensagens.INTERRUPTOR[mensagens.ABERTURA]: 0}, mensagens.ABERTURA))

	def test_switch_da_atividade_ausente_conta_como_ligado(self):
		self.assertTrue(mensagens.ligada_na_atividade(frappe._dict(), mensagens.ABERTURA))
		self.assertTrue(mensagens.ligada_na_atividade(None, mensagens.INCLUSAO))
		self.assertTrue(
			mensagens.ligada_na_atividade(frappe._dict(msg_encerramento=1), mensagens.ENCERRAMENTO)
		)
		self.assertFalse(
			mensagens.ligada_na_atividade(frappe._dict(msg_encerramento=0), mensagens.ENCERRAMENTO)
		)

	def test_token_so_no_formato(self):
		self.assertTrue(pagamento_publico.token_valido("a" * 32))
		for ruim in (None, "", "a" * 31, "a" * 33, "../" + "a" * 29, "a" * 31 + "!"):
			self.assertFalse(pagamento_publico.token_valido(ruim))


# ------------------------------------------------------------------ com banco


class _BaseMensagens(_Base):
	def setUp(self):
		super().setUp()
		patcher = patch("gris.utils.whatsapp._get_config", return_value=dict(EVOLUTION_FALSA))
		self.addCleanup(patcher.stop)
		patcher.start()
		self.config = {"grupo_financeiro_whatsapp": GRUPO_FINANCEIRO}
		patcher = patch.object(mensagens, "configuracoes", side_effect=lambda: dict(self.config))
		self.addCleanup(patcher.stop)
		patcher.start()

	def _logs(self, assunto: str) -> list[frappe._dict]:
		return frappe.get_all(
			LOG,
			filters={
				"referencia_doctype": cob.DOCTYPE,
				"referencia_name": self.atividade,
				"assunto": assunto,
			},
			fields=[
				"name",
				"destinatario_tipo",
				"destinatario_nome",
				"destinatario_numero",
				"conteudo",
				"status",
			],
			order_by="creation asc",
		)

	def _carimbos(self):
		return frappe.db.get_value(
			cob.DOCTYPE, self.atividade, ["abertura_avisada_em", "encerramento_avisado_em"], as_dict=True
		)

	def _destinatarios_esperados(self) -> int:
		linhas = mensagens._participantes_da_atividade(self.atividade)
		return len(mensagens.mensagens_de_abertura(linhas, cob._vinculos(linhas)))


class TestAbertura(_BaseMensagens):
	def test_uma_mensagem_por_familia_com_os_irmaos_juntos(self):
		self._abrir_recebendo()
		mensagens.processar_janelas()

		logs = self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])
		self.assertEqual(len(logs), self._destinatarios_esperados())
		do_responsavel = [log for log in logs if log.destinatario_nome == "ZZ Responsavel Exemplo"]
		self.assertEqual(len(do_responsavel), 1)
		texto = do_responsavel[0].conteudo
		self.assertIn("Irmao Um", texto)
		self.assertIn("Irmao Dois", texto)
		self.assertEqual(do_responsavel[0].destinatario_tipo, mensagens.TIPO_RESPONSAVEL_DO_ASSOCIADO)
		# O link é o do Gris (código da família), nunca o da InfinitePay.
		self.assertIn(pagamento_publico.url_publica("Responsavel", self.responsavel), texto)
		self.assertNotIn("infinitepay", texto.lower())
		self.assertNotIn("checkout.example.com", texto)

		# O chefe é adulto: recebe ele mesmo.
		do_chefe = [log for log in logs if "Chefe" in log.destinatario_nome]
		self.assertEqual(len(do_chefe), 1)
		self.assertEqual(do_chefe[0].destinatario_tipo, mensagens.TIPO_ASSOCIADO)

	def test_job_duas_vezes_nao_manda_de_novo(self):
		self._abrir_recebendo()
		primeiro = mensagens.processar_janelas()
		total = len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]))
		self.assertGreater(total, 0)
		self.assertTrue(self._carimbos().abertura_avisada_em)

		segundo = mensagens.processar_janelas()
		mensagens.processar_atividade(self.atividade)

		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])), total)
		self.assertGreaterEqual(primeiro["aberturas"], 1)
		self.assertEqual(segundo["aberturas"], 0)

	def test_isento_entra_na_lista_e_familia_toda_isenta_fica_fora(self):
		self._abrir_recebendo()
		self._ajustar(self.irmao1, "Isento")
		mensagens.processar_atividade(self.atividade)
		texto = next(
			log.conteudo
			for log in self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])
			if log.destinatario_nome == "ZZ Responsavel Exemplo"
		)
		self.assertIn("isento", texto)

	def test_familia_toda_isenta_nao_recebe(self):
		self._abrir_recebendo()
		self._ajustar(self.irmao1, "Isento")
		self._ajustar(self.irmao2, "Isento")
		mensagens.processar_atividade(self.atividade)
		nomes = [log.destinatario_nome for log in self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])]
		self.assertNotIn("ZZ Responsavel Exemplo", nomes)

	def test_mensagens_desligadas_na_atividade_carimbam_sem_mandar(self):
		self._abrir_recebendo(msg_abertura=0)
		mensagens.processar_janelas()
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]), [])
		# Carimbada mesmo assim: religar depois não dispara a abertura atrasada.
		self.assertTrue(self._carimbos().abertura_avisada_em)

	def test_aba_mostra_cada_mensagem_e_trava_a_desligada_para_todas(self):
		self.config[mensagens.INTERRUPTOR[mensagens.INCLUSAO]] = 0
		self._abrir_recebendo(msg_encerramento=0)

		aba = cob.abrir_cobranca(self.atividade)

		por_tipo = {m["tipo"]: m for m in aba["mensagens"]}
		self.assertEqual(list(por_tipo), [mensagens.ABERTURA, mensagens.INCLUSAO, mensagens.ENCERRAMENTO])
		self.assertEqual(
			{t: m["global"] for t, m in por_tipo.items()},
			{mensagens.ABERTURA: True, mensagens.INCLUSAO: False, mensagens.ENCERRAMENTO: True},
		)
		self.assertEqual((aba["config"]["msg_abertura"], aba["config"]["msg_encerramento"]), (1, 0))
		# "Ver texto": o modelo com os dados desta atividade.
		self.assertIn(
			frappe.db.get_value("Calendario", self.atividade, "atividade"), por_tipo["abertura"]["texto"]
		)

	def test_interruptor_global_desligado(self):
		self.config[mensagens.INTERRUPTOR[mensagens.ABERTURA]] = 0
		self._abrir_recebendo()
		mensagens.processar_janelas()
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]), [])

	def test_agendada_para_o_futuro_nao_manda(self):
		agora = now_datetime()
		self._salvar(inicio=agora + timedelta(days=1), limite=agora + timedelta(days=5))
		mensagens.processar_janelas()
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]), [])
		# Quando a janela abre, o job vira o status e manda.
		mensagens.processar_atividade(self.atividade, agora + timedelta(days=1, hours=1))
		self.assertEqual(
			len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])), self._destinatarios_esperados()
		)

	def test_sem_telefone_registra_falha_sem_quebrar_as_outras(self):
		frappe.db.set_value("Responsavel", self.responsavel, "celular", "")
		self._abrir_recebendo()
		resumo = mensagens.processar_janelas()
		self.assertEqual(resumo["falhas"], 0)
		falha = frappe.get_all(
			LOG,
			filters={"destinatario_nome": "ZZ Responsavel Exemplo", "status": "Falhou"},
			fields=["erro"],
		)
		self.assertEqual(len(falha), 1)
		self.assertIn("Sem telefone", falha[0].erro)
		self.assertTrue(
			any("Chefe" in log.destinatario_nome for log in self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]))
		)


class TestEncerramento(_BaseMensagens):
	def test_encerra_cancela_pendentes_e_avisa_o_grupo_uma_vez(self):
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade)
		link = self._link(self.irmao1)
		depois = now_datetime() + timedelta(days=11)

		mensagens.processar_atividade(self.atividade, depois)
		mensagens.processar_atividade(self.atividade, depois + timedelta(hours=1))

		self.assertEqual(frappe.db.get_value(cob.DOCTYPE, self.atividade, "status"), "Encerrado")
		self.assertEqual(frappe.db.get_value(cob.COBRANCA, link["cobranca"], "status"), "Cancelada")
		self.assertEqual(self._linha(self.irmao1).status_pagamento, "Cancelado")
		logs = self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO])
		self.assertEqual(len(logs), 1)
		self.assertEqual(logs[0].destinatario_tipo, mensagens.TIPO_GRUPO_FINANCEIRO)
		self.assertEqual(logs[0].destinatario_numero, GRUPO_FINANCEIRO)
		self.assertIn("/financeiro/atividades", logs[0].conteudo)

	def test_sem_grupo_configurado_nao_manda_mas_carimba(self):
		self.config = {}
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=11))
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO]), [])
		self.assertTrue(self._carimbos().encerramento_avisado_em)

	def test_estender_prazo_reabre_e_avisa_o_novo_encerramento(self):
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade)
		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=11))
		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO])), 1)
		aberturas = len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]))

		self._salvar(limite=now_datetime() + timedelta(days=20))
		self.assertEqual(frappe.db.get_value(cob.DOCTYPE, self.atividade, "status"), "Recebendo")
		self.assertFalse(self._carimbos().encerramento_avisado_em)

		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=21))
		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO])), 2)
		# A abertura não é repetida por estender o prazo.
		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])), aberturas)

	def test_encerramento_desligado_na_atividade_nao_manda_e_abertura_sai(self):
		"""Cada mensagem tem o seu switch: desligar o encerramento não cala a abertura."""
		self._abrir_recebendo(msg_encerramento=0)
		esperados = self._destinatarios_esperados()  # antes do encerramento cancelar os pendentes
		mensagens.processar_atividade(self.atividade)
		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=11))
		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])), esperados)
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO]), [])
		self.assertTrue(self._carimbos().encerramento_avisado_em)

	def test_abertura_desligada_nao_cala_o_encerramento(self):
		self._abrir_recebendo(msg_abertura=0)
		mensagens.processar_atividade(self.atividade)
		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=11))
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ABERTURA]), [])
		self.assertEqual(len(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO])), 1)

	def test_encerramento_antigo_nao_manda(self):
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade, now_datetime() + timedelta(days=30))
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.ENCERRAMENTO]), [])
		self.assertTrue(self._carimbos().encerramento_avisado_em)


class TestInclusaoEReenvio(_BaseMensagens):
	def _incluir(self, pessoa):
		frappe.set_user(COORDENADORA)
		try:
			return participantes.adicionar_participante(self.atividade, "Associado", pessoa, "Beneficiário")
		finally:
			frappe.set_user("Administrator")

	def test_inclusao_com_janela_aberta_avisa_quem_paga(self):
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade)
		caçula = _associado("ZZ Irmao Tres Exemplo", "Beneficiário", "2016-01-01", secao="")
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": self.responsavel,
				"beneficiario_associado": caçula,
				"primeiro_responsavel": 1,
			}
		).insert(ignore_permissions=True)

		self._incluir(caçula)

		logs = self._logs(mensagens.ASSUNTO[mensagens.INCLUSAO])
		self.assertEqual(len(logs), 1)
		self.assertEqual(logs[0].destinatario_nome, "ZZ Responsavel Exemplo")
		self.assertIn("Irmao Tres", logs[0].conteudo)
		self.assertIn(pagamento_publico.url_publica("Responsavel", self.responsavel), logs[0].conteudo)

	def test_inclusao_desligada_na_atividade_nao_manda(self):
		self._abrir_recebendo(msg_inclusao=0)
		mensagens.processar_atividade(self.atividade)
		outro = _associado("ZZ Outro Jovem Exemplo", "Beneficiário", "2015-01-01", secao="")
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": self.responsavel,
				"beneficiario_associado": outro,
				"primeiro_responsavel": 1,
			}
		).insert(ignore_permissions=True)
		self._incluir(outro)
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.INCLUSAO]), [])

	def test_inclusao_antes_da_abertura_avisada_nao_manda(self):
		self._abrir_recebendo()
		outro = _associado("ZZ Outro Jovem Exemplo", "Beneficiário", "2015-01-01", secao="")
		self._incluir(outro)
		self.assertEqual(self._logs(mensagens.ASSUNTO[mensagens.INCLUSAO]), [])

	def _reenviar(self, pessoa, como=COORDENADORA):
		frappe.set_user(como)
		try:
			return mensagens.reenviar_link(self._participante(pessoa))
		finally:
			frappe.set_user("Administrator")

	def test_reenvio_uma_vez_a_cada_12h_por_destinatario(self):
		self._abrir_recebendo()
		mensagens.processar_atividade(self.atividade)

		primeiro = self._reenviar(self.irmao1)
		self.assertTrue(primeiro["ok"], primeiro)
		self.assertEqual(len(self._logs(mensagens.ASSUNTO_REENVIO)), 1)

		# O irmão é da mesma família: o mesmo destinatário, também bloqueado.
		for pessoa in (self.irmao1, self.irmao2):
			segundo = self._reenviar(pessoa)
			self.assertFalse(segundo["ok"])
			self.assertIn("já foi reenviado", segundo["mensagem"])
		self.assertEqual(len(self._logs(mensagens.ASSUNTO_REENVIO)), 1)

		# Outra família não é afetada.
		self.assertTrue(self._reenviar(self.chefe)["ok"])

	def test_reenvio_exige_quem_gere_e_pendencia(self):
		self._abrir_recebendo()
		with self.assertRaises(frappe.PermissionError):
			self._reenviar(self.irmao1, como=SEM_PAPEL)
		self._ajustar(self.irmao1, "Isento")
		self.assertFalse(self._reenviar(self.irmao1)["ok"])

	def test_reenvio_com_mensagens_desligadas(self):
		self._abrir_recebendo(msg_abertura=0)
		resultado = self._reenviar(self.irmao1)
		self.assertFalse(resultado["ok"])
		self.assertEqual(self._logs(mensagens.ASSUNTO_REENVIO), [])


class TestLinkSemLogin(_BaseMensagens):
	def setUp(self):
		super().setUp()
		self.outra_mae = _responsavel("ZZ Outra Familia Exemplo", [self.sem_vinculo])
		self._abrir_recebendo()
		self.token = pagamento_publico.obter_token("Responsavel", self.responsavel)
		self.token_outra = pagamento_publico.obter_token("Responsavel", self.outra_mae)

	def test_token_unico_e_estavel_por_familia(self):
		self.assertTrue(pagamento_publico.token_valido(self.token))
		self.assertEqual(pagamento_publico.obter_token("Responsavel", self.responsavel), self.token)
		self.assertNotEqual(self.token, self.token_outra)
		self.assertEqual(
			pagamento_publico.destinatario_do_token(self.token), ("Responsavel", self.responsavel)
		)
		self.assertTrue(
			pagamento_publico.url_publica("Responsavel", self.responsavel).endswith(
				f"/atividade/pagar/{self.token}"
			)
		)

	def test_token_ve_so_a_propria_familia(self):
		_dono, linhas = pagamento_publico.linhas_do_token(self.token)
		self.assertEqual({p.pessoa for p in linhas}, {self.irmao1, self.irmao2})

		contexto = pagamento_publico.contexto_do_token(self.token)
		nomes = {p["participante"] for c in contexto["cartoes"] for p in c["pessoas"]}
		self.assertEqual(nomes, {self._participante(self.irmao1), self._participante(self.irmao2)})

	def test_token_de_outra_familia_nao_ve_nem_paga(self):
		alheio = self._participante(self.irmao1)
		with self.assertRaises(frappe.PermissionError):
			pagamento_publico.gerar_link_pelo_token(self.token_outra, alheio)
		with self.assertRaises(frappe.PermissionError):
			pagamento_publico.status_pelo_token(self.token_outra, alheio)
		_dono, linhas = pagamento_publico.linhas_do_token(self.token_outra)
		self.assertNotIn(alheio, {p.name for p in linhas})
		self.assertEqual(self.infinitepay.checkouts, [])

	def test_codigo_invalido_nao_abre_nada(self):
		for ruim in ("", "abc", "a" * 32, self.token[:-1] + ("A" if self.token[-1] != "A" else "B")):
			self.assertIsNone(pagamento_publico.contexto_do_token(ruim))
			with self.assertRaises(frappe.PermissionError):
				pagamento_publico.gerar_link_pelo_token(ruim, self._participante(self.irmao1))

	def test_pagar_pelo_token_volta_para_a_pagina_do_token(self):
		resultado = pagamento_publico.gerar_link_pelo_token(self.token, self._participante(self.irmao1))
		self.assertTrue(resultado["ok"])
		self.assertEqual(set(resultado), {"ok", "link"})
		retorno = self.infinitepay.checkouts[-1]["redirect_url"]
		self.assertIn(f"/atividade/pagar/{self.token}?pago=", retorno)

	def test_erro_previsto_volta_como_dado(self):
		self._ajustar(self.irmao1, "Isento")
		resultado = pagamento_publico.gerar_link_pelo_token(self.token, self._participante(self.irmao1))
		self.assertFalse(resultado["ok"])
		self.assertIn("isento", resultado["mensagem"])

	def test_status_e_comprovante_so_com_url_segura(self):
		alvo = self._participante(self.irmao1)
		link = pagamento_publico.gerar_link_pelo_token(self.token, alvo)
		self.assertTrue(link["ok"])
		cobranca = self._linha(self.irmao1).cobranca
		_webhook(cobranca)

		for url in ("https://example.com/recibo", "javascript:alert(1)", "http://recibo.infinitepay.io/x"):
			frappe.db.set_value(cob.COBRANCA, cobranca, "receipt_url", url)
			status = pagamento_publico.status_pelo_token(self.token, alvo)
			self.assertEqual(status["estado"], "pago")
			self.assertIsNone(status["comprovante"], url)

		seguro = "https://recibo.infinitepay.io/abc123"
		frappe.db.set_value(cob.COBRANCA, cobranca, "receipt_url", seguro)
		status = pagamento_publico.status_pelo_token(self.token, alvo)
		self.assertEqual(status["comprovante"], seguro)
		self.assertEqual(status["participante"], alvo)
		cartoes = pagamento_publico.contexto_do_token(self.token)["cartoes"]
		pessoa = next(p for c in cartoes for p in c["pessoas"] if p["participante"] == alvo)
		self.assertEqual(pessoa["comprovante"], seguro)

	def test_confirmado_so_de_quem_a_pagina_mostra_e_pago(self):
		alvo = self._participante(self.irmao1)
		cartoes = pagamento_publico.contexto_do_token(self.token)["cartoes"]
		self.assertIsNone(pagamento_publico.confirmado_entre(cartoes, alvo))  # ainda aguardando
		pagamento_publico.gerar_link_pelo_token(self.token, alvo)
		_webhook(self._linha(self.irmao1).cobranca)
		cartoes = pagamento_publico.contexto_do_token(self.token)["cartoes"]
		self.assertEqual(pagamento_publico.confirmado_entre(cartoes, alvo)["estado"], "pago")
		self.assertIsNone(pagamento_publico.confirmado_entre(cartoes, self._participante(self.chefe)))
		self.assertIsNone(pagamento_publico.confirmado_entre(cartoes, "qualquer-coisa"))

	def test_rate_limit_por_codigo(self):
		class _Req:
			method = "POST"
			host = "dev.gris"
			headers: ClassVar[dict] = {}

		chave = frappe.cache.make_key(
			f"rl:{'gris.api.atividades.pagamento_publico.gerar_link_pelo_token'}:203.0.113.9:{self.token}"
		)
		anterior = (getattr(frappe.local, "request", None), getattr(frappe.local, "request_ip", None))
		frappe.local.request = _Req()
		frappe.local.request_ip = "203.0.113.9"
		frappe.form_dict.update(
			{"cmd": "gris.api.atividades.pagamento_publico.gerar_link_pelo_token", "token": self.token}
		)
		frappe.cache.delete(chave)
		try:
			alvo = self._participante(self.irmao1)
			for _ in range(10):
				pagamento_publico.gerar_link_pelo_token(self.token, alvo)
			with self.assertRaises(frappe.RateLimitExceededError):
				pagamento_publico.gerar_link_pelo_token(self.token, alvo)
		finally:
			frappe.cache.delete(chave)
			frappe.local.request, frappe.local.request_ip = anterior
			frappe.form_dict.pop("token", None)
			frappe.form_dict.pop("cmd", None)


class TestPaginasComLogin(_BaseMensagens):
	def test_responsavel_ve_e_paga_pelos_filhos(self):
		self._abrir_recebendo()
		cartoes = pagamento_publico.contexto_do_responsavel(self.responsavel)["beneficiarios"]
		self.assertEqual(len(cartoes), 1)
		pessoas = {p["participante"]: p for p in cartoes[0]["pessoas"]}
		self.assertEqual(set(pessoas), {self._participante(self.irmao1), self._participante(self.irmao2)})
		self.assertTrue(all(p["pode_pagar"] and p["estado"] == "aguardando" for p in pessoas.values()))

		frappe.set_user(RESPONSAVEL_USER)
		try:
			status = pagamento_publico.status_do_pagamento(self._participante(self.irmao1))
			self.assertEqual(status["estado"], "aguardando")
			with self.assertRaises(frappe.PermissionError):
				pagamento_publico.status_do_pagamento(self._participante(self.chefe))
		finally:
			frappe.set_user("Administrator")

	def test_adulto_paga_por_si_e_jovem_ve_quem_paga(self):
		self._abrir_recebendo()
		do_chefe = pagamento_publico.contexto_do_associado(self.chefe)
		pessoa = do_chefe[0]["pessoas"][0]
		self.assertTrue(pessoa["pode_pagar"])
		self.assertFalse(pessoa["paga_outro"])

		do_jovem = pagamento_publico.contexto_do_associado(self.irmao1)
		pessoa = do_jovem[0]["pessoas"][0]
		self.assertFalse(pessoa["pode_pagar"])
		self.assertTrue(pessoa["paga_outro"])

	def test_antes_da_janela_mostra_nao_liberado(self):
		agora = now_datetime()
		self._salvar(inicio=agora + timedelta(days=2), limite=agora + timedelta(days=5))
		cartoes = pagamento_publico.contexto_do_responsavel(self.responsavel)["beneficiarios"]
		self.assertTrue(all(p["estado"] == "nao_liberado" for p in cartoes[0]["pessoas"]))
		self.assertTrue(all(not p["pode_pagar"] for p in cartoes[0]["pessoas"]))


class TestMesmaPessoa(_BaseMensagens):
	"""O chefe (adulto) também é responsável do jovem sem vínculo: os dois cadastros têm a mesma
	chave de CPF. Ele paga tudo junto, como responsável."""

	def setUp(self):
		super().setUp()
		self.chefe_responsavel = _responsavel("ZZ Chefe Exemplo", [self.sem_vinculo])
		frappe.db.set_value("Associado", self.chefe, "cpf", self.chefe_responsavel, update_modified=False)
		self._abrir_recebendo()

	def test_destinatario_e_o_cadastro_de_responsavel(self):
		linhas = mensagens._participantes_da_atividade(self.atividade)
		vinculos = cob._vinculos(linhas)
		chefe = next(p for p in linhas if p.pessoa == self.chefe)
		filho = next(p for p in linhas if p.pessoa == self.sem_vinculo)
		esperado = ("Responsavel", self.chefe_responsavel)
		self.assertEqual(cob.destinatario_do_participante(chefe, vinculos), esperado)
		self.assertEqual(cob.destinatario_do_participante(filho, vinculos), esperado)

	def test_uma_mensagem_com_ele_e_o_filho(self):
		mensagens.processar_atividade(self.atividade)
		logs = self._logs(mensagens.ASSUNTO[mensagens.ABERTURA])
		self.assertEqual(len(logs), self._destinatarios_esperados())
		do_chefe = [log for log in logs if "Chefe" in log.destinatario_nome]
		self.assertEqual(len(do_chefe), 1)
		self.assertIn("Chefe Exemplo", do_chefe[0].conteudo)
		self.assertIn("Jovem Sem Vinculo", do_chefe[0].conteudo)
		self.assertEqual(do_chefe[0].destinatario_tipo, mensagens.TIPO_RESPONSAVEL_DO_ASSOCIADO)
		self.assertIn(
			pagamento_publico.url_publica("Responsavel", self.chefe_responsavel), do_chefe[0].conteudo
		)

	def test_um_codigo_para_os_dois_e_secoes_separadas_nas_telas(self):
		token = pagamento_publico.obter_token("Responsavel", self.chefe_responsavel)
		_dono, linhas = pagamento_publico.linhas_do_token(token)
		self.assertEqual({p.pessoa for p in linhas}, {self.chefe, self.sem_vinculo})

		def quem(cartoes):
			return [(p["participante"], p["pode_pagar"]) for c in cartoes for p in c["pessoas"]]

		dele, do_filho = (self._participante(self.chefe), True), (self._participante(self.sem_vinculo), True)
		# Meu Painel: a dele e, à parte, a do filho.
		painel = pagamento_publico.contexto_do_painel(self.chefe, self.chefe_responsavel)
		self.assertEqual(quem(painel["proprias"]), [dele])
		self.assertEqual(quem(painel["beneficiarios"]), [do_filho])
		# Painel do Responsável: só o filho (ele tem Meu Painel)...
		resp = pagamento_publico.contexto_do_responsavel(self.chefe_responsavel)
		self.assertEqual((quem(resp["proprias"]), quem(resp["beneficiarios"])), ([], [do_filho]))
		# ...a não ser para quem não tem Meu Painel, que vê a própria inscrição numa seção à parte.
		resp = pagamento_publico.contexto_do_responsavel(self.chefe_responsavel, com_as_proprias=True)
		self.assertEqual(quem(resp["proprias"]), [dele])

	def test_associado_sem_responsavel_nao_tem_secao_de_beneficiarios(self):
		painel = pagamento_publico.contexto_do_painel(self.coordenadora, None)
		self.assertEqual(painel["beneficiarios"], [])

	def test_inscrito_como_responsavel_aparece_em_minhas_atividades(self):
		frappe.set_user(COORDENADORA)
		participantes.remover_participante(self._participante(self.chefe), "Vai como responsável")
		participantes.adicionar_participante(self.atividade, "Responsavel", self.chefe_responsavel)
		frappe.set_user("Administrator")
		inscricao = frappe.db.get_value(
			"Participante da Atividade",
			{"atividade": self.atividade, "tipo_pessoa": "Responsavel", "pessoa": self.chefe_responsavel},
		)
		self.assertTrue(inscricao)
		meu = [p for c in pagamento_publico.contexto_do_associado(self.chefe) for p in c["pessoas"]]
		self.assertEqual([(p["participante"], p["pode_pagar"]) for p in meu], [(inscricao, True)])
		frappe.set_user(CHEFE_USER)
		try:
			self.assertEqual(pagamento_publico.status_do_pagamento(inscricao)["estado"], "aguardando")
		finally:
			frappe.set_user("Administrator")

	def test_login_de_associado_paga_por_ele_e_pelo_filho(self):
		self.assertTrue(self._link(self.chefe, como=CHEFE_USER)["ok"])
		self.assertTrue(self._link(self.sem_vinculo, como=CHEFE_USER)["ok"])
		with self.assertRaises(frappe.PermissionError):
			self._link(self.irmao1, como=CHEFE_USER)

	def test_quem_e_so_adulto_continua_pagando_como_associado(self):
		linhas = mensagens._participantes_da_atividade(self.atividade)
		coordenadora = [p for p in linhas if p.pessoa == self.coordenadora]
		if coordenadora:
			self.assertEqual(
				cob.destinatario_do_participante(coordenadora[0], cob._vinculos(linhas)),
				("Associado", self.coordenadora),
			)
		self.assertEqual(cob.responsaveis_da_mesma_pessoa([self.coordenadora, self.irmao1]), {})


class TestSegundoResponsavel(_BaseMensagens):
	def test_responsavel_nao_principal_tambem_paga(self):
		pai = _usuario(f"zz-cob-pai@{DOMINIO}")
		segundo = _responsavel("ZZ Pai Exemplo", [], usuario=pai)
		frappe.get_doc(
			{
				"doctype": "Responsavel Vinculo",
				"responsavel": segundo,
				"beneficiario_associado": self.irmao1,
				"primeiro_responsavel": 0,
			}
		).insert(ignore_permissions=True)
		self._abrir_recebendo()
		self.assertTrue(self._link(self.irmao1, como=pai)["ok"])
		with self.assertRaises(frappe.PermissionError):
			self._link(self.irmao2, como=pai)
