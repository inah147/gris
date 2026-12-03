# Tokens de Marca do GRIS

## Fonte da verdade
- `gris/public/design_system/css/theme-gris.css` — identidade atual (redesign 2026-12): tokens claro/escuro, fontes e ajustes dos componentes Basecoat. Carregado por último e **fora de `@layer`**, por isso vence o Basecoat. Mude cor, raio e fonte aqui.
- `gris/public/design_system/css/theme-shadcn.css` — base herdada; os valores de cor dele são sobrescritos pelo `theme-gris.css`.
- `gris/public/design_system/css/basecoat.css`
- `gris/public/design_system/css/lucide.css`

`theme-shadcn.css` define a identidade visual do Portal sobre Basecoat. `basecoat.css` fornece classes e tokens compilados. Não impor hex hardcoded na skill: se a marca mudar, atualize o tema canônico.

## Tokens principais
### Superfícies e texto
- `--background`
- `--foreground`
- `--card`
- `--card-foreground`
- `--popover`
- `--popover-foreground`

### Ações e estados
- `--primary`
- `--primary-foreground`
- `--secondary`
- `--secondary-foreground`
- `--destructive`
- `--accent`
- `--accent-foreground`
- `--muted`
- `--muted-foreground`

### Estrutura
- `--border`
- `--input`
- `--ring`
- `--radius`

### Sidebar e gráficos
- `--sidebar*`
- `--chart-1` até `--chart-5`

## Tipografia
- O Portal usa Figtree local via `@font-face` em `theme-shadcn.css`.
- Use `--font-sans` e classes Basecoat para escala, peso e ritmo.
- Evite definir família tipográfica local em página, exceto por necessidade pontual e justificada.

## Radius, foco e motion
- Radius vem de `--radius` e derivados (`--radius-sm`, `--radius-md`, `--radius-lg`, `--radius-xl`).
- Foco deve usar `--ring`/estados Basecoat, nunca ficar invisível.
- Transições devem seguir o padrão Basecoat e não criar animações locais ruidosas.

## Compatibilidade legado
`gris/public/css/design-system.css` ainda pode existir para páginas antigas. Em nova UI, use Basecoat como fonte primária; só mencione tokens legados quando estiver mantendo página que já depende deles.

## Regras de uso
1. Nunca usar valor hardcoded se já existir token equivalente.
2. Ao criar novo token, preferir adicioná-lo ao tema canônico em vez de CSS local disperso.
3. Evitar “quase igual”: reutilizar token existente para preservar consistência.
4. Em estado de foco/hover/active, usar estados e classes Basecoat antes de inventar variações.

## Anti-padrões
- Definir `color: #...` direto em componente compartilhado sem necessidade.
- Misturar tokens legados e Basecoat sem motivo claro.
- Aplicar sombras densas em telas mobile sem justificativa.


## Identidade do redesign (2026-12)
Decisões do dono do produto (ver `PRODUCT.md` › Brand Commitments e o gabarito em `.impeccable/gabarito/`):
- **Fontes**: títulos e números de destaque em **Bricolage Grotesque** (`--font-heading`, corte de título com `font-variation-settings: "opsz" 72` no `h1`); texto de interface em **Figtree** (`--font-sans`). Ambas servidas de `design_system/fonts/` (nunca Google Fonts).
- **Pesos**: títulos 600, rótulos e botões 500, texto 400. Nada de 700/800.
- **Cores**: fundo branco; ação `--primary` (#1f6aa5 claro, #64b2e8 escuro); estados com par fundo/tinta (`--success-bg/--success-ink`, `--warning-*`, `--destructive-*`); neutros `--soft`, `--soft-2`, `--card-line`; `--tint`/`--tint-foreground` para destaque suave. `--ramo-*` são intocáveis e só aparecem junto do nome do ramo.
- **Raios**: `--radius` 10px → botões e campos 10 (`--radius-lg`), selos 6 (`--radius-sm`), cartões e diálogos 14 (`--radius-xl`). Botão não é pílula.
- **Profundidade**: cartão = borda `--card-line` quase invisível + `--shadow-card`; popover/menu = `--shadow-pop`.
