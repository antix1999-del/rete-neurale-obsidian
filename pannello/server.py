#!/usr/bin/env python3
"""Pannello del vault: app locale per agenda, da fare, giornaliera, note e grafo.

Va messo in MioVault/.claude/pannello/ (accanto a .claude/grafo.py della guida).
Uso (dalla cartella MioVault):   python3 .claude/pannello/server.py [--porta 8787] [--no-browser]
Poi apri http://localhost:8787 (si apre da solo). Ferma con Ctrl+C.

Sicurezza: ascolta solo su 127.0.0.1, scrive solo file .md dentro vault/ (mai .obsidian),
accetta modifiche solo dalla sua pagina (header X-Pannello + controllo Host).
Prima di ogni scrittura salva una copia in .claude/pannello/backup/ (tiene le ultime 300).
"""
import json, os, re, subprocess, sys, threading, webbrowser
from datetime import date, datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

QUI = Path(__file__).resolve().parent
RADICE = QUI.parents[1]
VAULT = RADICE / "vault"
AGENDA = VAULT / "personale/agenda.md"
DAFARE = VAULT / "personale/da-fare.md"
GIORN = VAULT / "giornaliere"
MODELLO = VAULT / "_meta/modelli/giornaliera.md"
GRAFO = VAULT / "_meta/grafo.json"
BACKUP = QUI / "backup"
PORTA = int(sys.argv[sys.argv.index("--porta") + 1]) if "--porta" in sys.argv else 8787
LOCK = threading.Lock()


class Errore(Exception):
    def __init__(self, codice, msg):
        super().__init__(msg); self.codice = codice; self.msg = msg


# ---------- file ----------
def nota_path(rel):
    p = (VAULT / rel).resolve()
    if VAULT.resolve() not in p.parents or p.suffix != ".md" or ".obsidian" in p.parts or ".trash" in p.parts:
        raise Errore(400, "Percorso non valido")
    return p

def leggi(p):
    return p.read_text(encoding="utf-8")

def scrivi(p, testo):
    BACKUP.mkdir(exist_ok=True)
    if p.exists():
        nome = datetime.now().strftime("%Y%m%d-%H%M%S-") + str(p.relative_to(VAULT)).replace("/", "__")
        (BACKUP / nome).write_text(leggi(p), encoding="utf-8")
        vecchi = sorted(BACKUP.iterdir())
        for f in vecchi[:-300]:
            f.unlink()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name("." + p.name + ".tmp")
    tmp.write_text(testo, encoding="utf-8")
    os.replace(tmp, p)

def mtime(p):
    return p.stat().st_mtime_ns if p.exists() else 0

def fm(testo):
    m = re.match(r"---\n(.*?)\n---\n?", testo, re.S)
    out = {}
    if m:
        for r in m.group(1).splitlines():
            k = re.match(r'(\w[\w-]*):\s*"?(.*?)"?\s*$', r)
            if k: out[k[1]] = k[2]
    return out


# ---------- agenda ----------
RX_AG = re.compile(r"^- \*\*(\d{2}-\d{2}-\d{4})([^*]*)\*\*\s*—\s*(.*)$")

def dt(s):
    return datetime.strptime(s, "%d-%m-%Y").date()

def sezione(righe, titolo):
    """Indici [inizio, fine) delle righe sotto il titolo dato (fino al prossimo titolo dello stesso livello o superiore)."""
    liv = len(titolo) - len(titolo.lstrip("#"))
    try:
        i = next(k for k, r in enumerate(righe) if r.strip() == titolo)
    except StopIteration:
        raise Errore(500, f"Sezione «{titolo}» non trovata")
    j = i + 1
    while j < len(righe):
        h = re.match(r"^(#+)\s", righe[j])
        if h and len(h[1]) <= liv: break
        j += 1
    return i + 1, j

def voce_agenda(riga, n):
    m = RX_AG.match(riga)
    if not m: return None
    extra = m[2]
    date_all = [m[1]] + re.findall(r"\d{2}-\d{2}-\d{4}", extra)
    ora = re.search(r"ore (\d{1,2}:\d{2})", extra)
    testo = re.sub(r"\s*←\s*\[\[[^\]]*\]\]\s*$", "", m[3])
    return {"riga": n, "raw": riga, "data": m[1], "fine": date_all[-1], "extra": extra.strip(),
            "ora": ora[1] if ora else "", "testo": testo, "uni": "🎓" in m[3]}

def agenda():
    r = leggi(AGENDA).splitlines()
    a, b = sezione(r, "## In arrivo")
    voci = [v for n in range(a, b) if (v := voce_agenda(r[n], n))]
    oggi = date.today()
    for v in voci:
        v["passato"] = dt(v["fine"]) < oggi
    return voci

def agenda_add(d):
    data = d.get("data", "").strip(); ora = d.get("ora", "").strip(); testo = d.get("testo", "").strip()
    try: g = dt(data)
    except ValueError: raise Errore(400, "Data non valida: usa GG-MM-AAAA")
    if not testo: raise Errore(400, "Scrivi cosa c'è da ricordare")
    if ora and not re.fullmatch(r"\d{1,2}:\d{2}", ora): raise Errore(400, "Ora non valida: usa HH:MM")
    testo = testo.replace("\n", " ")
    riga = f"- **{data}{' ore ' + ora if ora else ''}** — {'🎓 ' if d.get('uni') else ''}{testo} ← [[{date.today():%d-%m-%Y}]]"
    r = leggi(AGENDA).splitlines()
    a, b = sezione(r, "## In arrivo")
    altre = [x for x in r[a:b] if x.strip() and not RX_AG.match(x)]
    voci = [x for x in r[a:b] if RX_AG.match(x)] + [riga]
    def chiave(x):
        m = RX_AG.match(x); o = re.search(r"ore (\d{1,2}):(\d{2})", m[2])
        return (dt(m[1]), (int(o[1]), int(o[2])) if o else (99, 99))
    voci.sort(key=chiave)
    r[a:b] = [""] + altre + voci + [""]
    scrivi(AGENDA, "\n".join(r) + "\n")

def _pulisci_vuote(r, titolo):
    a, b = sezione(r, titolo)
    corpo = [x for x in r[a:b] if x.strip()]
    r[a:b] = [""] + corpo + [""]

def agenda_del(d):
    r = leggi(AGENDA).splitlines(); n = int(d["riga"])
    if n >= len(r) or r[n] != d["raw"]: raise Errore(409, "L'agenda è cambiata: ricarico")
    del r[n]; _pulisci_vuote(r, "## In arrivo")
    scrivi(AGENDA, "\n".join(r) + "\n")

def agenda_archivia(_=None):
    r = leggi(AGENDA).splitlines()
    a, b = sezione(r, "## In arrivo")
    passati = [r[n] for n in range(a, b) if (v := voce_agenda(r[n], n)) and dt(v["fine"]) < date.today()]
    if not passati: return 0
    r = [x for x in r if x not in passati]
    a2, _ = sezione(r, "## Archivio")
    passati.sort(key=lambda x: dt(RX_AG.match(x)[1]), reverse=True)
    r[a2:a2] = passati
    _pulisci_vuote(r, "## In arrivo")
    scrivi(AGENDA, "\n".join(r) + "\n")
    return len(passati)


# ---------- da fare ----------
def dafare():
    r = leggi(DAFARE).splitlines(); sez = []; cur = None
    for n, x in enumerate(r):
        if x.startswith("## "):
            cur = {"nome": x[3:].strip(), "voci": []}; sez.append(cur)
        elif cur and (m := re.match(r"^- \[([ xX])\] (.*)$", x)):
            cur["voci"].append({"riga": n, "raw": x, "fatto": m[1] != " ", "testo": m[2]})
    return sez

def _verifica(r, d):
    n = int(d["riga"])
    if n >= len(r) or r[n] != d["raw"]: raise Errore(409, "Il file è cambiato: ricarico")
    return n

def dafare_toggle(d):
    r = leggi(DAFARE).splitlines(); n = _verifica(r, d)
    r[n] = r[n].replace("- [ ]", "- [x]", 1) if r[n].startswith("- [ ]") else re.sub(r"^- \[[xX]\]", "- [ ]", r[n])
    scrivi(DAFARE, "\n".join(r) + "\n")

def dafare_del(d):
    r = leggi(DAFARE).splitlines(); n = _verifica(r, d); del r[n]
    scrivi(DAFARE, "\n".join(r) + "\n")

def dafare_add(d):
    testo = d.get("testo", "").strip().replace("\n", " ")
    if not testo: raise Errore(400, "Voce vuota")
    r = leggi(DAFARE).splitlines()
    a, b = sezione(r, "## " + d["sezione"])
    pos = a
    for n in range(a, b):
        if r[n].startswith("- ["): pos = n + 1
    if pos == a:
        pos = a + 1 if a < len(r) and r[a].strip() == "" else a
    r.insert(pos, f"- [ ] {testo}")
    scrivi(DAFARE, "\n".join(r) + "\n")

def dafare_pulisci(_=None):
    r = leggi(DAFARE).splitlines()
    nuovo = [x for x in r if not re.match(r"^- \[[xX]\] ", x)]
    tolte = len(r) - len(nuovo)
    if tolte: scrivi(DAFARE, "\n".join(nuovo) + "\n")
    return tolte


# ---------- giornaliera ----------
CAMPI = {"studiato": "Studiato", "nonmitorna": "Non mi torna", "ricordo": "Ricordo senza guardare", "esami": "Esami / scadenze"}
SEZ = {"appunti": "### Appunti liberi", "personale": "## Personale"}

def giornaliera_path(g=None):
    g = g or date.today()
    return GIORN / f"{g:%d-%m-%Y}.md"

def giornaliera_crea():
    p = giornaliera_path()
    if not p.exists():
        g = date.today()
        t = leggi(MODELLO).replace("{{date:DD-MM-YYYY}}", f"{g:%d-%m-%Y}").replace("{{date:YYYY-MM-DD}}", f"{g:%Y-%m-%d}")
        scrivi(p, t)
    return p

def giornaliera_add(d):
    testo = d.get("testo", "").strip().replace("\n", " ")
    campo = d.get("campo")
    if not testo: raise Errore(400, "Testo vuoto")
    p = giornaliera_crea(); r = leggi(p).splitlines()
    if campo in CAMPI:
        et = CAMPI[campo]
        try: n = next(k for k, x in enumerate(r) if re.match(r"^- " + re.escape(et) + r":", x))
        except StopIteration: raise Errore(500, f"Riga «{et}» non trovata nella giornaliera")
        resto = r[n].split(":", 1)[1].strip()
        if not resto: r[n] = f"- {et}: {testo}"
        else:
            k = n + 1
            while k < len(r) and r[k].startswith("  "): k += 1
            r.insert(k, f"  - {testo}")
    elif campo in SEZ:
        a, b = sezione(r, SEZ[campo])
        vuota = next((k for k in range(a, b) if r[k].strip() in ("-", "- ")), None)
        if vuota is not None: r[vuota] = f"- {testo}"
        else:
            k = b
            while k > a and r[k - 1].strip() == "": k -= 1
            r.insert(k, f"- {testo}")
    else: raise Errore(400, "Campo sconosciuto")
    scrivi(p, "\n".join(r) + "\n")

def giornaliera_info():
    p = giornaliera_path()
    bozze = sorted(f.name[:-3] for f in GIORN.glob("*.md") if f != p and re.search(r"^stato:\s*bozza", leggi(f), re.M))
    return {"path": str(p.relative_to(VAULT)), "esiste": p.exists(), "bozze": bozze}


# ---------- note e grafo ----------
def note():
    out = []
    for p in VAULT.rglob("*.md"):
        rel = p.relative_to(VAULT)
        if any(x.startswith(".") for x in rel.parts): continue
        t = fm(leggi(p))
        out.append({"path": str(rel), "titolo": t.get("titolo") or p.stem, "cartella": str(rel.parent), "stato": t.get("stato", ""),
                    "mtime": p.stat().st_mtime})
    return sorted(out, key=lambda x: x["path"].lower())

def nota_get(rel):
    p = nota_path(rel)
    if not p.exists(): raise Errore(404, "Nota non trovata")
    return {"path": rel, "testo": leggi(p), "mtime": str(mtime(p))}

def stesso_mtime(vero, dato):
    """Il browser riceve mtime come stringa; versioni vecchie della pagina lo avevano come numero
    arrotondato da JavaScript (precisione ~256 ns a questa grandezza): tollera 1 µs."""
    try: return abs(int(vero) - int(float(dato))) <= 1000 if not isinstance(dato, str) else str(vero) == dato
    except (TypeError, ValueError): return False

def nota_salva(d):
    p = nota_path(d["path"])
    if d.get("nuova"):
        if p.exists(): raise Errore(409, "Esiste già una nota con questo nome")
    elif not stesso_mtime(mtime(p), d.get("mtime")):
        raise Errore(409, "La nota è stata modificata altrove (Obsidian?) dopo che l'hai aperta. Ricaricala prima di salvare.")
    scrivi(p, d["testo"])
    return {"mtime": str(mtime(p))}

def grafo():
    g = json.loads(leggi(GRAFO)); ids = {n["id"] for n in g}; nodes, edges = [], []
    for n in g:
        p = VAULT / n["path"]
        t = leggi(p) if p.exists() else ""
        nodes.append(dict(id=n["id"], t=n["titolo"], k=n["tipo"], c=n["cartella"], p=n["path"], g=n.get("tags") or [],
                          s=fm(t).get("stato", ""), w=len(t.split("---", 2)[-1].split())))
        for c in n.get("collegamenti") or []:
            if c["id"] in ids: edges.append(dict(a=n["id"], b=c["id"], m=c.get("motivo", ""), z=c.get("sezione", "")))
    return {"nodes": nodes, "edges": edges, "data": datetime.fromtimestamp(GRAFO.stat().st_mtime).strftime("%d-%m-%Y %H:%M")}

def esegui(cmd):
    out = subprocess.run(cmd, cwd=RADICE, capture_output=True, text=True, timeout=180)
    return {"ok": out.returncode == 0, "output": (out.stdout + out.stderr).strip()}


# ---------- HTTP ----------
POST = {
    "/api/agenda/add": agenda_add, "/api/agenda/del": agenda_del, "/api/agenda/archivia": agenda_archivia,
    "/api/dafare/toggle": dafare_toggle, "/api/dafare/add": dafare_add, "/api/dafare/del": dafare_del, "/api/dafare/pulisci": dafare_pulisci,
    "/api/giornaliera/add": giornaliera_add, "/api/giornaliera/crea": lambda d: str(giornaliera_crea().relative_to(VAULT)),
    "/api/nota": nota_salva,
    "/api/scan": lambda d: esegui([sys.executable, ".claude/grafo.py", "scan"]),
}

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _host_ok(self):
        return self.headers.get("Host", "") in (f"localhost:{PORTA}", f"127.0.0.1:{PORTA}")

    def _json(self, codice, dati):
        b = json.dumps(dati, ensure_ascii=False).encode()
        self.send_response(codice); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        if not self._host_ok(): return self._json(403, {"errore": "Host non ammesso"})
        u = urlparse(self.path); q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                b = (QUI / "index.html").read_bytes()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
            if u.path == "/api/oggi":
                return self._json(200, {"oggi": f"{date.today():%d-%m-%Y}", "agenda": agenda(), "dafare": dafare(), "giornaliera": giornaliera_info()})
            if u.path == "/api/note": return self._json(200, note())
            if u.path == "/api/nota": return self._json(200, nota_get(q.get("path", [""])[0]))
            if u.path == "/api/grafo": return self._json(200, grafo())
            self._json(404, {"errore": "Non trovato"})
        except Errore as e: self._json(e.codice, {"errore": e.msg})
        except Exception as e: self._json(500, {"errore": str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        if not self._host_ok() or self.headers.get("X-Pannello") != "1": return self._json(403, {"errore": "Richiesta non ammessa"})
        f = POST.get(u.path)
        if not f: return self._json(404, {"errore": "Non trovato"})
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            with LOCK: r = f(d)
            self._json(200, {"ok": True, "risultato": r})
        except Errore as e: self._json(e.codice, {"errore": e.msg})
        except Exception as e: self._json(500, {"errore": str(e)})


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORTA), H)
    url = f"http://localhost:{PORTA}"
    print(f"Pannello del vault su {url}  (Ctrl+C per fermarlo)")
    if "--no-browser" not in sys.argv: threading.Timer(.6, lambda: webbrowser.open(url)).start()
    try: srv.serve_forever()
    except KeyboardInterrupt: print("\nFermato.")
