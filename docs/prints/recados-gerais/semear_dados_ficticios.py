import frappe
from frappe.utils import add_to_date, now_datetime

agora = now_datetime()

def user(email, first, last, roles):
    if not frappe.db.exists("User", email):
        frappe.get_doc({"doctype":"User","email":email,"first_name":first,"last_name":last,
                        "send_welcome_email":0,"user_type":"Website User"}).insert(ignore_permissions=True)
    u = frappe.get_doc("User", email)
    u.set("roles", [])
    for r in roles: u.append("roles", {"role": r})
    u.new_password = "Recados@2026"
    u.save(ignore_permissions=True)

def assoc(nome, cat, email=None, tel=None, **c):
    if frappe.db.exists("Associado", {"nome_completo": nome}):
        return frappe.db.get_value("Associado", {"nome_completo": nome})
    d = frappe.get_doc({"doctype":"Associado","nome_completo":nome,"cpf":frappe.generate_hash(length=11),
        "data_de_nascimento":"2015-03-10" if cat=="Beneficiário" else "1988-05-20",
        "categoria":cat,"status_no_grupo":"Ativo","telefone":tel,
        "historico_no_grupo":[{"data_de_ingresso":"2022-02-01"}], **c}).insert(ignore_permissions=True)
    if email: frappe.db.set_value("Associado", d.name, "id_escoteiros", email, update_modified=False)
    return d.name

def resp(nome, email, cel, jovens):
    if frappe.db.exists("Responsavel", {"email": email}): return
    r = frappe.get_doc({"doctype":"Responsavel","nome_completo":nome,"cpf":frappe.generate_hash(length=11),
                        "email":email,"celular":cel}).insert(ignore_permissions=True)
    for j in jovens:
        frappe.get_doc({"doctype":"Responsavel Vinculo","responsavel":r.name,"beneficiario_associado":j}).insert(ignore_permissions=True)

# Usuários da simulação
user("gestora.recados@exemplo.org", "Marina", "Gestora", ["Gestor de Recados"])
user("mae.lobinho@exemplo.org", "Paula", "Responsável", [])
user("sem.papel@exemplo.org", "Carlos", "Visitante", [])

# Seções e jovens (dados fictícios)
secoes = [("Alcateia Lua Cheia","Lobinho"),("Tropa Guaraní","Escoteiro"),
          ("Tropa Sênior Everest","Sênior"),("Clã Aurora","Pioneiro"),("Colônia Arco-Íris","Filhotes")]
jovens = {}
for i,(s,r) in enumerate(secoes):
    for k in range(1,4):
        jovens.setdefault(s, []).append(assoc(f"Jovem {k} {s}", "Beneficiário", secao=s, ramo=r))
# Escotistas / chefes / dirigentes
assoc("Akelá Simulação", "Escotista", tel="11990000001", funcao="Chefe de Seção", secao="Alcateia Lua Cheia", ramo="Lobinho")
assoc("Assistente Tropa Simulação", "Escotista", tel="11990000002", funcao="Assistente de Seção", secao="Tropa Guaraní", ramo="Escoteiro")
assoc("Chefe Tropa Simulação", "Escotista", tel="11990000003", funcao="Chefe de Seção", secao="Tropa Guaraní", ramo="Escoteiro")
assoc("Diretora Simulação", "Dirigente", tel="11990000004", funcao="Diretora Presidente")
# Responsáveis
for n,(s,_) in enumerate(secoes):
    for k,j in enumerate(jovens[s]):
        email = "mae.lobinho@exemplo.org" if (s=="Alcateia Lua Cheia" and k==0) else f"resp{n}{k}@exemplo.org"
        resp(f"Responsável {k+1} {s}", email, f"1198000{n}{k}00", [j])

# Configurações do mural: WhatsApp desligado durante a semeadura (nada enfileira)
st = frappe.get_single("Configuracoes de Recados")
st.whatsapp_habilitado = 0
st.limite_envio_individual = 30
st.set("grupos_permitidos", [])
for rot, jid in [("Recados Gerais — Famílias","120363000000000101@g.us"),
                 ("Escotistas do Grupo","120363000000000102@g.us"),
                 ("Alcateia Lua Cheia — Famílias","120363000000000103@g.us")]:
    st.append("grupos_permitidos", {"rotulo": rot, "grupo_jid": jid})
st.save()

frappe.db.delete("Recado")
def recado(titulo, **c):
    publicos = c.pop("publicos", [])
    grupos = c.pop("grupos", [])
    d = frappe.get_doc({"doctype":"Recado","titulo":titulo,"publicos":publicos,"grupos_whatsapp":grupos, **c})
    d.insert(ignore_permissions=True)
    return d

G1 = {"rotulo":"Recados Gerais — Famílias","grupo_jid":"120363000000000101@g.us"}
r1 = recado("Inscrições abertas para o Acampamento de Verão", categoria="Evento", status="Publicado", para_todos=1, fixado=1,
    conteudo="<p>O <strong>Acampamento de Verão</strong> será de 16 a 19 de janeiro, no Sítio Escoteiro. Inscrições até <strong>15/12</strong> pelo portal.</p><ul><li>Valor: R$ 280,00</li><li>Ficha médica atualizada obrigatória</li></ul>",
    publicar_em=add_to_date(agora, days=-3), grupos=[G1])
frappe.db.set_value("Recado", r1.name, {"whatsapp_enviado_em": add_to_date(agora, days=-3), "whatsapp_resumo": "1 grupo"}, update_modified=False)
recado("Mudança no horário das atividades de sábado", categoria="Urgente", status="Publicado", para_todos=1,
    conteudo="<p>A partir de <strong>5/12</strong>, as atividades de sábado começam às <strong>14h</strong> e terminam às 17h30.</p>",
    publicar_em=add_to_date(agora, days=-1))
recado("Reunião de pais da Alcateia", categoria="Aviso", status="Publicado", para_todos=0,
    publicos=[{"tipo":"Responsáveis","secao":"Alcateia Lua Cheia"}],
    conteudo="<p>Reunião com as famílias da Alcateia no sábado, 6/12, às 13h, na sede. Pauta: planejamento de 2027.</p>",
    publicar_em=add_to_date(agora, days=-2))
recado("Reunião de escotistas: planejamento 2027", categoria="Aviso", status="Publicado", para_todos=0,
    publicos=[{"tipo":"Escotistas"},{"tipo":"Dirigentes"}],
    conteudo="<p>Reunião geral de escotistas e dirigentes na quarta, 10/12, às 20h, on-line.</p>",
    publicar_em=add_to_date(agora, days=-1, hours=-4))
recado("Campanha do agasalho", categoria="Informativo", status="Publicado", para_todos=1,
    conteudo="<p>Traga agasalhos em bom estado para a sede até o fim do mês.</p>",
    publicar_em=add_to_date(agora, days=4))
recado("Calendário de atividades 2027", categoria="Informativo", status="Rascunho",
    conteudo="<p>Rascunho do calendário — falta confirmar as datas dos acampamentos.</p>")
recado("Festa de fim de ano 2025", categoria="Evento", status="Publicado", para_todos=1,
    conteudo="<p>Festa de confraternização.</p>",
    publicar_em="2025-12-01 08:00:00", expira_em="2025-12-20 23:59:59")
recado("Troca de uniformes (encerrada)", categoria="Aviso", status="Arquivado", para_todos=1,
    conteudo="<p>Bazar de troca de uniformes.</p>")
print("ok", frappe.db.count("Recado"))
