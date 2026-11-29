const { chromium } = require("playwright");
const BASE = "http://127.0.0.1:8000";
const OUT = process.argv[2];
const ONLY = process.argv[3] || "";
const problemas = [];

async function novaPagina(browser, opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, locale: "pt-BR", ...opts });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => problemas.push("JS: " + e.message));
  page.on("console", (m) => m.type() === "error" && problemas.push("console: " + m.text()));
  page.on("response", (r) => r.status() >= 400 && !r.url().includes("favicon") && problemas.push(r.status() + " " + r.url()));
  return { ctx, page };
}
async function login(page, usr, pwd) {
  await page.goto(BASE + "/login");
  const s = await page.evaluate(async ([usr, pwd]) => (await fetch("/api/method/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ usr, pwd }) })).status, [usr, pwd]);
  if (s !== 200) throw new Error("login falhou " + usr);
}
let n = 0;
async function shot(page, nome, opts = {}) {
  n += 1;
  const arq = `${OUT}/${String(n).padStart(2, "0")}-${nome}.png`;
  await page.waitForTimeout(400);
  if (opts.el) await page.locator(opts.el).screenshot({ path: arq });
  else await page.screenshot({ path: arq, fullPage: !!opts.full });
  console.log("print", arq);
}
async function escolher(page, id, valor) {
  await page.click(`#${id} > button`);
  await page.click(`#${id} [role=option][data-value="${valor}"]`);
}
async function toastSome(page) { await page.waitForTimeout(300); }

(async () => {
  const browser = await chromium.launch();

  // 1. Mural sem login (o que qualquer pessoa vê)
  {
    const { ctx, page } = await novaPagina(browser);
    await page.goto(BASE + "/recados", { waitUntil: "networkidle" });
    await shot(page, "mural-sem-login", { full: true });
    await ctx.close();
  }

  // 2. Gestora entra na gestão
  const { ctx, page } = await novaPagina(browser);
  await login(page, "gestora.recados@exemplo.org", "Recados@2026");
  await page.goto(BASE + "/recados/gestao", { waitUntil: "networkidle" });
  await shot(page, "gestao-lista-inicial", { full: true });

  // 3. Configurações: liga o WhatsApp e reduz o limite
  await page.click("text=Configurações");
  await shot(page, "gestao-configuracoes-antes", { full: true });
  await page.locator("#config-whatsapp input[type=checkbox]").check({ force: true });
  await page.fill("#config-limite", "15");
  await page.click("#btn-salvar-config");
  await page.waitForTimeout(1200);
  await shot(page, "gestao-configuracoes-salvas", { full: true });
  await page.reload({ waitUntil: "networkidle" });

  // 4. Novo recado: chefes da Alcateia e escotistas, com grupo de WhatsApp
  await page.click("[data-acao=novo]");
  await page.waitForSelector("#dialog-recado[open] > div");
  await page.waitForTimeout(1200);
  await page.fill("#recado-titulo", "Saída de campo da Alcateia: Parque do Ibirapuera");
  await escolher(page, "recado-categoria", "Evento");
  await escolher(page, "recado-status", "Publicado");
  const ed = page.locator("#recado-conteudo-editor .ProseMirror").last();
  await ed.click();
  await page.keyboard.type("Saída de campo no domingo, 14/12, das 9h às 15h. Levar lanche, água e uniforme completo.");
  await page.locator("#dialog-recado > div section").first().evaluate(e=>e.scrollTop=0);
  await shot(page, "dialog-novo-recado-topo", { el: "#dialog-recado > div" });
  await page.evaluate(() => {
    document.getElementById("recado-expira-em").value = "2026-12-14T18:00";
  });
  await escolher(page, "publico-tipo", "Responsáveis");
  await escolher(page, "publico-secao", "Alcateia Lua Cheia");
  await page.click("#btn-adicionar-publico");
  await escolher(page, "publico-tipo", "Chefes de seção");
  await escolher(page, "publico-ramo", "Lobinho");
  await page.click("#btn-adicionar-publico");
  await page.locator('#recado-grupos input[value="120363000000000103@g.us"]').check();
  await page.locator("#recado-individual input[type=checkbox]").check({ force: true });
  await page.click("#btn-previa");
  await page.waitForTimeout(1200);
  await page.locator("#dialog-recado fieldset").last().scrollIntoViewIfNeeded(); await page.locator("#dialog-recado > div section").first().evaluate(e=>e.scrollTop=e.scrollHeight);
  await shot(page, "dialog-novo-recado-publico-whatsapp", { el: "#dialog-recado > div" });
  await page.click("#btn-salvar-recado");
  await page.waitForTimeout(1500);
  await shot(page, "gestao-recado-criado", { full: true });

  // 5. Prévia acima do limite: todos os responsáveis
  await page.click("[data-acao=novo]");
  await page.waitForSelector("#dialog-recado[open] > div");
  await page.fill("#recado-titulo", "Rematrícula 2027");
  await escolher(page, "publico-tipo", "Associados ativos");
  await page.click("#btn-adicionar-publico");
  await escolher(page, "publico-tipo", "Responsáveis");
  await page.click("#btn-adicionar-publico");
  await page.locator("#recado-individual input[type=checkbox]").check({ force: true });
  await page.click("#btn-previa");
  await page.waitForTimeout(1200);
  await page.locator("#dialog-recado fieldset").last().scrollIntoViewIfNeeded(); await page.locator("#dialog-recado > div section").first().evaluate(e=>e.scrollTop=e.scrollHeight);
  await shot(page, "dialog-previa-acima-do-limite", { el: "#dialog-recado > div" });
  // Tentativa de publicar sem público: validação
  await page.click("[data-dialog-cancel=dialog-recado]");
  await page.click("[data-acao=novo]");
  await page.fill("#recado-titulo", "Recado sem público");
  await escolher(page, "recado-status", "Publicado");
  await page.click("#btn-salvar-recado");
  await page.waitForTimeout(500);
  await shot(page, "validacao-publicar-sem-publico");
  await page.click("[data-dialog-cancel=dialog-recado]");

  // 6. Fixar, mover e publicar o rascunho, arquivar
  const linha = (t) => page.locator(".ger-recados__item, [data-name]").filter({ hasText: t }).first();
  const acao = async (titulo, sel) => {
    const item = page.locator("li.ger-recados__linha").filter({ hasText: titulo }).first();
    await item.locator(sel).first().click();
    await page.waitForTimeout(1200);
  };
  await acao("Mudança no horário", "[data-acao=fixar]");
  await shot(page, "gestao-fixado", { full: true });
  await acao("Reunião de escotistas", '[data-acao=mover][data-direcao="-1"]');
  await shot(page, "gestao-reordenado", { full: true });
  await acao("Calendário de atividades 2027", "[data-acao=status][data-status=Publicado]");
  await acao("Campanha do agasalho", "[data-acao=status][data-status=Arquivado]");
  await page.click("[data-filtro=encerrados]");
  await shot(page, "gestao-filtro-encerrados", { full: true });
  await page.click("[data-filtro=no_ar]");
  await shot(page, "gestao-filtro-no-ar", { full: true });
  await page.click("[data-filtro=ativos]");
  await page.fill("#recados-busca", "reunião");
  await shot(page, "gestao-busca", { full: true });
  await page.fill("#recados-busca", "");

  // 7. Editar e agendar
  await acao("Reunião de pais da Alcateia", "[data-acao=editar]");
  await page.waitForSelector("#dialog-recado[open] > div");
  await page.evaluate(() => { document.getElementById("recado-publicar-em").value = "2026-12-03T08:00"; });
  await page.waitForTimeout(300);
  await shot(page, "dialog-editar-agendar", { el: "#dialog-recado > div" });
  await page.click("#btn-salvar-recado");
  await page.waitForTimeout(1500);
  await page.click("[data-filtro=agendado]");
  await shot(page, "gestao-filtro-agendados", { full: true });
  await page.click("[data-filtro=ativos]");

  // 8. Excluir
  await page.click("[data-filtro=encerrados]");
  await acao("Troca de uniformes", "[data-acao=editar]");
  await page.click("#btn-excluir-recado");
  await page.waitForSelector("#dialog-excluir-recado[open] > div");
  await shot(page, "dialog-excluir");
  await page.click("#btn-confirmar-exclusao");
  await page.waitForTimeout(1500);
  await shot(page, "gestao-apos-exclusao", { full: true });
  await page.click("[data-filtro=ativos]");
  await shot(page, "gestao-lista-final", { full: true });

  // 9. Mural visto pela gestora (logada)
  await page.goto(BASE + "/recados", { waitUntil: "networkidle" });
  await shot(page, "mural-gestora-logada", { full: true });
  await ctx.close();

  // 10. Mural visto pela mãe de um lobinho
  {
    const { ctx, page } = await novaPagina(browser);
    await login(page, "mae.lobinho@exemplo.org", "Recados@2026");
    await page.goto(BASE + "/recados", { waitUntil: "networkidle" });
    await shot(page, "mural-responsavel-alcateia", { full: true });
    await page.goto(BASE + "/recados/gestao", { waitUntil: "networkidle" });
    await shot(page, "gestao-sem-papel-403");
    await ctx.close();
  }
  // 11. Mural sem login, depois das mudanças, e no celular
  {
    const { ctx, page } = await novaPagina(browser);
    await page.goto(BASE + "/recados", { waitUntil: "networkidle" });
    await shot(page, "mural-sem-login-depois", { full: true });
    await ctx.close();
  }
  {
    const { devices } = require("playwright");
    const { ctx, page } = await novaPagina(browser, { ...devices["iPhone 13"], deviceScaleFactor: undefined });
    await page.goto(BASE + "/recados", { waitUntil: "networkidle" });
    await shot(page, "mural-celular", { full: true });
    await ctx.close();
  }
  await browser.close();
  console.log("PROBLEMAS:\n" + [...new Set(problemas)].join("\n"));
})().catch((e) => { console.error("FALHOU:", e.message); console.log("PROBLEMAS:\n" + [...new Set(problemas)].join("\n")); process.exit(1); });
