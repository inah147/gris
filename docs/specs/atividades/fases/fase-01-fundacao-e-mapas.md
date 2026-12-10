# Fase 1 — Fundação e mapas

> RFs: 04, 04a, 06, 07 (só a estrutura; os locais vêm na fase 3), 08, 10 · Spec: [../spec.md](../spec.md) · Plano: [../plano.md](../plano.md) §2–3

## Objetivo

Dar endereço de verdade à atividade e criar a base que as outras fases usam: campos novos, Single de configuração,
cliente do Google Maps e permissão central.

## Pré-requisitos

- Fase 0 aprovada (canvas em [../design.md](../design.md)).
- APIs ativadas no GCP (Places API New, Routes API, Maps Embed API) e as duas chaves criadas. Sem elas, tudo roda com
  `requests` mockado e o teste real fica para o fim.

## Entregas

1. **DocTypes**
   - `Calendario`: campos de §3.1 do plano, mais a filha `Calendario Coordenador`.
   - `Definicao da UEL`: `cidade`, `uf`, `latitude` e `longitude`.
   - Single `Configuracoes de Localizacao` (§3.2a), com as chaves do Maps e o limite diário.
   - Single `Configuracoes de Atividades` (§3.2), incluído em `DOCTYPES_COM_SELECT_DE_GRUPO`.
   - `Calendario.tem_participantes` e `tem_cobranca` com as regras de "O que a atividade usa" no `validate`.
2. **`gris/utils/google_maps.py`**: `autocompletar`, `detalhar`, `geocodificar`, `rota`, `rotas_para_varios` e
   `proximos`. Lê só `Configuracoes de Localizacao`. Erros voltam como dado; timeout de 8 s; a chave é lida com
   `get_password`; respeita o limite diário.
3. **`gris/api/atividades/permissoes.py`**: `eh_coordenador`, `pode_ver_atividade`, `pode_gerir_atividade`,
   `eh_gestor_financeiro`, `pode_ver_pagamentos` e `exigir_*`.
4. **`gris/api/atividades/mapas.py`**: proxies `sugerir_enderecos` e `detalhar_endereco` (GET, rate limit, type hints),
   e `links_externos(lat, lng, place_id)` (pura).
5. **Rota a partir da sede**: `on_update` do Calendario enfileira `calcular_rota_da_sede(name)` quando lat/lng mudam.
6. **`/calendario`**:
   - ~~o form ganha Endereço, Ponto de encontro, Descrição, Coordenadores e os switches~~ (movido para a página da
     atividade, fase 2; ver o registro da execução);
   - `serializar`/`_aplicar`/`_plano` tratam os campos novos e a prévia mostra "endereço: antes → depois";
   - o modal mostra o endereço, a distância e os botões Maps e Waze.
7. **Patch** `geocodificar_sede`: idempotente; sem chave, registra o aviso e sai.

## Arquivos principais

`gris/gris/doctype/calendario/calendario.{json,py}`, `gris/gris/doctype/calendario_coordenador/`,
`gris/gris/doctype/definicao_da_uel/definicao_da_uel.json`, `gris/gris/doctype/configuracoes_de_localizacao/`,
`gris/gris/doctype/configuracoes_de_atividades/`,
`gris/utils/google_maps.py`, `gris/api/atividades/{__init__,permissoes,mapas}.py`, `gris/api/calendario/atividades.py`,
`gris/www/calendario/index.{html,js,css}`, `gris/utils/whatsapp.py` (constante), `gris/patches.txt`.

## Testes

- `test_google_maps.py`: monta corretamente cada payload e field mask; trata erro HTTP, timeout e resposta vazia; não
  chama nada sem chave; para no limite diário.
- `test_calendario.py`: Abertura geral e Sem atividade gravam `tem_participantes`/`tem_cobranca` = 0; cobrança sem
  lista recusada.
- `test_atividades_permissoes.py`: coordenador gere a própria atividade e não a dos outros; Visualizador não gere;
  System Manager gere.
- `test_calendario_atividades.py` (existente): + `_aplicar` com endereço e coordenadores e prévia com mudança de endereço.
- O proxy recusa usuário sem papel e texto com menos de 3 caracteres.

## Critérios de aceite

- [x] Criar uma atividade com endereço do autocomplete grava `place_id`, lat/lng e cidade, e calcula a distância da sede (validado com o Google simulado; falta o teste com a chave real).
- [x] Sem chave, o campo aceita texto livre e nada quebra.
- [x] O modal do `/calendario` mostra o endereço, a distância e os botões Maps e Waze.
- [x] Nenhuma chave de servidor aparece no HTML ou no JS.

## Registro da execução (10/12/2026)

- `Calendario.local_atividade` foi para a [fase 3](fase-03-locais-e-visitas.md): o Frappe recusa Link para um DocType
  que ainda não existe.
- A geocodificação usa a busca textual da Places API (New). Assim a Geocoding API não precisa ser ativada no GCP.
- UBS e UPA não têm tipo no Google: usam `searchText` com viés no círculo e o raio é filtrado no servidor.
- Os proxies são GET, e o Frappe dá rollback em GET. Por isso eles ligam `frappe.local.flags.commit` para gravar o
  contador diário e o último erro.
- As coordenadas do lugar vêm do navegador, que as recebeu de `detalhar_endereco`. O servidor só aceita coordenadas
  válidas junto com um `place_id`; sem isso, o endereço fica como texto.
- O cache da rota é gravado com `update_modified=False`, para não derrubar a versão de quem está editando.
- Endereço e "Saída e retorno" passaram a entrar no aviso de WhatsApp de Métodos. Descrição, coordenação e os
  switches não entram, e a prévia só promete o aviso quando ele de fato sai (`plano.avisa_metodos`).
- Chave ausente no `salvar_atividade` mantém o valor gravado, para clientes antigos não zerarem campos.
- Configurações de Localização ganhou o botão "Localizar a sede" (Desk).
- RF-05 ("Abrir página da atividade") fica para a fase 2, junto com a página.
- **Revisão do usuário no PR #211:** o formulário do `/calendario` ficou pesado. Ele voltou ao original e os campos
  novos (endereço com autocomplete, saída e retorno, coordenação, descrição e switches) passam a ser editados só na
  página da atividade (RF-04b, fase 2). A API já aceita esses campos (chave ausente mantém o valor). O autocomplete
  pronto e testado (JS, CSS e HTML) está no commit `7a5d94b` do PR #211, em `gris/www/calendario/index.*`: a fase 2
  reaproveita de lá. Abertura geral ou Sem atividade que vira Atividade ganha a lista ligada.
- **Raio de busca** saiu de Configurações de Localização para Configurações de Atividades (pedido do usuário: é regra
  do plano de segurança, não do Maps). `google_maps.proximos` recebe o raio de quem chama; a fase 4 usa
  `configuracoes_de_atividades.raio_de_busca_km()`. O patch `preencher_configuracoes_de_atividades` grava os padrões
  (Single nunca salvo mostrava 0).

## Prompt de abertura

```text
Vamos executar a Fase 1 da spec docs/specs/atividades (Fundação e mapas). Leia docs/specs/atividades/fases/README.md,
spec.md, plano.md, design.md e fases/fase-01-fundacao-e-mapas.md. Crie o branch feat/atividades-f01-fundacao a partir
de origin/main e implemente as entregas, seguindo as skills do projeto. Termine com os testes, lint, prints e PR.
```
