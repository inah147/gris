# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt
"""Testes dos leitores dos arquivos exportados pela Infinitepay.

Cobrem os formatos atuais (extrato HTML, vendas XML, recebimentos XML e
comprovante de transferência XML) e garantem que os formatos antigos
(OFX e CSV) continuam sendo lidos da mesma forma.
"""

import os
import tempfile
from datetime import datetime
from unittest.mock import patch

import frappe
import pandas as pd
from frappe.tests.utils import FrappeTestCase

from gris.api.financeiro.conciliacao import vincular_par
from gris.api.financeiro.infinitepay import (
	FORMATO_CSV,
	FORMATO_HTML,
	FORMATO_OFX,
	FORMATO_XML,
	TIPO_EXTRATO,
	TIPO_RECEBIMENTOS,
	TIPO_VENDAS,
	_detect_format,
	_get_transaction_type,
	_origem_venda_dos_pix,
	bank_reconcilliation,
	get_infinitepay_bank_statement_df,
	get_infinitepay_receipts_df,
	get_infinitepay_sales_df,
	identificar_tipo_arquivo,
)
from gris.www.financeiro.contas import reconciliar_e_inserir_infinitepay

# Extrato "Relatório de movimentações" da Conta Web: tabela externa de página,
# uma tabela por dia, data no cabeçalho e linha de "Saldo do dia" no fim.
EXTRATO_HTML = """<!DOCTYPE html><html lang="pt-BR"><body>
<table class="size-full">
  <thead><tr><td><header><h1>Relat&oacute;rio de movimenta&ccedil;&otilde;es</h1>
    <p>GRUPO ESCOTEIRO PROFESSORA INAH DE MELO N 147.<!-- --> - <!-- -->CNPJ<!-- -->: <!-- -->10.355.908/0001-71</p>
  </header></td></tr></thead>
  <tbody><tr><td><main>
    <table>
      <thead>
        <tr><td>Data</td><td>Hora</td><td>Tipo de transa&ccedil;&atilde;o</td><td>Nome</td><td>Detalhe</td><td>Valor (R$)</td></tr>
        <tr><td class="absolute" rowSpan="0">03 Mai, 2026</td></tr>
      </thead>
      <tbody>
        <tr><td></td><td>08:50</td><td>Pix</td><td>Pix Natallia de Moura Feitosa</td><td>Recebido</td><td>+60,00</td></tr>
        <tr><td></td><td>08:50</td><td>Pix</td><td>Pix Natallia de Moura Feitosa</td><td>Recebido</td><td>+60,00</td></tr>
        <tr><td></td><td>13:24</td><td>Pix</td><td>Pix Fornecedor Exemplo</td><td>Enviado</td><td>-1.234,56</td></tr>
        <tr><td colspan="4"></td><td>Saldo do dia</td><td>+&nbsp;1.863,67</td></tr>
      </tbody>
    </table>
    <table>
      <thead>
        <tr><td>Data</td><td>Hora</td><td>Tipo de transa&ccedil;&atilde;o</td><td>Nome</td><td>Detalhe</td><td>Valor (R$)</td></tr>
        <tr><td class="absolute" rowSpan="0">30 Mai, 2026</td></tr>
      </thead>
      <tbody>
        <tr><td></td><td>17:39</td><td>Dep&oacute;sito de vendas</td><td>Venda Nitro</td><td>Dep&oacute;sito InfinitePay</td><td>+12,50</td></tr>
        <tr><td colspan="4"></td><td>Saldo do dia</td><td>+&nbsp;641,61</td></tr>
      </tbody>
    </table>
  </main></td></tr></tbody>
</table>
</body></html>
"""

EXTRATO_OFX = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX><BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS>
<STMTRS><CURDEF>BRL<BANKACCTFROM><BANKID>0001<ACCTID>16819007-2<ACCTTYPE>CHECKING</BANKACCTFROM>
<BANKTRANLIST><DTSTART>20260501<DTEND>20260531>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20260503085000<TRNAMT>60.00<FITID>FIT-1<NAME>Pix Natallia de Moura Feitosa<MEMO>Recebido</STMTTRN>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260503132400<TRNAMT>-1234.56<FITID>FIT-2<NAME>Pix Fornecedor Exemplo<MEMO>Enviado</STMTTRN>
<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20260530173900<TRNAMT>12.50<FITID>FIT-3<NAME>Vendas<MEMO>Deposito InfinitePay</STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>1839.01<DTASOF>20260531</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>
"""

# No XML de vendas cada <sale> tem um único filho cujo nome concatena os
# cabeçalhos e cujo texto é a linha CSV, com os valores em aspas duplicadas.
_TAG_VENDAS = (
	"data_e_hora_meio_meio_meio_bandeira_meio_parcelas_tipo_origem_tipo_dados_adicionais"
	"_identificador_status_valor_r_l_quido_r_taxa_aplicada_valor_r_taxa_aplicada_aplicada"
	"_plano_nsu_origem_nome"
)

# Cada item é uma linha de CSV só, quebrada em duas partes por causa do tamanho —
# daí a concatenação explícita com `+`, para não parecer vírgula esquecida.
_LINHAS_VENDAS = [
	"30/05/2026 17:39,Crédito,mastercard,À Vista,Maquininha,NS: PB1F252H77225,374112,Aprovada,"
	+ '""13,30"",""12,50"",""\'- 0,80"",6.01,Nitro,SPB1F252H7722521900320260530170009,""""',
	"30/05/2026 17:46,Dinheiro,money,À Vista,Maquininha,NS: PB1F252H77225,85811635,Aprovada,"
	+ '""5,00"",""5,00"",""0,00"",0,Outro,"""",""""',
	"30/05/2026 17:49,Pix,Pix,À Vista,Maquininha,NS: PB1F252H77225,E607469482026,Aprovada,"
	+ '""26,50"",""26,50"",""0,00"",0,Outro,2189843481,MARCELO ALVES BARBOSA',
	"29/05/2026 10:00,Crédito,visa,À Vista,Maquininha,NS: PB1F252H77225,999111,Negada,"
	+ '""99,00"",""99,00"",""0,00"",0,Nitro,SPB-NEGADA,""""',
]

VENDAS_XML = (
	'<?xml version="1.0" encoding="UTF-8"?>\n<sales_report>\n'
	+ "\n".join(
		f"  <sale>\n    <{_TAG_VENDAS}>{linha}</{_TAG_VENDAS}>\n  </sale>" for linha in _LINHAS_VENDAS
	)
	+ "\n</sales_report>\n"
)

RECEBIMENTOS_CSV = (
	"Infinite ID;Origem;Data da Venda;Autorização;Bandeira;Tipo;Valor (R$);Total de parcelas;"
	"Nº da Parcela;Valor da parcela (R$);Líquido (R$);Recebido (R$);Status;Data do Depósito;"
	"Número único de liquidação (NuLiquid);Antecipada\n"
	"SPB1F252H7722521900320260530170009;Maquininha;30/05/2026 17h39;374112;Mastercard;Crédito;"
	"13.3;1;1;13.3;12.5;12.5;Depositado;30/05/2026;734914465;Sim\n"
)

RECEBIMENTOS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<transaction_payments>
  <transaction>
    <infinite_id>SPB1F252H7722521900320260530170009</infinite_id>
    <origem>Maquininha</origem>
    <data_da_venda>30/05/2026 17h39</data_da_venda>
    <autoriza_o>374112</autoriza_o>
    <bandeira>Mastercard</bandeira>
    <tipo>Crédito</tipo>
    <valor_r>13.3</valor_r>
    <total_de_parcelas>1</total_de_parcelas>
    <n_da_parcela>1</n_da_parcela>
    <valor_da_parcela_r>13.3</valor_da_parcela_r>
    <l_quido_r>12.5</l_quido_r>
    <recebido_r>12.5</recebido_r>
    <status>Depositado</status>
    <data_do_dep_sito>30/05/2026</data_do_dep_sito>
    <n_mero_nico_de_liquida_o_nuliquid>734914465</n_mero_nico_de_liquida_o_nuliquid>
    <antecipada>Sim</antecipada>
  </transaction>
</transaction_payments>
"""

COMPROVANTE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<proof_of_transfer>
  <generated_at>2026-06-06T10:36:46-03:00</generated_at>
  <merchant><name>GRUPO ESCOTEIRO PROFESSORA INAH DE MELO N 147.</name></merchant>
  <period><start_date>2026-05-01</start_date><end_date>2026-05-31</end_date></period>
  <transfers>
    <transfer>
      <settlement_method>nitro_settlement</settlement_method>
      <transactions>
        <transaction>
          <nsu>SPB1F252H7722521900320260530170009</nsu>
          <capture_method>Maquininha</capture_method>
          <transaction_date>2026-05-30 17:39:13</transaction_date>
          <card_brand>mastercard</card_brand>
          <payment_method>credit</payment_method>
          <amount>13,30</amount>
          <installments>1</installments>
          <installment_number>1</installment_number>
          <net_amount>12,50</net_amount>
          <receivable_amount>12,50</receivable_amount>
          <status>Depositado</status>
          <payment_date>2026-05-30</payment_date>
          <cip_liquidation_id>734914465</cip_liquidation_id>
          <anticipated>true</anticipated>
        </transaction>
      </transactions>
    </transfer>
  </transfers>
</proof_of_transfer>
"""


# Fixa o fuso do site: um site de teste recém-criado não tem `time_zone` definido.
_FUSO_DO_SITE = patch("frappe.utils.data.get_system_timezone", new=lambda: "America/Sao_Paulo")


def _arquivo(conteudo: str, sufixo: str) -> str:
	fd, caminho = tempfile.mkstemp(suffix=sufixo)
	with os.fdopen(fd, "w", encoding="utf-8") as f:
		f.write(conteudo)
	return caminho


class TestInfinitepayImport(FrappeTestCase):
	def setUp(self):
		self._temporarios = []

	def tearDown(self):
		for caminho in self._temporarios:
			try:
				os.remove(caminho)
			except OSError:
				pass

	def arquivo(self, conteudo: str, sufixo: str) -> str:
		caminho = _arquivo(conteudo, sufixo)
		self._temporarios.append(caminho)
		return caminho

	# ------------------------------------------------------------------
	# Detecção de formato

	def test_detecta_formato_pelo_conteudo_e_nao_pela_extensao(self):
		# A Infinitepay entrega o relatório HTML com extensão .ofx.
		self.assertEqual(_detect_format(self.arquivo(EXTRATO_HTML, ".ofx")), FORMATO_HTML)
		self.assertEqual(_detect_format(self.arquivo(EXTRATO_OFX, ".ofx")), FORMATO_OFX)
		self.assertEqual(_detect_format(self.arquivo(VENDAS_XML, ".txt")), FORMATO_XML)
		self.assertEqual(_detect_format(self.arquivo(RECEBIMENTOS_CSV, ".csv")), FORMATO_CSV)

	# ------------------------------------------------------------------
	# Extrato

	def test_extrato_html(self):
		df = get_infinitepay_bank_statement_df(self.arquivo(EXTRATO_HTML, ".ofx"))

		# A linha "Saldo do dia" não é lançamento.
		self.assertEqual(len(df), 4)

		primeira = df.iloc[0]
		self.assertEqual(str(primeira["date"]), "2026-05-03 08:50:00")
		self.assertEqual(primeira["value"], 60.0)
		self.assertEqual(primeira["type"], "credit")
		self.assertEqual(primeira["transaction_type"], "PIX")
		self.assertEqual(primeira["name"], "Pix Natallia de Moura Feitosa")
		self.assertEqual(primeira["memo"], "Recebido")

		debito = df[df["type"] == "debit"].iloc[0]
		self.assertEqual(debito["value"], -1234.56)
		self.assertEqual(str(debito["date"]), "2026-05-03 13:24:00")

		venda = df.iloc[3]
		self.assertEqual(str(venda["date"]), "2026-05-30 17:39:00")
		self.assertEqual(venda["transaction_type"], "Depósito de vendas")

	def test_extrato_html_gera_ids_estaveis_e_unicos(self):
		caminho = self.arquivo(EXTRATO_HTML, ".ofx")
		df1 = get_infinitepay_bank_statement_df(caminho)
		df2 = get_infinitepay_bank_statement_df(caminho)

		# Lançamentos idênticos no mesmo minuto não podem colidir...
		self.assertEqual(df1["fitid"].nunique(), len(df1))
		# ...e reimportar o mesmo arquivo tem que repetir os mesmos ids.
		self.assertEqual(list(df1["fitid"]), list(df2["fitid"]))

	def test_extrato_ofx_continua_funcionando(self):
		df = get_infinitepay_bank_statement_df(self.arquivo(EXTRATO_OFX, ".ofx"))

		self.assertEqual(len(df), 3)
		self.assertEqual(list(df["fitid"]), ["FIT-1", "FIT-2", "FIT-3"])
		self.assertEqual(list(df["transaction_type"]), ["PIX", "PIX", "Depósito de vendas"])
		self.assertEqual(float(df.iloc[1]["value"]), -1234.56)

	def _datas_do_ofx(
		self, sufixo_fuso: str, horarios=("20260503085000", "20260503132400", "20260530173900")
	):
		"""Datas lidas do extrato OFX com os horários e o fuso informados."""
		ofx = EXTRATO_OFX
		originais = ("20260503085000", "20260503132400", "20260530173900")
		for original, horario in zip(originais, horarios, strict=True):
			ofx = ofx.replace(f"<DTPOSTED>{original}<", f"<DTPOSTED>{horario}{sufixo_fuso}<")
		df = get_infinitepay_bank_statement_df(self.arquivo(ofx, ".ofx"))
		return [str(data) for data in df["date"]]

	@_FUSO_DO_SITE
	def test_extrato_ofx_com_e_sem_fuso_declarado_sai_em_hora_local(self):
		esperado = ["2026-05-03 08:50:00", "2026-05-03 13:24:00", "2026-05-30 17:39:00"]

		# Sem fuso o arquivo já traz a hora local, e nada é convertido.
		self.assertEqual(self._datas_do_ofx(""), esperado)
		# Com fuso, o mesmo instante sai na hora local, qualquer que seja a grafia.
		for fuso in ("[-3:BRT]", ".000[-3:BRT]", "[-03:BRT]", "[-3]", "[-3:America/Sao_Paulo]"):
			with self.subTest(fuso=fuso):
				self.assertEqual(self._datas_do_ofx(fuso), esperado)
		em_utc = ("20260503115000", "20260503162400", "20260530203900")
		for fuso in ("[0:GMT]", "[+0:UTC]", "[0]"):
			with self.subTest(fuso=fuso):
				self.assertEqual(self._datas_do_ofx(fuso, em_utc), esperado)

	@_FUSO_DO_SITE
	def test_extrato_ofx_com_fuso_nao_muda_o_dia(self):
		# 22h30 locais são 01h30 UTC do dia seguinte: era o caso em que a própria
		# data da transação saía errada, não só a hora.
		noite = ("20260531013000", "20260531013000", "20260531013000")
		self.assertEqual(self._datas_do_ofx("[0:GMT]", noite), ["2026-05-30 22:30:00"] * 3)
		# Data sem hora não tem o que converter.
		so_data = ("20260530",) * 3
		for fuso in ("[0:GMT]", "[-3:BRT]"):
			with self.subTest(fuso=fuso):
				self.assertEqual(self._datas_do_ofx(fuso, so_data), ["2026-05-30 00:00:00"] * 3)

	@_FUSO_DO_SITE
	def test_origem_venda_do_pix_nos_formatos_do_ofx(self):
		"""Regressão: com o Pix 3 h à frente, nenhuma venda caía na tolerância de
		horário e `origem_venda` ficava vazia. O OFX sem fuso declarado já veio em hora
		local (até novembro/2026) e em UTC (desde dezembro/2026)."""
		df_vendas = get_infinitepay_sales_df(self.arquivo(VENDAS_XML, ".xml"))
		df_recebimentos = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_XML, ".xml"))
		# O Pix de R$ 26,50 e o cartão de R$ 12,50 do relatório foram às 17:49 e 17:39.
		pix_original = "<DTPOSTED>20260503085000<TRNAMT>60.00<"
		cartao_original = "<DTPOSTED>20260530173900<"
		self.assertIn(pix_original, EXTRATO_OFX)
		self.assertIn(cartao_original, EXTRATO_OFX)

		for pix, cartao in (
			("20260530174912", "20260530173900"),
			("20260530204912", "20260530203900"),
			("20260530174912[-3:BRT]", "20260530173900[-3:BRT]"),
			("20260530204912[0:GMT]", "20260530203900[0:GMT]"),
		):
			with self.subTest(dtposted=pix):
				ofx = EXTRATO_OFX.replace(pix_original, f"<DTPOSTED>{pix}<TRNAMT>26.50<").replace(
					cartao_original, f"<DTPOSTED>{cartao}<"
				)
				df_extrato = get_infinitepay_bank_statement_df(self.arquivo(ofx, ".ofx"), df_sales=df_vendas)
				self.assertFalse(df_extrato.attrs["fuso_indeterminado"])
				self.assertEqual(str(df_extrato.iloc[2]["date"]), "2026-05-30 17:39:00")

				df = bank_reconcilliation(df_extrato, df_recebimentos, df_vendas)
				linha = df[df["infinite_id"] == "FIT-1"].iloc[0]
				self.assertEqual(linha["origem_venda"], "Maquininha")
				self.assertEqual(str(linha["data_hora"]), "2026-05-30 17:49:12")
				self.assertEqual(str(linha["data_deposito"]), "2026-05-30 17:49:12")

	@_FUSO_DO_SITE
	def test_ofx_sem_fuso_a_maioria_das_vendas_decide(self):
		"""Uma venda de mesmo valor 3 h antes ou depois, coincidência comum em cantina,
		não pode virar a leitura do arquivo inteiro."""
		vendas = pd.DataFrame(
			[
				("2026-05-03 08:50", 60.0),
				("2026-05-30 17:39", 12.5),
				("2026-05-30 14:39", 12.5),
			],
			columns=["data_hora", "valor_liquido"],
		)
		df = get_infinitepay_bank_statement_df(self.arquivo(EXTRATO_OFX, ".ofx"), df_sales=vendas)
		self.assertEqual(str(df.iloc[0]["date"]), "2026-05-03 08:50:00")

		em_utc = EXTRATO_OFX.replace("20260503085000", "20260503115000").replace(
			"20260530173900", "20260530203900"
		)
		vendas.loc[2, "data_hora"] = "2026-05-30 20:39"
		df = get_infinitepay_bank_statement_df(self.arquivo(em_utc, ".ofx"), df_sales=vendas)
		self.assertEqual(str(df.iloc[0]["date"]), "2026-05-03 08:50:00")
		self.assertEqual(str(df.iloc[2]["date"]), "2026-05-30 17:39:00")

	@_FUSO_DO_SITE
	def test_ofx_sem_fuso_e_sem_vendas_usa_a_hora_de_geracao(self):
		def ler(dtserver):
			signon = f"<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>{dtserver}<LANGUAGE>POR</SONRS></SIGNONMSGSRSV1>"
			return get_infinitepay_bank_statement_df(
				self.arquivo(EXTRATO_OFX.replace("<OFX>", signon), ".ofx")
			)

		# Gerado às 15h (18h UTC): um lançamento às 17h39 só existe se estiver em UTC.
		df = ler("20260530180000")
		self.assertEqual(str(df.iloc[2]["date"]), "2026-05-30 14:39:00")
		self.assertFalse(df.attrs["fuso_indeterminado"])

		# Gerado no dia seguinte: nada decide, e o horário fica como está no arquivo.
		df = ler("20260531180000")
		self.assertEqual(str(df.iloc[2]["date"]), "2026-05-30 17:39:00")
		self.assertTrue(df.attrs["fuso_indeterminado"])

	def test_get_transaction_type_reconhece_venda_nitro(self):
		# A Infinitepay nomeia o lançamento de liquidação de cartão "Venda Nitro" no
		# extrato (não o literal "Vendas"). Sem esse reconhecimento a linha caía em
		# "Outro", passava pelo filtro de `bank_reconcilliation` e duplicava a mesma
		# venda que já entra pelo relatório de vendas.
		self.assertEqual(_get_transaction_type("Venda Nitro"), "Depósito de vendas")
		self.assertEqual(_get_transaction_type("Vendas"), "Depósito de vendas")
		self.assertEqual(_get_transaction_type("Pix Fulano"), "PIX")
		self.assertEqual(_get_transaction_type("Tarifa mensal"), "Outro")

	def test_venda_nitro_no_extrato_nao_duplica_a_venda(self):
		"""Regressão: a liquidação de cartão no extrato, nomeada 'Venda Nitro' pela
		Infinitepay (não o literal 'Vendas'), não pode duplicar a mesma venda que já
		chega pelo relatório de vendas."""
		ofx_com_venda_nitro = EXTRATO_OFX.replace(
			"<FITID>FIT-3<NAME>Vendas<MEMO>", "<FITID>FIT-3<NAME>Venda Nitro<MEMO>"
		)
		df_extrato = get_infinitepay_bank_statement_df(self.arquivo(ofx_com_venda_nitro, ".ofx"))
		self.assertEqual(list(df_extrato["transaction_type"]), ["PIX", "PIX", "Depósito de vendas"])

		df_vendas = get_infinitepay_sales_df(self.arquivo(VENDAS_XML, ".xml"))
		df_recebimentos = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_XML, ".xml"))

		df = bank_reconcilliation(df_extrato, df_recebimentos, df_vendas)

		# A venda de cartão entra uma única vez (pelo relatório de vendas); a linha
		# "Venda Nitro" do extrato fica de fora, pois já é a mesma venda.
		vendas_cartao = df[df["valor_liquido"] == 12.50]
		self.assertEqual(len(vendas_cartao), 1)
		self.assertEqual(vendas_cartao.iloc[0]["infinite_id"], "SPB1F252H7722521900320260530170009")

	def test_extrato_em_formato_invalido_falha_com_mensagem(self):
		with self.assertRaises(ValueError):
			get_infinitepay_bank_statement_df(self.arquivo("a;b;c\n1;2;3\n", ".csv"))

	# ------------------------------------------------------------------
	# Vendas

	def test_vendas_xml(self):
		df = get_infinitepay_sales_df(self.arquivo(VENDAS_XML, ".xml"))

		# A venda negada é descartada.
		self.assertEqual(len(df), 3)

		cartao = df[df["meio_meio"] == "Crédito"].iloc[0]
		self.assertEqual(str(cartao["data_hora"]), "2026-05-30 17:39:00")
		self.assertEqual(cartao["valor"], 13.30)
		self.assertEqual(cartao["valor_liquido"], 12.50)
		self.assertAlmostEqual(cartao["taxa_aplicada"], 0.80, places=2)
		self.assertEqual(cartao["infinite_id"], "SPB1F252H7722521900320260530170009")

		pix = df[df["meio_meio"] == "Pix"].iloc[0]
		self.assertEqual(pix["valor"], 26.50)
		self.assertEqual(pix["origem_nome"], "MARCELO ALVES BARBOSA")

	def test_vendas_xml_em_dinheiro_recebe_id_sintetico(self):
		df = get_infinitepay_sales_df(self.arquivo(VENDAS_XML, ".xml"))
		dinheiro = df[df["meio_meio"] == "Dinheiro"].iloc[0]
		self.assertTrue(dinheiro["infinite_id"].startswith("infinitepay-dinheiro-"))

	def test_vendas_xml_com_colunas_faltando_falha(self):
		xml = (
			'<?xml version="1.0" encoding="UTF-8"?><sales_report><sale>'
			f"<{_TAG_VENDAS}>30/05/2026 17:39,Crédito,mastercard</{_TAG_VENDAS}>"
			"</sale></sales_report>"
		)
		with self.assertRaises(ValueError):
			get_infinitepay_sales_df(self.arquivo(xml, ".xml"))

	# ------------------------------------------------------------------
	# Recebimentos

	def test_recebimentos_xml_equivale_ao_csv(self):
		df_csv = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_CSV, ".csv"))
		df_xml = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_XML, ".xml"))

		self.assertEqual(len(df_csv), len(df_xml))
		for coluna in df_csv.columns:
			self.assertEqual(
				str(df_csv.iloc[0][coluna]),
				str(df_xml.iloc[0][coluna]),
				msg=f"coluna divergente: {coluna}",
			)

	def test_recebimentos_xml_campos(self):
		df = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_XML, ".xml"))
		linha = df.iloc[0]

		self.assertEqual(linha["infinite_id"], "SPB1F252H7722521900320260530170009")
		self.assertEqual(str(linha["data_venda"]), "2026-05-30 17:39:00")
		self.assertEqual(str(linha["data_deposito"]), "2026-05-30")
		self.assertEqual(linha["valor"], 13.3)
		self.assertEqual(linha["valor_parcela_liquido"], 12.5)
		self.assertEqual(int(linha["total_parcelas"]), 1)
		self.assertEqual(str(linha["numero_liquidacao"]), "734914465")
		self.assertEqual(linha["antecipada"], "Sim")

	def test_comprovante_de_transferencia_xml(self):
		df = get_infinitepay_receipts_df(self.arquivo(COMPROVANTE_XML, ".xml"))
		linha = df.iloc[0]

		self.assertEqual(len(df), 1)
		self.assertEqual(linha["infinite_id"], "SPB1F252H7722521900320260530170009")
		self.assertEqual(str(linha["data_venda"]), "2026-05-30 17:39:00")
		self.assertEqual(str(linha["data_deposito"]), "2026-05-30")
		self.assertEqual(linha["bandeira"], "Mastercard")
		self.assertEqual(linha["tipo"], "Crédito")
		self.assertEqual(linha["valor"], 13.30)
		self.assertEqual(linha["valor_parcela_liquido"], 12.50)
		self.assertEqual(str(linha["numero_liquidacao"]), "734914465")
		self.assertEqual(linha["antecipada"], "Sim")

	def test_xml_de_recebimentos_desconhecido_falha(self):
		with self.assertRaises(ValueError):
			get_infinitepay_receipts_df(self.arquivo("<algo_outro/>", ".xml"))

	# ------------------------------------------------------------------
	# Conciliação ponta a ponta

	def test_conciliacao_com_os_formatos_novos(self):
		df_extrato = get_infinitepay_bank_statement_df(self.arquivo(EXTRATO_HTML, ".ofx"))
		df_vendas = get_infinitepay_sales_df(self.arquivo(VENDAS_XML, ".xml"))
		df_recebimentos = get_infinitepay_receipts_df(self.arquivo(RECEBIMENTOS_XML, ".xml"))

		df = bank_reconcilliation(df_extrato, df_recebimentos, df_vendas)

		# Do extrato entram os 3 Pix (o depósito de vendas fica de fora, pois vem
		# do relatório de vendas); das vendas entram cartão e dinheiro.
		self.assertEqual(len(df), 5)
		self.assertEqual(sorted(df["tipo_origem"].unique()), ["Débito na conta", "Maquininha"])

		cartao = df[df["infinite_id"] == "SPB1F252H7722521900320260530170009"].iloc[0]
		self.assertEqual(cartao["valor_liquido"], 12.50)
		self.assertEqual(str(cartao["data_deposito"]), "2026-05-30")
		self.assertEqual(str(cartao["num_liquidacao"]), "734914465")

		enviado = df[df["valor_liquido"] < 0].iloc[0]
		self.assertEqual(
			enviado["origem_nome"], "GRUPO ESCOTEIRO PROFESSORA INAH DE MELO N 147. - INFINITEPAY"
		)

		# A origem da venda acompanha o cartão; os Pix do extrato não têm venda
		# correspondente no relatório e o débito nunca tem.
		self.assertEqual(cartao["origem_venda"], "Maquininha")
		self.assertTrue(df[df["meio_meio"] == "PIX"]["origem_venda"].isna().all())

	def test_origem_venda_do_pix_vem_da_venda_correspondente(self):
		extrato = pd.DataFrame(
			[
				# O extrato registra o Pix segundos depois; a venda vem no minuto.
				{"date": datetime(2026, 6, 29, 20, 47, 59), "value": 70.0, "name": "Pix TÁCILA MUNIZ"},
				# Mesmo minuto e valor para duas pessoas: desempata pelo nome.
				{"date": datetime(2026, 6, 30, 9, 43, 10), "value": 60.0, "name": "Pix Hana Daher"},
				{"date": datetime(2026, 6, 30, 9, 43, 20), "value": 60.0, "name": "Pix Karen Fernandes"},
				# Sem venda do mesmo valor perto do horário.
				{"date": datetime(2026, 6, 30, 12, 0, 0), "value": 35.0, "name": "Pix Sem Venda"},
			]
		)
		vendas = pd.DataFrame(
			[
				("2026-06-29 20:48", "Pix", 70.0, "Tacila Muniz", "Link Integrado"),
				("2026-06-30 09:43", "Pix", 60.0, "KAREN FERNANDES", "Maquininha"),
				("2026-06-30 09:43", "Pix", 60.0, "HANA DAHER", "Gestão de Cobrança"),
				("2026-06-30 12:10", "Pix", 35.0, "Sem Venda", "Maquininha"),
				("2026-06-30 12:00", "Crédito", 35.0, "Sem Venda", "Maquininha"),
			],
			columns=["data_hora", "meio_meio", "valor", "origem_nome", "tipo_origem"],
		)

		origens = _origem_venda_dos_pix(extrato, vendas)

		self.assertEqual(origens.iloc[:3].tolist(), ["Link Integrado", "Gestão de Cobrança", "Maquininha"])
		self.assertTrue(pd.isna(origens.iloc[3]))

	# ------------------------------------------------------------------
	# Identificação do tipo de anexo (usada pela importação via e-mail, que não
	# pode confiar no nome do arquivo)

	def test_identifica_extrato_html_e_ofx(self):
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(EXTRATO_HTML, ".ofx")), TIPO_EXTRATO)
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(EXTRATO_OFX, ".ofx")), TIPO_EXTRATO)

	def test_identifica_vendas_xml_e_csv(self):
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(VENDAS_XML, ".xml")), TIPO_VENDAS)
		csv_vendas_legado = ",".join(
			[
				"Data e Hora",
				"Meio (Meio)",
				"Meio (Bandeira)",
				"Meio (Parcelas)",
				"Tipo (Origem)",
				"Status",
				"Valor (R$)",
				"NSU",
			]
		)
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(csv_vendas_legado, ".csv")), TIPO_VENDAS)

	def test_identifica_recebimentos_xml_e_csv(self):
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(RECEBIMENTOS_XML, ".xml")), TIPO_RECEBIMENTOS)
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(COMPROVANTE_XML, ".xml")), TIPO_RECEBIMENTOS)
		self.assertEqual(identificar_tipo_arquivo(self.arquivo(RECEBIMENTOS_CSV, ".csv")), TIPO_RECEBIMENTOS)

	def test_identifica_arquivo_desconhecido_como_none(self):
		self.assertIsNone(identificar_tipo_arquivo(self.arquivo("<algo_outro/>", ".xml")))
		self.assertIsNone(identificar_tipo_arquivo(self.arquivo("<nao e xml valido", ".xml")))
		# Texto solto sem cara de CSV de relatório (poucas colunas) não deve ser
		# classificado por eliminação — evita que um anexo qualquer no mesmo
		# e-mail (ex.: assinatura, logo) roube o lugar do relatório de verdade.
		self.assertIsNone(identificar_tipo_arquivo(self.arquivo("não é um relatório Infinitepay", ".txt")))


class TestReconciliarEInserirInfinitepay(FrappeTestCase):
	"""`reconciliar_e_inserir_infinitepay` é o núcleo reaproveitado pelo upload manual
	(`process_uploaded_files`) e pela importação automática via e-mail."""

	def setUp(self):
		self._temporarios = []
		# O extrato geral aponta para a instituição e a carteira Infinitepay; sem
		# elas toda linha do geral falha no Link e só conta como erro.
		if not frappe.db.exists("Instituicao Financeira", "Infinitepay"):
			frappe.get_doc({"doctype": "Instituicao Financeira", "nome": "Infinitepay", "ativa": 1}).insert(
				ignore_permissions=True
			)
		if not frappe.db.exists("Carteira", "Infinitepay"):
			frappe.get_doc(
				{
					"doctype": "Carteira",
					"nome": "Infinitepay",
					"instituicao_financeira": "Infinitepay",
					"ativa": 1,
					"saldo_inicial": 0,
				}
			).insert(ignore_permissions=True)

	def tearDown(self):
		for caminho in self._temporarios:
			try:
				os.remove(caminho)
			except OSError:
				pass

	def arquivo(self, conteudo: str, sufixo: str) -> str:
		caminho = _arquivo(conteudo, sufixo)
		self._temporarios.append(caminho)
		return caminho

	@_FUSO_DO_SITE
	def test_ofx_em_utc_sem_fuso_grava_hora_local(self):
		ofx = (
			EXTRATO_OFX.replace("FIT-", "FIT-UTC-")
			.replace("<DTPOSTED>20260503085000<TRNAMT>60.00<", "<DTPOSTED>20260530204912<TRNAMT>26.50<")
			.replace("<DTPOSTED>20260503132400<", "<DTPOSTED>20260531013000<")
			.replace("<DTPOSTED>20260530173900<", "<DTPOSTED>20260530203900<")
		)
		resultado = reconciliar_e_inserir_infinitepay(
			self.arquivo(ofx, ".ofx"),
			self.arquivo(VENDAS_XML, ".xml"),
			self.arquivo(RECEBIMENTOS_XML, ".xml"),
		)
		self.assertNotIn("Atenção", resultado["summary_text"])

		campos = ["timestamp_transacao", "data_transacao", "data_deposito", "origem_venda"]
		pix = frappe.db.get_value("Transacao Extrato Geral", {"id": "FIT-UTC-1"}, campos, as_dict=True)
		self.assertEqual(str(pix.timestamp_transacao), "2026-05-30 17:49:12")
		self.assertEqual(str(pix.data_transacao), "2026-05-30")
		self.assertTrue(str(pix.data_deposito).startswith("2026-05-30"))
		self.assertEqual(pix.origem_venda, "Maquininha")
		# 01h30 UTC do dia 31 ainda é dia 30 no site.
		enviado = frappe.db.get_value("Transacao Extrato Geral", {"id": "FIT-UTC-2"}, campos, as_dict=True)
		self.assertEqual(str(enviado.timestamp_transacao), "2026-05-30 22:30:00")
		self.assertEqual(str(enviado.data_transacao), "2026-05-30")

	def test_insere_as_tres_tabelas_de_origem_e_e_idempotente(self):
		extrato = self.arquivo(EXTRATO_HTML, ".ofx")
		vendas = self.arquivo(VENDAS_XML, ".xml")
		recebimentos = self.arquivo(RECEBIMENTOS_XML, ".xml")

		primeiro = reconciliar_e_inserir_infinitepay(extrato, vendas, recebimentos)
		self.assertIsNotNone(primeiro["stats"])
		# 4 lançamentos no extrato, 3 vendas aprovadas (a "Negada" é descartada) e
		# 1 recebimento — ver `test_conciliacao_com_os_formatos_novos` acima.
		self.assertEqual(
			primeiro["stats"]["extrato"], {"total": 4, "inserted": 4, "skipped_exist": 0, "failed": 0}
		)
		self.assertEqual(
			primeiro["stats"]["vendas"], {"total": 3, "inserted": 3, "skipped_exist": 0, "failed": 0}
		)
		self.assertEqual(
			primeiro["stats"]["recebimentos"], {"total": 1, "inserted": 1, "skipped_exist": 0, "failed": 0}
		)
		self.assertEqual(primeiro["stats"]["geral"]["total"], 5)

		# Reimportar os mesmos 3 arquivos não duplica nada.
		segundo = reconciliar_e_inserir_infinitepay(extrato, vendas, recebimentos)
		self.assertEqual(segundo["stats"]["extrato"]["skipped_exist"], 4)
		self.assertEqual(segundo["stats"]["vendas"]["skipped_exist"], 3)
		self.assertEqual(segundo["stats"]["recebimentos"]["skipped_exist"], 1)
		self.assertEqual(segundo["stats"]["extrato"]["inserted"], 0)
		self.assertEqual(segundo["stats"]["vendas"]["inserted"], 0)
		self.assertEqual(segundo["stats"]["recebimentos"]["inserted"], 0)

	def test_reimportar_preenche_a_origem_da_venda_das_transacoes_existentes(self):
		extrato = self.arquivo(EXTRATO_HTML, ".ofx")
		vendas = self.arquivo(VENDAS_XML, ".xml")
		recebimentos = self.arquivo(RECEBIMENTOS_XML, ".xml")
		id_cartao = "SPB1F252H7722521900320260530170009"

		reconciliar_e_inserir_infinitepay(extrato, vendas, recebimentos)
		self.assertEqual(
			frappe.db.get_value("Transacao Extrato Geral", {"id": id_cartao}, "origem_venda"), "Maquininha"
		)

		# Simula uma transação importada antes de o campo existir.
		frappe.db.set_value("Transacao Extrato Geral", {"id": id_cartao}, "origem_venda", None)

		resultado = reconciliar_e_inserir_infinitepay(extrato, vendas, recebimentos)

		self.assertEqual(resultado["stats"]["geral"]["inserted"], 0)
		self.assertEqual(resultado["stats"]["geral"]["updated"], 1)
		self.assertEqual(
			frappe.db.get_value("Transacao Extrato Geral", {"id": id_cartao}, "origem_venda"), "Maquininha"
		)

	def test_reimportar_leva_o_deposito_liquidado_a_baixa_conciliada(self):
		arquivos = (
			self.arquivo(EXTRATO_HTML, ".ofx"),
			self.arquivo(VENDAS_XML, ".xml"),
			self.arquivo(RECEBIMENTOS_XML, ".xml"),
		)
		id_cartao = "SPB1F252H7722521900320260530170009"
		reconciliar_e_inserir_infinitepay(*arquivos)
		# Primeira importação feita antes da liquidação: venda e recebimento sem data.
		venda = frappe.db.get_value("Transacao Extrato Geral", {"id": id_cartao})
		frappe.db.set_value("Transacao Extrato Geral", venda, "data_deposito", None)
		frappe.db.set_value(
			"Transacao Infinitepay recebimento", {"infinite_id": id_cartao}, "data_deposito", None
		)
		baixa = frappe.get_doc(
			{
				"doctype": "Transacao Extrato Geral",
				"id": "COBIP-teste-liquidacao",
				"debito_credito": "Crédito",
				"valor": 13.3,
				"data_transacao": "2026-05-30",
			}
		).insert(ignore_permissions=True)
		vincular_par(venda, baixa.name, manter="planilha", ignore_permissions=True)
		self.assertIsNone(frappe.db.get_value("Transacao Extrato Geral", baixa.name, "data_deposito"))

		reconciliar_e_inserir_infinitepay(*arquivos)

		for nome in (venda, baixa.name):
			self.assertEqual(
				str(frappe.db.get_value("Transacao Extrato Geral", nome, "data_deposito")),
				"2026-05-30 00:00:00",
			)

	def test_formato_invalido_devolve_erro_sem_lancar_excecao(self):
		resultado = reconciliar_e_inserir_infinitepay(
			self.arquivo("não é um extrato", ".ofx"),
			self.arquivo(VENDAS_XML, ".xml"),
			self.arquivo(RECEBIMENTOS_XML, ".xml"),
		)
		self.assertIsNone(resultado["stats"])
		self.assertIn("Erro ao processar arquivos", resultado["summary_text"])
