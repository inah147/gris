"""Reformulação dos ofícios (12/2026): modelos em código, ciclo de vida e emissão congelada.

1. Configurações de Ofícios com os textos padrão (só o que estiver vazio).
2. Cada ofício antigo (todos já tinham número) vira **Emitido**, com o texto que ele tinha
   (`Modelo de Oficio.corpo` com os valores guardados) congelado em `documento_emitido`.
   Número, PDF e Google Docs continuam os mesmos; a série `OFICIO-<ano>` segue de onde está.
3. `Modelo de Oficio` sai (os modelos agora são `gris.api.oficios.modelos`).

Roda depois da sincronização: as colunas antigas (`valores`, `destinatario_orgao`...) ainda
estão na tabela, só fora do DocType.
"""

import json
import re

import frappe
from frappe.utils import cstr

CONFIG = "Configuracoes de Oficios"

APRESENTACAO_COMPLETA = (
	"O escotismo é um movimento educacional voltado para crianças e jovens de 5 a 22 anos que, por meio "
	"de atividades variadas e atraentes, incentiva seus participantes a assumirem seu próprio "
	"desenvolvimento e a se envolverem com a comunidade, formando verdadeiros líderes. Acreditamos que, "
	"por meio da proatividade e da preocupação com o próximo e com o meio ambiente, podemos formar jovens "
	"engajados em construir um mundo melhor, mais justo e mais fraterno. Com essa missão, o Grupo "
	"Escoteiro Professora Inah de Mello, CNPJ nº 10.355.908/0001-71, declarado de utilidade pública "
	"municipal por meio da Lei Municipal nº 10666, de 17 de maio de 2023, vem trabalhando desde 1961 e já "
	"atendeu centenas de famílias."
)
APRESENTACAO_RESUMIDA = (
	"O Grupo Escoteiro Professora Inah de Mello é uma organização educacional sem fins lucrativos que atua "
	"desde 1961 no desenvolvimento de crianças e jovens por meio do escotismo, promovendo a cidadania, a "
	"liderança, o voluntariado e o envolvimento com a comunidade."
)

_VARIAVEL = re.compile(r"\{(\w+)\}")
_ASSUNTO = re.compile(r"^\*\*Assunto:\s*(.+?)\*\*\s*$", re.MULTILINE)
_MARCAS = ("", "")


def execute():
	frappe.reload_doc("gris", "doctype", "signatario_do_oficio")
	frappe.reload_doc("gris", "doctype", "configuracoes_de_oficios")
	frappe.reload_doc("gris", "doctype", "oficio")
	_configuracao()
	_converter_oficios()
	if frappe.db.exists("DocType", "Modelo de Oficio"):
		frappe.delete_doc("DocType", "Modelo de Oficio", ignore_missing=True, force=True)


def _configuracao():
	atuais = frappe.db.get_singles_dict(CONFIG)
	padroes = {
		"formato_numero": "{numero}/{ano}",
		"apresentacao_completa": APRESENTACAO_COMPLETA,
		"apresentacao_resumida": APRESENTACAO_RESUMIDA,
		"encerramento_padrao": "Atenciosamente,",
	}
	for campo, valor in padroes.items():
		if not cstr(atuais.get(campo)).strip():
			frappe.db.set_single_value(CONFIG, campo, valor)


def _colunas() -> set:
	return set(frappe.db.get_table_columns("Oficio"))


def _modelos_antigos() -> dict:
	if not frappe.db.table_exists("Modelo de Oficio"):
		return {}
	return {
		linha[0]: {"titulo": linha[1], "corpo": linha[2] or ""}
		for linha in frappe.db.sql("SELECT name, titulo, corpo FROM `tabModelo de Oficio`")
	}


def _renderizar(corpo: str, valores: dict) -> str:
	texto = _VARIAVEL.sub(lambda m: cstr(valores.get(m.group(1), "")), corpo or "")
	for marca in _MARCAS:
		texto = texto.replace(marca, "")
	return texto


def _converter_oficios():
	from gris.api.oficios.documento import dados_da_uel

	colunas = _colunas()
	if "valores" not in colunas:
		return  # já convertido (ou base nova)
	modelos = _modelos_antigos()
	uel = dados_da_uel()
	campos = [
		c
		for c in (
			"name",
			"numero",
			"modelo",
			"status",
			"valores",
			"texto_adicional",
			"destinatario_nome",
			"destinatario_cargo",
			"destinatario_orgao",
			"gerado_por",
			"exportado_em",
			"creation",
			"owner",
		)
		if c in colunas
	]
	# Colunas da lista fixa acima (as que ainda existem): nada vem de fora do patch.
	linhas = frappe.db.sql(  # nosemgrep
		f"SELECT {', '.join(f'`{c}`' for c in campos)} FROM `tabOficio`", as_dict=True
	)
	for linha in linhas:
		if linha.get("status") in ("Emitido", "Enviado", "Cancelado"):
			continue
		valores = _json(linha.get("valores"))
		valores.update(
			{
				"numero": linha.get("numero") or "",
				"destinatario_nome": linha.get("destinatario_nome") or "",
				"destinatario_cargo": linha.get("destinatario_cargo") or "",
				"destinatario_orgao": linha.get("destinatario_orgao") or "",
				"texto_adicional": linha.get("texto_adicional") or "",
			}
		)
		modelo = modelos.get(linha.get("modelo") or "", {"titulo": cstr(linha.get("modelo")), "corpo": ""})
		corpo = _renderizar(modelo["corpo"], valores)
		# O número e a data agora vêm da própria folha: saem do começo do texto antigo.
		paragrafos = [p for p in corpo.split("\n\n")]
		while paragrafos and (
			paragrafos[0].strip().startswith("**Ofício nº")
			or paragrafos[0].strip() == cstr(valores.get("cidade_data")).strip()
		):
			paragrafos.pop(0)
		corpo = "\n\n".join(paragrafos).strip()
		achado = _ASSUNTO.search(corpo)
		assunto = achado.group(1).strip() if achado else modelo["titulo"]
		assunto = assunto[:1].upper() + assunto[1:]
		cidade_data = cstr(valores.get("cidade_data")).strip()
		congelado = {
			"numero": linha.get("numero") or "",
			"local_data": f"{cidade_data}." if cidade_data else "",
			"enderecamento": "",
			"assunto": assunto,
			"saudacao": "",
			"corpo": corpo,
			"encerramento": "",
			"signatarios": [
				{"nome": cstr(valores.get("assinante_nome")), "cargo": cstr(valores.get("assinante_cargo"))}
			]
			if valores.get("assinante_nome")
			else [],
			"anexos": [],
			"uel": uel,
			"modelo": modelo["titulo"],
			"apresentacao": "Sem",
		}
		emitido = bool(linha.get("numero"))
		frappe.db.set_value(
			"Oficio",
			linha["name"],
			{
				"status": "Emitido" if emitido else "Rascunho",
				"modo": "Livre",
				"modelo": "generico",
				"apresentacao": "Sem",
				"destinatario_entidade": linha.get("destinatario_orgao") or "",
				"assunto": assunto,
				"assunto_personalizado": 1,
				"corpo": corpo,
				"corpo_sugerido": corpo,
				"elaborado_por": linha.get("gerado_por") or linha.get("owner"),
				"emitido_por": (linha.get("gerado_por") or linha.get("owner")) if emitido else None,
				"emitido_em": (linha.get("exportado_em") or linha.get("creation")) if emitido else None,
				"documento_emitido": json.dumps(congelado, ensure_ascii=False) if emitido else None,
			},
			update_modified=False,
		)


def _json(valor) -> dict:
	if not valor:
		return {}
	try:
		dados = json.loads(valor)
	except (TypeError, ValueError):
		return {}
	return dados if isinstance(dados, dict) else {}
