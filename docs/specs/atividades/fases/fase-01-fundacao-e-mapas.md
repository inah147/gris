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
   - Single `Configuracoes de Localizacao` (§3.2a), com as chaves do Maps, raio e limite diário.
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
   - o form ganha Endereço (combobox com sugestões do Google; a seção "Locais salvos" fica preparada para a fase 3),
     Ponto de encontro, Descrição, Coordenadores (combobox de Associado adulto ativo) e os switches "Lista de
     participantes" e "Cobrança pelo Gris" (só no tipo Atividade, RF-04a);
   - `serializar`/`_aplicar`/`_plano` tratam os campos novos e a prévia mostra "endereço: antes → depois";
   - o modal mostra o endereço e os botões Maps e Waze.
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

- [ ] Criar uma atividade com endereço do autocomplete grava `place_id`, lat/lng e cidade, e calcula a distância da sede.
- [ ] Sem chave, o campo aceita texto livre e nada quebra.
- [ ] O modal do `/calendario` mostra o endereço e os botões Maps e Waze.
- [ ] Nenhuma chave de servidor aparece no HTML ou no JS.

## Prompt de abertura

```text
Vamos executar a Fase 1 da spec docs/specs/atividades (Fundação e mapas). Leia docs/specs/atividades/fases/README.md,
spec.md, plano.md, design.md e fases/fase-01-fundacao-e-mapas.md. Crie o branch feat/atividades-f01-fundacao a partir
de origin/main e implemente as entregas, seguindo as skills do projeto. Termine com os testes, lint, prints e PR.
```
