s = open("shell.html").read()
s = s.replace("/*CSS*/", open("base.css").read() + "\n" + open("pages.css").read())
s = s.replace("<!--ICONS-->", open("icons.svg").read())
s = s.replace(
	"/*JS*/", open("app.js").read() + "\n" + open("pages1.js").read() + "\n" + open("pages2.js").read()
)
open("index.html", "w").write(s)
open("_preview.html", "w").write(
	'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>'
	+ s
	+ "</body></html>"
)
print(len(s))
