"""Localiza a sede (cidade, UF, latitude e longitude) para as rotas das atividades.

Idempotente: com coordenadas já gravadas, não chama o Google. Sem chave do Maps, registra o
aviso e sai; dá para rodar depois pelo botão "Localizar a sede" em Configurações de Localização.
"""

from gris.api.atividades.mapas import geocodificar_sede


def execute():
	r = geocodificar_sede()
	if not r.get("ok"):
		print(
			f"geocodificar_sede: {r.get('erro') or r.get('codigo')}. Rode de novo depois de configurar o Maps."
		)
