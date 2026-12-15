# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and contributors
# For license information, please see license.txt

"""Ofícios: redação sem banco. Destinatário, público por faixa etária, datas e a varredura
de todos os modelos (vazios e preenchidos, com e sem atividade) atrás de texto quebrado."""

import re
from unittest import TestCase

from gris.api.oficios import composicao, modelos, publico, redacao
from gris.api.oficios.destinatario import Destinatario

UEL = {
	"nome": "Grupo Escoteiro Exemplo",
	"numeral": "000",
	"cidade": "Cidade Exemplo",
	"cidade_uf": "Cidade Exemplo \u2013 SP",
	"cnpj": "00.000.000/0001-00",
	"endereco": "Rua Exemplo, 100",
	"dados": "",
}
CONFIG = {
	"apresentacao_completa": "O Grupo Escoteiro Exemplo é uma associação sem fins lucrativos que atua desde 1961.",
	"apresentacao_resumida": "O Grupo Escoteiro Exemplo atua com crianças e jovens desde 1961.",
	"encerramento_padrao": "Atenciosamente,",
}
FATOS = {
	"atividade": "Acampamento de Outono",
	"descricao": "",
	"quando": "de 16 a 18 de abril de 2027, com início às 8h e término às 16h",
	"data": "2027-04-16",
	"data_fim": "2027-04-18",
	"hora_inicio": "8h",
	"hora_fim": "16h",
	"local": "Sítio Exemplo, Estrada do Exemplo, km 12",
	"qtd_jovens": "32",
	"qtd_adultos": "8",
	"qtd_total": "40",
	"publico": "crianças e jovens de 6,5 a 14 anos",
	"responsavel": "Marina Exemplo, telefone (11) 90000-0000",
	"fonte_da_contagem": "lista",
}
DEST_COMPLETO = {
	"nome": "Ana Exemplo",
	"tratamento": "Senhora",
	"cargo": "Comandante",
	"setor": "Seção de Prevenção",
	"entidade": "Grupamento de Bombeiros Exemplo",
}
SIGNATARIO = [{"associado": "", "nome": "Carlos Exemplo", "cargo": "Diretor-Presidente"}]
# "Escoteiro" fica de fora: está no nome do grupo ("Grupo Escoteiro …").
SECOES = ("Alcateia", "Tropa", "Clã", "Lobinho", "Sênior", "Pioneiro", "Filhotes")

# Pontuação e restos que só aparecem quando uma oração perdeu o valor.
QUEBRAS = re.compile(r"\{|\}| ,| \.|\.\.(?!\.)|,,|, \.|de \.|\bNone\b|\(\)|“”|: \.|\s{3,}")

VALORES = {
	"linha": "valor de exemplo sobre {chave}",
	"texto": "um texto de exemplo sobre {chave}",
	"numero": "12",
	"data": "2027-05-10",
	"hora": "09:30",
	"sim": "1",
}


def _rascunho(modelo, campos=None, dest=None, apresentacao=None, atividade=""):
	m = modelos.obter(modelo)
	return {
		"modelo": m.chave,
		"modo": composicao.ORIENTADO,
		"atividade": atividade,
		"apresentacao": apresentacao or m.apresentacao,
		"destinatario": dest if dest is not None else dict(DEST_COMPLETO),
		"campos": campos or {},
		"informacoes_adicionais": "",
		"corpo": "",
		"signatarios": SIGNATARIO,
	}


def _compor(modelo, fatos=None, **kw):
	return composicao.compor(_rascunho(modelo, **kw), fatos, UEL, CONFIG, data="2027-03-02")


def _preenchidos(modelo):
	# Cada campo com um valor próprio: valores iguais fariam parágrafos iguais de propósito.
	return {
		c.chave: VALORES[c.tipo].format(chave=c.chave.replace("_", " ")) for c in modelos.obter(modelo).campos
	}


def _texto(doc):
	return "\n".join(doc[k] for k in ("assunto", "enderecamento", "saudacao", "corpo", "encerramento"))


class TestDestinatario(TestCase):
	def test_so_pessoa(self):
		d = Destinatario.de({"nome": "Roberto Exemplo", "tratamento": "Senhor"})
		self.assertEqual(d.tipo, "pessoa")
		self.assertEqual(d.enderecamento(), "Ao Senhor\nRoberto Exemplo")
		self.assertEqual(d.saudacao(), "Prezado Senhor,")

	def test_so_entidade(self):
		d = Destinatario.de({"entidade": "Prefeitura de Cidade Exemplo", "setor": "Gabinete"})
		self.assertEqual(d.tipo, "entidade")
		self.assertEqual(d.enderecamento(), "Ao Gabinete\nPrefeitura de Cidade Exemplo")
		self.assertEqual(d.saudacao(), "Prezados,")
		self.assertEqual(d.tratamento_direto(), "esta instituição")

	def test_pessoa_e_entidade(self):
		d = Destinatario.de({"nome": "Ana Exemplo", "entidade": "UBS Exemplo"})
		self.assertEqual(d.tipo, "pessoa_entidade")
		self.assertEqual(d.enderecamento(), "Ana Exemplo\nUBS Exemplo")

	def test_pessoa_cargo_e_entidade(self):
		d = Destinatario.de(DEST_COMPLETO)
		self.assertEqual(d.tipo, "pessoa_cargo_entidade")
		self.assertEqual(
			d.enderecamento(),
			"À Senhora\nAna Exemplo\nComandante\nSeção de Prevenção \u2013 Grupamento de Bombeiros Exemplo",
		)
		self.assertEqual(d.saudacao(), "Senhora Comandante,")

	def test_genero_nunca_pelo_nome(self):
		# Sem pronome escolhido, a saudação fica neutra, seja qual for o nome.
		for nome in ("Maria Exemplo", "João Exemplo", "Alex Exemplo"):
			d = Destinatario.de({"nome": nome})
			self.assertEqual(d.saudacao(), f"Prezado(a) {nome},")
			self.assertNotIn("Senhor", d.enderecamento())

	def test_doutor(self):
		d = Destinatario.de({"nome": "José Exemplo", "tratamento": "Doutor", "entidade": "Hospital Exemplo"})
		self.assertEqual(d.saudacao(), "Prezado Doutor,")

	def test_vazio_nao_esta_preenchido(self):
		self.assertFalse(Destinatario.de({}).preenchido)


class TestPublico(TestCase):
	def test_faixas_vizinhas_se_juntam(self):
		self.assertEqual(
			publico.descricao_do_publico(["Lobinho", "Escoteiro"]), "crianças e jovens de 6,5 a 14 anos"
		)

	def test_faixas_separadas(self):
		texto = publico.descricao_do_publico(["Lobinho", "Sênior"])
		self.assertIn("6,5 a 10", texto)
		self.assertIn("15 a 17", texto)

	def test_so_criancas(self):
		self.assertEqual(publico.descricao_do_publico(["Filhotes"]), "crianças de 5 a 6,5 anos")

	def test_adultos_voluntarios(self):
		self.assertIn("adultos voluntários responsáveis", publico.adultos_com_quantidade(8))

	def test_secoes_viram_ramos_e_diretoria_vira_adultos(self):
		catalogo = [
			{"secao": "Alcateia Exemplo", "ramo": "Lobinho"},
			{"secao": "Tropa Exemplo", "ramo": "Escoteiro"},
			{"secao": "Diretoria", "ramo": ""},
		]
		ramos, adultos = publico.ramos_das_secoes(
			["Tropa Exemplo", "Alcateia Exemplo", "Diretoria"], catalogo
		)
		self.assertEqual(ramos, ["Lobinho", "Escoteiro"])
		self.assertTrue(adultos)


class TestDatas(TestCase):
	def test_um_dia(self):
		self.assertEqual(
			redacao.quando("2027-04-05 08:00:00", "2027-04-05 17:00:00", True),
			"no dia 5 de abril de 2027, das 8h às 17h",
		)

	def test_varios_dias(self):
		self.assertEqual(
			redacao.quando("2027-04-16 08:00:00", "2027-04-18 16:00:00", True),
			"de 16 a 18 de abril de 2027, com início às 8h e término às 16h",
		)


class TestComposicao(TestCase):
	def test_sem_atividade_nao_ha_paragrafo_de_atividade(self):
		doc = _compor("doacao", campos=_preenchidos("doacao"))
		self.assertNotIn("Acampamento", doc["corpo"])
		self.assertNotIn("[completar", _texto(doc))

	def test_com_atividade_os_fatos_entram_uma_vez(self):
		doc = _compor("corpo_de_bombeiros", fatos=FATOS, atividade="ATV")
		corpo = doc["corpo"]
		self.assertIn("Acampamento de Outono", corpo)
		self.assertEqual(corpo.count("16 a 18 de abril de 2027"), 1)
		self.assertEqual(corpo.count("Sítio Exemplo"), 1)
		self.assertIn("crianças e jovens de 6,5 a 14 anos", corpo)

	def test_nome_de_secao_nunca_aparece(self):
		for chave in (m.chave for m in modelos.MODELOS):
			corpo = _compor(chave, fatos=FATOS, atividade="ATV")["corpo"]
			for secao in SECOES:
				self.assertNotRegex(corpo, rf"\b{secao}\b", f"{chave}: seção {secao} no texto")

	def test_autoridade_sem_e_com_apoio(self):
		sem = _compor("seguranca_publica", fatos=FATOS, atividade="ATV")
		com = _compor(
			"seguranca_publica",
			fatos=FATOS,
			atividade="ATV",
			campos={"solicitar_apoio": "1", "apoio": "apoio de ronda no local"},
		)
		self.assertNotIn("solicitação de apoio", sem["assunto"])
		self.assertTrue(com["assunto"].endswith("e solicitação de apoio"))
		self.assertIn("apoio de ronda no local", com["corpo"])
		self.assertNotIn("apoio de ronda", sem["corpo"])

	def test_apoio_ligado_sem_dizer_o_que_segura_a_emissao(self):
		doc = _compor("corpo_de_bombeiros", fatos=FATOS, atividade="ATV", campos={"solicitar_apoio": "1"})
		self.assertTrue(doc["assunto"].endswith("e solicitação de apoio"))
		self.assertTrue(any("[completar" in f for f in composicao.pendencias(doc)))

	def test_tres_apresentacoes(self):
		completa = _compor("doacao", campos=_preenchidos("doacao"), apresentacao="Completa")["corpo"]
		resumida = _compor("doacao", campos=_preenchidos("doacao"), apresentacao="Resumida")["corpo"]
		sem = _compor("doacao", campos=_preenchidos("doacao"), apresentacao="Sem")["corpo"]
		self.assertTrue(completa.startswith(CONFIG["apresentacao_completa"]))
		self.assertTrue(resumida.startswith(CONFIG["apresentacao_resumida"]))
		self.assertNotIn("1961", sem)

	def test_generico_usa_o_texto_digitado(self):
		doc = _compor("generico", campos={"texto": "Primeiro parágrafo.\n\nSegundo parágrafo."})
		self.assertIn("Primeiro parágrafo.", doc["corpo"])
		self.assertIn("Segundo parágrafo.", doc["corpo"])

	def test_livre_mantem_o_texto_editado(self):
		r = _rascunho("doacao", campos=_preenchidos("doacao"))
		r.update(modo=composicao.LIVRE, corpo="Texto escrito à mão.")
		doc = composicao.compor(r, None, UEL, CONFIG, data="2027-03-02")
		self.assertEqual(doc["corpo"], "Texto escrito à mão.")
		self.assertTrue(doc["corpo_editado"])
		self.assertNotEqual(doc["corpo_sugerido"], doc["corpo"])

	def test_partes_personalizadas_ficam(self):
		r = _rascunho("doacao", campos=_preenchidos("doacao"))
		r.update(saudacao="Cara Ana,", saudacao_personalizado=1)
		doc = composicao.compor(r, None, UEL, CONFIG, data="2027-03-02")
		self.assertEqual(doc["saudacao"], "Cara Ana,")
		self.assertEqual(doc["sugeridos"]["saudacao"], "Senhora Comandante,")

	def test_pendencias_sem_destinatario_nem_signatario(self):
		r = _rascunho("doacao", campos=_preenchidos("doacao"), dest={})
		r["signatarios"] = []
		faltas = composicao.pendencias(composicao.compor(r, None, UEL, CONFIG))
		self.assertTrue(any("destinatário" in f for f in faltas))
		self.assertTrue(any("signatário" in f for f in faltas))


class TestVarreduraDosModelos(TestCase):
	"""Todos os modelos, de quatro jeitos: nenhuma frase quebrada, nenhuma repetida."""

	def _conferir(self, chave, doc, preenchido):
		texto = _texto(doc)
		self.assertIsNone(
			QUEBRAS.search(doc["corpo"]), f"{chave}: {QUEBRAS.search(doc['corpo'])!r} em\n{doc['corpo']}"
		)
		self.assertNotIn("{", texto)
		paragrafos = [p.strip() for p in doc["corpo"].split("\n\n") if p.strip()]
		self.assertEqual(len(paragrafos), len(set(paragrafos)), f"{chave}: parágrafo repetido")
		frases = [f.strip() for p in paragrafos for f in re.split(r"(?<=\.)\s+", p) if len(f.strip()) > 30]
		self.assertEqual(len(frases), len(set(frases)), f"{chave}: frase repetida")
		if preenchido:
			self.assertNotIn("[completar", texto, f"{chave}: marcador com tudo preenchido")
		if chave != modelos.GENERICO:  # no genérico o assunto é sempre digitado
			self.assertTrue(doc["assunto"].strip(), f"{chave}: sem assunto")

	def test_todos_os_modelos(self):
		self.assertEqual(len(modelos.MODELOS), 20)
		for m in modelos.MODELOS:
			for fatos in (None, FATOS):
				atividade = "ATV" if fatos else ""
				with self.subTest(modelo=m.chave, atividade=bool(fatos), preenchido=False):
					self._conferir(m.chave, _compor(m.chave, fatos=fatos, atividade=atividade), False)
				with self.subTest(modelo=m.chave, atividade=bool(fatos), preenchido=True):
					doc = _compor(m.chave, fatos=fatos, atividade=atividade, campos=_preenchidos(m.chave))
					self._conferir(m.chave, doc, True)

	def test_todos_os_destinatarios(self):
		for dest in (
			{"nome": "Roberto Exemplo"},
			{"entidade": "Prefeitura de Cidade Exemplo"},
			{"nome": "Ana Exemplo", "entidade": "UBS Exemplo"},
			DEST_COMPLETO,
		):
			for m in modelos.MODELOS:
				with self.subTest(modelo=m.chave, destinatario=tuple(dest)):
					doc = _compor(m.chave, dest=dict(dest), campos=_preenchidos(m.chave))
					self._conferir(m.chave, doc, True)
