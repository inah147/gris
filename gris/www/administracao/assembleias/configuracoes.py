import frappe

from gris.api.assembleias import constantes as c
from gris.api.assembleias.endpoints import dados_das_configuracoes
from gris.api.assembleias.permissoes import pode_gerenciar_assembleias
from gris.api.portal_access import enrich_context
from gris.api.portal_cache_utils import get_uel_cached

no_cache = 1

ROTA = "/administracao/assembleias/configuracoes"

# (chave, cargo, o que o estatuto diz). Os prazos contam até a primeira convocação.
PRAZOS = (
	("mesa", "Mesa (presidente e secretário)", "O estatuto não fixa prazo."),
	("diretoria", "Chapas da diretoria", "Estatuto: 8 dias antes (art. 9, § 3º)."),
	("comissao_fiscal", "Comissão fiscal", "Estatuto: 8 dias antes (art. 9, § 3º)."),
	("delegado", "Delegados para a Assembleia Regional", "Estatuto: até 1 hora antes (art. 9, § 4º)."),
	("assuntos_gerais", "Assuntos gerais", "Estatuto: por escrito até 2 horas antes (art. 5)."),
)


def _grupos_do_whatsapp(atual: str) -> tuple[list[dict], str]:
	"""Opções do grupo da Diretoria. Com o WhatsApp fora do ar, a página abre mesmo assim."""
	from gris.gris.doctype.configuracoes_de_assembleias.configuracoes_de_assembleias import (
		grupos_para_select,
	)

	resposta = grupos_para_select()
	itens = [{"label": "Nenhum grupo", "value": ""}]
	valores = set()
	for grupo in resposta.get("grupos") or []:
		if grupo.get("value") and grupo["value"] not in valores:
			valores.add(grupo["value"])
			itens.append({"label": grupo.get("label") or grupo["value"], "value": grupo["value"]})
	if atual and atual not in valores:
		itens.append({"label": f"{atual} (selecionado anteriormente)", "value": atual})
	erro = ""
	if resposta.get("grupos") is None:
		erro = "Não foi possível carregar os grupos do WhatsApp" + (
			f": {resposta.get('erro')}" if resposta.get("erro") else "."
		)
	return itens, erro


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = f"/login?redirect-to={ROTA}"
		raise frappe.Redirect

	enrich_context(context, ROTA)
	if context.access_denied or not pode_gerenciar_assembleias():
		frappe.local.flags.redirect_location = "/403"
		raise frappe.Redirect

	uel_data = get_uel_cached()
	context.portal_logo = uel_data.get("logo") if uel_data else None
	context.active_link = "/administracao/assembleias"

	dados = dados_das_configuracoes()
	context.config = frappe._dict(dados)
	context.config_json = {
		"pauta_ordinaria": dados["pauta_ordinaria"],
		"pauta_extraordinaria": dados["pauta_extraordinaria"],
		"materiais": dados["materiais"],
		"orientacoes": c.ORIENTACAO_POR_FINALIDADE,
		"orientacao_simples": c.ORIENTACAO_APROVACAO_SIMPLES,
		"finalidades": [
			{"label": "Sem finalidade", "value": ""},
			*({"label": f, "value": f} for f in c.FINALIDADES),
		],
	}
	context.unidade_items = [
		{"label": unidade, "value": unidade} for unidade in (c.PRAZO_SEM_LIMITE, c.PRAZO_DIAS, c.PRAZO_HORAS)
	]
	context.prazos = PRAZOS
	from gris.api.assembleias.textos import ROTULO_DA_VARIAVEL

	# Sem assembleia não há valor: a badge mostra só o nome da variável.
	context.variaveis = [{"nome": nome, "rotulo": rotulo} for nome, rotulo in ROTULO_DA_VARIAVEL.items()]
	abrem_formulario = set(c.FINALIDADE_DO_FORMULARIO.values())
	context.config_json["finalidades"] = [
		{"label": "Sem finalidade", "value": "", "descricao": c.DESCRICAO_DA_FINALIDADE[""]},
		*(
			{
				"label": f,
				"value": f,
				"descricao": c.DESCRICAO_DA_FINALIDADE.get(f, ""),
				"abre_formulario": f in abrem_formulario,
			}
			for f in c.FINALIDADES
		),
	]
	context.config_json["variaveis"] = context.variaveis

	# Textos salvos antes de as assinaturas virarem bloco próprio ainda as trazem no fim.
	from gris.api.assembleias.ata import sem_assinaturas
	from gris.api.assembleias.documentos import sem_assinatura_do_edital

	rodape = (dados.get("texto_rodape_edital") or "").strip()
	modelo = (dados.get("modelo_ata") or "").strip()
	context.config_json["rodape_sem_assinatura"] = sem_assinatura_do_edital(rodape)
	context.config_json["modelo_sem_assinatura"] = sem_assinaturas(modelo)
	context.rodape_com_assinatura = context.config_json["rodape_sem_assinatura"] != rodape
	context.modelo_com_assinatura = context.config_json["modelo_sem_assinatura"] != modelo
	context.grupo_items, context.grupo_erro = _grupos_do_whatsapp(dados.get("grupo_diretoria_whatsapp") or "")
	context.idade_representacao_anos = (dados.get("idade_minima_representacao_meses") or 0) / 12
	return context
