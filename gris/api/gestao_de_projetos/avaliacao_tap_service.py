from __future__ import annotations

from gris.api.gestao_de_projetos.prompt_builder import (
	construir_prompts_revisao_tap,
	normalizar_formato_revisao_tap,
)
from gris.api.llm.client import gerar_resposta_modelo


def gerar_avaliacao_tap(projeto_name: str) -> str:
	system_prompt, user_prompt = construir_prompts_revisao_tap(projeto_name)
	# O fallback no 429 vive no provedor (gris.api.llm).
	raw_output = gerar_resposta_modelo(
		system_prompt=system_prompt,
		user_prompt=user_prompt,
		funcionalidade="revisao_tap",
	)
	return normalizar_formato_revisao_tap(raw_output)
