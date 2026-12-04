# Copyright (c) 2026, Grupo Escoteiro Professora Inah de Mello - 47/SP and Contributors
# See license.txt
"""Imagens do editor de texto rico: regravação no upload e vínculo ao documento."""

import io
import os

import frappe
from frappe.tests.utils import FrappeTestCase
from PIL import Image

from gris.api import editor_imagens as E

DOMINIO = "editor-imagens.teste.gris"


def _usuario(nome: str) -> str:
	email = f"{nome}@{DOMINIO}"
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": nome, "send_welcome_email": 0}
		).insert(ignore_permissions=True)
	return email


def _png(largura: int, altura: int, cor=(200, 30, 30), exif: bool = False) -> bytes:
	imagem = Image.new("RGB", (largura, altura), cor)
	saida = io.BytesIO()
	if exif:
		dados = Image.Exif()
		dados[0x010F] = "Fabricante do celular"  # Make
		imagem.save(saida, format="JPEG", exif=dados)
	else:
		imagem.save(saida, format="PNG")
	return saida.getvalue()


def _arquivo(url: str):
	return frappe.get_doc("File", {"file_url": url, "owner": frappe.session.user})


class TestEditorImagens(FrappeTestCase):
	def setUp(self):
		self.ana = _usuario("ana")
		self.beto = _usuario("beto")
		frappe.set_user(self.ana)

	def tearDown(self):
		frappe.set_user("Administrator")
		# O rollback desfaz o File no banco, não o arquivo gravado no disco.
		nomes = frappe.get_all("File", filters={"owner": ["like", f"%@{DOMINIO}"]}, pluck="file_name")
		frappe.db.rollback()
		for nome in nomes:
			caminho = frappe.get_site_path("private", "files", nome)
			if not frappe.db.exists("File", {"file_name": nome}) and os.path.exists(caminho):
				os.remove(caminho)

	def test_regrava_em_webp_reduzido_e_privado(self):
		# Cor única por teste: o File deduplica por conteúdo.
		url = E._gravar(_png(4000, 1000, cor=(10, 20, 30)))
		self.assertTrue(url.startswith("/private/files/editor-"))
		self.assertTrue(url.endswith(".webp"))
		arquivo = _arquivo(url)
		self.assertEqual(arquivo.is_private, 1)
		self.assertFalse(arquivo.attached_to_doctype)
		imagem = Image.open(io.BytesIO(arquivo.get_content()))
		self.assertEqual(imagem.format, "WEBP")
		self.assertEqual(max(imagem.size), E.MAIOR_LADO)

	def test_descarta_metadados(self):
		url = E._gravar(_png(300, 200, cor=(40, 50, 60), exif=True))
		imagem = Image.open(io.BytesIO(_arquivo(url).get_content()))
		self.assertFalse(dict(imagem.getexif()))

	def test_recusa_o_que_nao_e_imagem(self):
		with self.assertRaises(frappe.ValidationError):
			E._gravar(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
		with self.assertRaises(frappe.ValidationError):
			E._gravar(b"%PDF-1.4 qualquer coisa")

	def test_vincula_so_imagem_propria_e_solta(self):
		minha = E._gravar(_png(50, 50, cor=(1, 2, 3)))
		ja_anexada = E._gravar(_png(50, 50, cor=(4, 5, 6)))
		frappe.db.set_value(
			"File",
			_arquivo(ja_anexada).name,
			{"attached_to_doctype": "Gestao de Tarefas", "attached_to_name": "OUTRA"},
		)
		frappe.set_user(self.beto)
		do_beto = E._gravar(_png(50, 50, cor=(7, 8, 9)))
		frappe.set_user(self.ana)

		texto = f"![a]({minha}) ![b]({ja_anexada}) ![c]({do_beto})"
		doc = frappe._dict(doctype="Gestao de Tarefas", name="TAREFA-TESTE", observacoes=texto)
		E.vincular_imagens_do_texto(doc)

		def anexo(url, dono):
			return frappe.db.get_value(
				"File", {"file_url": url, "owner": dono}, ["attached_to_doctype", "attached_to_name"]
			)

		self.assertEqual(anexo(minha, self.ana), ("Gestao de Tarefas", "TAREFA-TESTE"))
		self.assertEqual(anexo(ja_anexada, self.ana), ("Gestao de Tarefas", "OUTRA"))
		# Citar a URL de outra pessoa não anexa o arquivo dela (nem dá acesso).
		self.assertEqual(anexo(do_beto, self.beto), (None, None))

	def test_vincula_imagens_de_tabela_filha(self):
		url = E._gravar(_png(50, 50, cor=(11, 12, 13)))
		doc = frappe._dict(
			doctype="Projeto",
			name="PROJ-TESTE",
			reunioes=[frappe._dict(pauta=f'<p><img src="{url}"></p>', ata="")],
		)
		E.vincular_imagens_do_texto(doc)
		self.assertEqual(
			frappe.db.get_value("File", {"file_url": url, "owner": self.ana}, "attached_to_name"),
			"PROJ-TESTE",
		)
