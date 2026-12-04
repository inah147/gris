---
name: frappe-web-portal
description: Desenvolve e mantém páginas web de Portal no Frappe com `www/`, contexto server-side, assets co-localizados e design system Basecoat. Use quando houver criação/manutenção de rotas de portal, templates Jinja, macros Basecoat/Lucide, scripts, estilos e validação de permissões.
---

# Desenvolvimento Web Portal

## Quando usar
Use esta skill para:
- criar/manter rotas em `gris/www/`;
- implementar `get_context` server-side para páginas web;
- organizar JS/CSS por página com co-location;
- aplicar o design system Basecoat em páginas e componentes do Portal;
- aplicar regras de acesso (público x autenticado) com segurança por padrão.

## Entregáveis esperados
- Rota em `www/` com separação de responsabilidades por arquivo.
- Contexto server-side com validação de acesso quando aplicável.
- Frontend co-localizado com tratamento de estado assíncrono e componentes Basecoat quando houver UI.
- Checklist final cobrindo segurança, isolamento Portal/Desk, reuso, responsividade e consistência visual.

## Princípios mandatórios desta skill
- Permissões devem ser validadas no backend.
- Estrutura por rota deve respeitar co-location por basename.
- Evitar acoplamento global de CSS/JS quando o escopo é local.
- Reutilizar macros Basecoat e componentes do design system antes de criar markup local.
- Isolar componentes do Portal: não usar Basecoat em telas Desk nem alterar componentes nativos do Frappe para resolver demanda de `www`.
- Garantir funcionalidade e legibilidade em desktop e mobile.

## Estrutura obrigatória por tipo de arquivo (`www`)
Cada arquivo deve conter apenas o tipo de código correspondente:

- `*.html` / `*.md` → markup/template da página (Jinja/HTML/Markdown).
- `*.py` → lógica server-side (ex.: `get_context`, checagem de acesso, montagem de contexto).
- `*.js` → comportamento frontend da rota.
- `*.css` → estilo específico da rota.

Não misturar lógica Python em HTML, nem CSS/JS inline quando houver arquivo dedicado.

## Basecoat no Portal
O design system canônico do Portal fica em `gris/public/design_system/`.

Fontes de verdade:
- `gris/public/design_system/README.md`
- `gris/public/design_system/components/README.md`
- `gris/public/design_system/docs/components-catalog.md`
- `gris/public/design_system/css/basecoat.css`
- `gris/public/design_system/css/theme-shadcn.css`
- `gris/public/design_system/css/lucide.css`

Assets globais do Portal são carregados em `gris/templates/base.html`. Para páginas autenticadas com navegação lateral/topbar, prefira estender `templates/web_sidebar_base.html`, que já usa sidebar, dropdown e ícones do design system.

### Imports Jinja recomendados
Use macros geradas para componentes interativos e macros compostas para elementos CSS-only:

```jinja
{% from "public/design_system/components/generated/select.html.jinja" import select %}
{% from "public/design_system/components/generated/tabs.html.jinja" import tabs %}
{% from "public/design_system/components/generated/toast.html.jinja" import toaster %}
{% from "public/design_system/components/composed/basecoat-composed.html.jinja" import card, button, field, empty %}
{% from "public/design_system/components/composed/lucide.html.jinja" import lucide_icon %}
```

Componentes disponíveis incluem `calendar`, `command`, `datepicker`, `dialog`, `dropdown-menu`, `phone-input`, `popover`, `select`, `sidebar`, `tabs`, `toast`, além de macros compostas como `alert`, `avatar`, `badge`, `button`, `card`, `field`, `form`, `input`, `table`, `skeleton`, `spinner`, `switch` e `tooltip`. Para texto rico há ainda o componente JS `editor` (Quill), descrito em "Editor de texto rico (WYSIWYG)" abaixo.

### Empty states
Para qualquer estado vazio (lista sem registros, filtro sem resultado, primeira vez, erro amigável), usar **sempre** a macro `empty` do design system. Antes de adicionar a chamada, escolher entre variante com ícone (Lucide) e variante com imagem do mascote Gris — quando imagem, escolher um dos arquivos de `public/images/gris-character/`. Detalhes da assinatura, lista de imagens disponíveis e regra mandatória de escolha em `gris-brand-guide/references/components.md` (seção "Componente `empty`").

### Calendários
Para visualizações de calendário (mês/semana/lista), usar **sempre** o componente `calendar` (`public/design_system/components/generated/calendar.html.jinja`). Ele cobre os três modos, filtros por categoria, navegação prev/hoje/next e dispatch de cliques via `CustomEvent("gris:calendar:event-click")` — a página decide o que acontece ao clicar. Detalhes em `gris-brand-guide/references/calendar.md`. Não criar tabela ou matriz custom para calendários novos; categorias devem virar cores + filtros, não colunas paralelas.

### Selects
Em páginas de Portal, usar **sempre** a macro `select` de `public/design_system/components/generated/select.html.jinja`. Nunca usar `<select>` nativo do HTML (mesmo com `class="select"`) — o macro é a forma oficial: UI consistente com o tema shadcn, acessibilidade, suporte a `combobox`/`multiple` e integração com o observer do Basecoat.

### Datas
Em páginas de Portal, usar **sempre** a macro `datepicker` de `public/design_system/components/generated/datepicker.html.jinja`. **Nunca** usar `<input type="date">` — o input nativo varia entre navegadores, ignora o tema shadcn e quebra a consistência com `select`/`input`/`combobox` do mesmo formulário. Use `mode="single"` para data simples e `mode="range"` para intervalos (gera `name_start`/`name_end` em hidden inputs). O hidden input do macro entra em `FormData` normalmente, então submits GET continuam funcionando.

### Editor de texto rico (WYSIWYG)
Para qualquer campo de texto longo formatado (descrições, observações, conteúdo editorial), usar **sempre** o wrapper `gris.editor.create(...)` baseado no [Quill 2](https://quilljs.com/) (tema "snow", vestido com os tokens do portal e ícones Lucide). **Nunca** carregar Quill por CDN nem instanciar `new Quill(...)` direto na página — o wrapper aplica barra em português, formatos permitidos, modo escuro e a correção de espaços do `getSemanticHTML`.

Script da página (o wrapper carrega o resto sob demanda — não pré-carregar em `base.html`):
```html
<script src="/assets/gris/design_system/js/components/editor.js?v={{ design_system_asset_version }}" defer></script>
```
Vendor local: `/assets/gris/vendor/quill/quill-editor.min.js` (Quill + `marked` + `turndown` + DOMPurify) e `quill.snow.min.css`; o visual do Gris fica em `design_system/css/editor.css`. Refresh: `npm run design-system:sync:quill-editor`.

Uso:
```html
<div id="descricao-editor" aria-labelledby="descricao-rotulo"></div>
<input type="hidden" name="descricao" id="descricao-input">
```
```javascript
gris.editor.create(document.getElementById("descricao-editor"), {
  initialValue: window.gris_initial_descricao || "",
  height: "320px",              // "auto" cresce com o texto; "100%" ocupa o pai
  placeholder: "Conte o que aconteceu…",
  toolbarItems: [["heading", "bold", "italic", "strike"], ["ul", "ol", "task"], ["quote", "link"]],
}).then(function (editor) {
  document.querySelector("form").addEventListener("submit", function () {
    document.getElementById("descricao-input").value = editor.getHTML();
  });
});
```

API do objeto devolvido: `getHTML()`/`setHTML(html)`, `getMarkdown()`/`setMarkdown(md)`, `on("change", fn)` (não dispara em `setHTML`/`setMarkdown`; devolve a função que desliga), `enable(false)` (somente leitura, esconde a barra), `focus()` e `quill` (instância crua, para casos especiais). Botões da barra: `heading` (título e subtítulo), `bold`, `italic`, `strike`, `underline`, `hr`, `quote`, `ul`, `ol`, `task`, `link`, `code`, `codeblock`. Não há tabela: colar de outro lugar mantém só esses formatos.

**Imagens** (`imagens: true`, e `"image"` na barra): botão, colar ou arrastar sobem o arquivo por `gris.api.editor_imagens.enviar_imagem` (reduzido no navegador, regravado em WebP sem EXIF no servidor, privado) e o texto guarda só a URL `/private/files/…` — nunca base64; imagem externa ou em base64 colada é descartada. A imagem nasce solta (só quem enviou vê) e o hook `vincular_imagens_do_texto` a anexa ao documento quando ele é gravado, para quem lê o documento ver também: campo novo com imagem precisa entrar em `CAMPOS_COM_IMAGEM` e o DocType em `doc_events` (`on_update`). Ligado em sugestões, tarefas e reuniões de projeto; **não** ligar na ata da assembleia (vira PDF para cartório).

Campo que grava **Markdown** (observações de tarefa, texto da ata): passe `formato: "markdown"` e use `getMarkdown`/`setMarkdown`. Blot próprio (ex.: as bolinhas `[A CONFIRMAR]` da ata): registre no `Quill` de `gris.editor.ensure()` e use as opções `formatosExtras`, `antesDeCarregar(doc)` e `antesDoMarkdown(doc)` (o turndown trata embed sem texto como vazio — o blot precisa voltar a texto antes da conversão).

Persistência: o backend recebe HTML. Sanitizar/escapar antes de gravar (ver skill `frappe-security-performance`); nunca renderizar HTML do editor com `| safe` sem sanitização.

### Botões em tamanho `sm`
Use **sempre** a classe combinada `btn-sm-<variant>`: `btn-sm-outline`, `btn-sm-primary`, `btn-sm-destructive`, `btn-sm-ghost`. **Nunca** componha `btn-outline btn-sm` / `btn-primary btn-sm` — o bundle Basecoat usado pelo Gris não estiliza a forma decomposta e o botão fica sem aparência. Vale para paginação, ações de tabela, dialogs, toolbars e qualquer toolbar de ações compactas.

Em formulários que usam `FormData` / submit nativo, passar `name="..."` para o macro. O macro renderiza um `<input type="hidden" name="...">` interno, atualizado pelo `select.js` a cada seleção, então `new FormData(form)` devolve o valor corrente.

Para redefinir o componente visualmente após `form.reset()`, iterar sobre `form.querySelectorAll('.select')` e setar `el.value = ''` (a propriedade é exposta pelo componente). O reset nativo do `<form>` limpa apenas o hidden input, mas não o label do trigger.

### JS e atualização dinâmica
- Componentes Basecoat são inicializados por `basecoat.min.js`, scripts em `design_system/js/components/` e `design-system-init.js`.
- Para HTML inserido dinamicamente, o observer do Basecoat cobre novos nós; se necessário, dispare `document.dispatchEvent(new CustomEvent("gris:design-system:init"))`.
- Para toasts, renderize o `toaster()` na página quando houver feedback dinâmico e dispare `basecoat:toast` no client.
- O portal não carrega o CSS do Desk: modais Bootstrap do Frappe aparecem sem estilo (X gigante, mensagem largada no rodapé). Por isso `design-system-init.js` redireciona `frappe.show_alert` e `frappe.msgprint` (inclusive o `frappe.throw` do servidor exibido pelo `frappe.call`) para o toast e `frappe.confirm` para um `<dialog>` Basecoat. `frappe.ui.Dialog`, `frappe.prompt`, `frappe.warn` e demais `frappe.ui.*` **não** têm equivalente: use `<dialog>` com a macro `dialog`. A trava `scripts/checks/portal_sem_dialogo_desk.py` (pre-commit e `gris/tests/test_portal_sem_dialogo_desk.py`) reprova o uso; para cobrir uma API nova, crie o shim em `design-system-init.js` e registre-o em `PORTAL_SHIMS`.

### CSS local da rota
- Use CSS co-localizado (`www/rota.css`) apenas para layout específico da página.
- Prefira classes e tokens Basecoat (`--background`, `--foreground`, `--card`, `--primary`, `--muted`, `--border`, `--ring`, `--radius`) em vez de criar uma camada paralela.
- `gris/public/css/design-system.css`, `gris/public/css/components.css` e `gris/public/components/` são legado/compatibilidade; não usar como primeira opção em nova interface.

### Overflow em cards e contêineres de conteúdo

Quando o conteúdo de um card pode exceder a largura/altura do card (tabelas largas, listas longas, blocos de texto pré-formatado, código), garantir **scroll interno** no contêiner de conteúdo — nunca deixar o card estourar o layout da página.

Padrão recomendado:

```html
<article class="card">
    <section class="p-0 min-w-0">
        <div class="overflow-x-auto">
            <table class="table">…</table>
        </div>
    </section>
</article>
```

Pontos críticos:
- `.card` do Basecoat é `flex flex-col`. Itens flex têm `min-width: auto`, então o filho direto que envolve o conteúdo rolável **precisa** de `min-w-0` para que `overflow-x-auto`/`overflow-y-auto` aninhado funcione.
- Para overflow vertical, aplicar `max-h-*` (ou altura explícita via CSS local) + `overflow-y-auto` no contêiner interno.
- **Manter `overflow: visible` no `.card`** — não usar `overflow-hidden` no card, pois isso clipa elementos sobrepostos que devem extravasar (dialogs ancorados, tooltips, popovers, dropdowns/`combobox`, `select`). Esses componentes posicionam fora do fluxo e dependem do card permanecer visível.

Esta regra **não se aplica** a popovers, combobox, select e tooltip: eles são camadas flutuantes; seu próprio container deve continuar com overflow visível.

## Convenção de nome e auto-carregamento
Para rotas em `www`, use o **mesmo nome base** para arquivos relacionados:

- `minha_pagina.html`
- `minha_pagina.py`
- `minha_pagina.js`
- `minha_pagina.css`

Quando os arquivos coexistem com o mesmo basename:
- o controller Python co-localizado é resolvido automaticamente;
- JS e CSS co-localizados são incluídos automaticamente no render.

### Regras importantes
1. Se o arquivo da rota for `minha-pagina.html`, o módulo Python esperado é `minha_pagina.py` (hífen vira underscore no módulo).
2. O auto-carregamento de `*.js`/`*.css` co-localizado pode ser sobrescrito pelo próprio template ao definir blocos Jinja de script/style.
3. Arquivos Python em `www` não são páginas renderizáveis por si só; são controladores da rota/template correspondente.

## Padrão de separação por rota
Para cada rota web, prefira a organização:

- `www/rota.html` → estrutura visual
- `www/rota.py` → contexto + segurança
- `www/rota.js` → interações do cliente
- `www/rota.css` → estilo local

Para casos não-HTML também suportados em `www`, manter o mesmo padrão de pareamento:
- `robots.txt` + `robots.py`
- `sitemap.xml` + `sitemap.py`
- `website_script.js` + `website_script.py`

## Registro da rota em `gris_route_prefixes` (obrigatório)
Ao criar qualquer nova rota em `gris/www/` (arquivo `<rota>.html` ou pasta `<rota>/`), **é obrigatório** adicionar o prefixo `<rota>` (sem barra inicial) à lista `gris_route_prefixes` em `gris/templates/base.html`.

**Por que:** o template base do Gris só carrega o design system Basecoat em rotas listadas em `gris_route_prefixes`. Rotas fora da lista caem no caminho de páginas Frappe nativas e herdam `website.bundle.css` via `super()`. Se esquecer, sua página Gris renderiza com a aparência do Frappe nativo — sem Basecoat, sem theme-shadcn, sem ícones Lucide.

Esse desenho é proposital: páginas públicas nativas do Frappe (`/login`, `/update-password`, `/me`, `/error`, `/contact`, `/about`, etc.) não devem receber Basecoat para preservar a formatação esperada por cada uma.

**Atenção ao formato:** o Frappe entrega `pathname` no template **sem a barra inicial** (ex.: `"inicio"`, `"projetos/abc"`). Os prefixos em `gris_route_prefixes` seguem o mesmo formato — `"inicio"`, **não** `"/inicio"`.

**Passo a passo ao criar rota nova em `gris/www/`:**
1. Criar `gris/www/<rota>.html` (ou `gris/www/<rota>/index.html`) e o `.py` com `get_context`.
2. Adicionar `"<rota>"` em `gris_route_prefixes` (em `gris/templates/base.html`), seguindo a ordem da lista.
3. Bumpar `design_system_asset_version` em `gris/templates/base.html` para invalidar caches de CSS.
4. Validar em browser via DevTools → Network: na rota nova devem aparecer `basecoat.css`, `theme-shadcn.css`, `lucide.css` carregados; **não** deve aparecer `website.bundle.css`.

## Permissões (regra obrigatória desta skill)
**Sempre validar permissões no backend** (`*.py`), exceto quando o requisito pedir explicitamente que a página seja pública.

Diretriz padrão:
- página privada/autenticada: validar usuário/permissão no `get_context` e redirecionar/bloquear quando necessário;
- página pública: permitir guest somente quando isso estiver explícito no requisito.

Referências de padrão em `www`:
- fluxo protegido: `frappe/www/me.py`, `frappe/www/app.py`;
- fluxo público: `frappe/www/login.py`.

## Contexto server-side (exemplo)
```python
import frappe

def get_context(context):
    context.title = "Minha Página"
    context.data = frappe.get_list("My DocType", filters={"published": 1})

    from gris.api import portal_access
    if not portal_access.user_has_access(frappe.request.path):
        frappe.local.flags.redirect_location = "/login"
        raise frappe.Redirect

    return context
```

## Boas práticas frontend
- Preferir JS vanilla para interações simples.
- Não introduzir framework pesado sem necessidade clara.
- Tratar loading/erro em chamadas assíncronas.
- Manter escopo por rota: evitar CSS/JS global quando o uso for local.
- Usar componentes Basecoat para controles comuns antes de criar markup local.
- Não importar `/assets/gris/design_system/*` nem macros de portal em scripts ou telas Desk.

## Responsividade e identidade visual por dispositivo
- Toda implementação de portal deve funcionar corretamente em **desktop e mobile**.
- A interface deve ser responsiva por padrão (layout fluido, breakpoints e componentes adaptáveis).
- Considerar que a identidade visual é **ligeiramente diferente** entre desktop e mobile (hierarquia, espaçamento, densidade e tamanho de elementos), mantendo coerência da marca.
- As diferenças entre desktop e mobile devem ser intencionais e definidas no CSS da rota/componente, sem quebrar consistência funcional.

## Reuso de componentes
Antes de criar componente novo, revisar:
1. `gris/public/design_system/docs/components-catalog.md`
2. `gris/public/design_system/components/generated/`
3. `gris/public/design_system/components/composed/basecoat-composed.html.jinja`
4. `gris/public/design_system/components/composed/lucide.html.jinja`
5. Legado apenas quando necessário: `gris/public/css/components.css`, `gris/public/css/design-system.css`, `gris/public/components/`

## Checklist obrigatório antes de concluir uma rota
- [ ] Arquivos separados por responsabilidade (`.html/.py/.js/.css`).
- [ ] Nomes alinhados por basename para auto-resolução.
- [ ] Prefixo da rota adicionado em `gris_route_prefixes` em `gris/templates/base.html`, com `design_system_asset_version` bumpado.
- [ ] Permissão validada no backend (exceto quando explicitamente pública).
- [ ] JS/CSS no escopo da rota, sem acoplamento global desnecessário.
- [ ] Componentes Basecoat/macros Jinja reaproveitados quando possível.
- [ ] Nenhum componente/asset do Portal foi introduzido no Desk.
- [ ] Fluxo validado em desktop e mobile.
- [ ] Ajustes de identidade visual por dispositivo aplicados com consistência.

## Anti-padrões (evitar)
- Criar rota em `gris/www/` sem registrá-la em `gris_route_prefixes` em `gris/templates/base.html` — a página renderiza sem o design system Basecoat.
- Criar rota em `www` sem arquivo `*.py` de contexto quando houver qualquer regra de negócio ou acesso.
- Assumir página pública por padrão sem requisito explícito.
- Fazer checagem de permissão apenas no frontend (JS): validação de acesso é backend.
- Misturar CSS/JS inline no HTML quando houver arquivo co-localizado dedicado.
- Usar nomes diferentes entre arquivos da mesma rota (quebra co-location e auto-resolução).
- Duplicar componente já existente em vez de reutilizar macros Basecoat.
- Usar `gris/public/components` ou `components.css` como padrão de nova UI quando existir equivalente em Basecoat.
- Usar `<select>` nativo em página de Portal quando existe a macro `select` do design system.
- Usar `<textarea>` ou `contenteditable` cru quando o formulário do Portal precisa de formatação rica — usar o wrapper `gris.editor.create(...)`.
- Carregar Quill por CDN ou instanciar `new Quill(...)` direto na página — o uso é o vendor local pelo wrapper `gris.editor`.
- Carregar Basecoat ou macros de Portal no Desk para corrigir formulário, list view ou dashboard interno do Frappe.
- Colocar lógica de API pesada diretamente no template em vez de centralizar em Python.
- Entregar página apenas para desktop ou apenas para mobile.
- Forçar identidade visual idêntica entre desktop/mobile quando o canal exige ajustes leves de UI.
