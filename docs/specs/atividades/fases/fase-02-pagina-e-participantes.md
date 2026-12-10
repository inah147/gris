# Fase 2 — Lista, página da atividade e participantes

> RFs: 01, 02 (abas visíveis por atividade), 03, 05, 09, 11–15, 49, 51, 52 (sem a parte de valores, que entra na fase 6) · Plano §2 (Rotas, Página, Participantes) e §3.3

## Objetivo

Criar a lista de atividades abertas e a página da atividade com as quatro abas (Dados gerais pronta, Participantes
pronta, Segurança e Pagamentos como estado "em breve" ou vazio), além do DocType de participantes.

## Entregas

1. **Rotas e navegação**: `website_route_rules` para `/calendario/atividades/<id>`; prefixo em `gris_route_prefixes`;
   filhos de Calendário em `SIDEBAR_STRUCTURE` (Calendário, Atividades, Ofícios e Locais, os dois últimos ocultos até
   as fases 3 e 5); `PAGE_ROLES`; ícones.
2. **`/calendario/atividades`** (`www/calendario/atividades/index.*`): consulta única (`consulta.atividades_no_periodo` +
   `anexar_secoes` + contagens agregadas), filtros, vazio com mascote e versão mobile como lista.
3. **`/calendario/atividades/<id>`** (`www/calendario/atividade.*`):
   - cabeçalho, abas e Dados gerais com Maps Embed, distância e tempo, e botões Maps e Waze;
   - "Editar dados gerais" abre o formulário completo da página (RF-04b): Endereço com sugestões do Google (a seção
     "Locais salvos" fica preparada para a fase 3), Saída e retorno, Coordenação (associados adultos ativos),
     Descrição e os switches "Lista de participantes" e "Cobrança pelo Gris" (RF-04a), com "Revisar → Confirmar" pelo
     mesmo `salvar_atividade`. O autocomplete já foi feito e testado na fase 1 e depois retirado do `/calendario`:
     recupere de `docs/specs/atividades/referencia/` (`endereco-autocomplete.{js,html,css}`: lista na top layer com
     Popover API, posição medida pela caixa do diálogo, sessão do Google renovada no detalhe, `consultar` em GET; e
     `adultos_para_coordenar.py`, com o aviso "busca desligada"). O hash do commit original não sobrevive ao merge
     por rebase, por isso a cópia;
   - o formulário do `/calendario` continua simples (tipo, nome, datas, seções, local e nível).
4. **`Participante da Atividade`** (§3.3):
   - `participantes.py` com a função pura `participantes_esperados(...)` e `aplicar(...)`;
   - endpoints `gerar_participantes`, `adicionar_participante`, `remover_participante`, `listar_participantes` e
     `marcar_acompanha`, com `exigir_gerir`;
   - a aba Participantes com tabela/lista, diálogos e filtros.
5. **Link no `/calendario`**: "Abrir página da atividade" no modal.

## Testes

- Funções puras: seção normalizada, Diretoria = Dirigentes, beneficiário inativo fora, idade na data de início,
  segunda geração sem duplicar e sem desfazer remoção.
- Endpoints: permissões por papel e por coordenador; remover com motivo; adicionar Responsavel.
- Página: atividade de 3 seções aparece 1 vez na lista (teste de contexto).

## Critérios de aceite

- [ ] A lista e a página funcionam em 1280 e 390 px.
- [ ] As abas Participantes e Pagamentos não aparecem para o Visualizador.
- [ ] Abertura geral mostra só Dados gerais e Segurança; atividade sem lista não mostra Participantes; sem cobrança,
  não mostra Pagamentos.
- [ ] Gerar, adicionar e remover funcionam, e o recarregamento preserva o estado.
- [ ] Nenhuma consulta em laço (conferir com `frappe.db.sql` log ou contagem).

## Prompt de abertura

```text
Vamos executar a Fase 2 da spec docs/specs/atividades (Página e participantes). Confira que a fase 1 foi mergeada em
origin/main. Leia fases/README.md, spec.md, plano.md, design.md (canvas: páginas Atividades e Participantes) e
fases/fase-02-pagina-e-participantes.md. Crie feat/atividades-f02-pagina e implemente. Termine com testes, lint, prints
desktop e mobile e PR.
```
