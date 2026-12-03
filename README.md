# La «rete neurale» su Obsidian

Guida per costruire un secondo cervello in Obsidian: tante note, collegate tra loro, che nel grafo sembrano una rete neurale. Claude Code propone i collegamenti leggendo le note, tu li approvi.

Non è una rete neurale in senso informatico (non si addestra niente): è un **grafo della conoscenza**.

## L'idea in 4 regole

1. **Le cartelle restano l'ordine principale.** Il grafo si aggiunge sopra, non le sostituisce.
2. **L'IA propone, tu approvi.** Nessun collegamento entra in una nota senza il tuo sì.
3. **Ogni collegamento ha un motivo scritto.** «Stesso argomento» non basta.
4. **I file originali (PDF, slide, ecc.) non si toccano.** Claude scrive solo note `.md`.

## Cosa serve

- [Obsidian](https://obsidian.md)
- [Claude Code](https://claude.com/claude-code)
- Python 3 con `pyyaml` (`pip install pyyaml`, oppure `sudo apt install python3-yaml`)

Su Windows scrivi `python` al posto di `python3`.

---

## 1. Crea le cartelle

```
MioVault/                  ← questa cartella la apri in Obsidian
├── CLAUDE.md              ← regole per Claude
├── .claude/
│   ├── grafo.py           ← lo script
│   ├── pannello/          ← app locale (parte 9, facoltativa)
│   └── commands/
│       ├── collega.md
│       └── approva.md
├── MATERIALE/             ← PDF, slide, file originali
└── vault/                 ← le note
    ├── universita/
    │   ├── anno1/         ← un riassunto per materia
    │   ├── materiali/     ← formulari, domande d'orale, esercizi
    │   └── sintesi/       ← note «ponte» tra più materie
    ├── letture/           ← libri, articoli, video
    ├── idee/
    ├── hobby/
    ├── mezzi/             ← una nota per auto, moto, bici (parte 8)
    ├── personale/         ← agenda e cose da fare (parte 8)
    ├── giornaliere/       ← la pagina di ogni giorno (parte 8)
    ├── media/             ← immagini
    └── _meta/             ← file di servizio
        ├── pending.md     ← proposte in attesa
        └── vocabolario.md ← elenco dei tag usati
```

Adatta le cartelle a quello che studi tu.

## 2. Come è fatta una nota

Ogni nota inizia con queste proprietà:

```yaml
---
id: sintesi-circuiti-magnetici
titolo: "Sintesi — Circuiti magnetici"
tipo: concetto
cartella: universita/sintesi
tags: [elettrotecnica, trasformatore]
stato: attivo
---
```

| Campo | Valori |
|---|---|
| `id` | unico in tutto il vault, non cambiarlo più |
| `tipo` | `concetto`, `risorsa`, `idea`, `log`, `riassunto` |
| `cartella` | percorso della nota dentro `vault/` |
| `stato` | `bozza`, `attivo`, `archiviato` |
| `fonte` | obbligatoria per i riassunti (libro, docente, anno) |

Quando un collegamento viene approvato, lo script aggiunge da solo:

```yaml
collegamenti:
  - id: riassunto-fisica-2
    motivo: "La riluttanza discende dalla legge di Ampère"
    sezione: "4. Il campo magnetico"     # facoltativa
link:
  - "[[vault/universita/anno1/fisica-2#4. Il campo magnetico|fisica-2]]"
```

- `collegamenti` è il dato vero.
- `link` è generato dallo script ed è ciò che disegna le linee nel grafo. **Non modificarlo a mano.**

Consiglio: nei riassunti numera i titoli (`## 1. Titolo`, `### 1.1 Titolo`), così un collegamento può puntare al capitolo esatto.

## 3. Lo script — salvalo in `.claude/grafo.py`

```python
#!/usr/bin/env python3
"""Gestione del grafo: scan | nuove | fatto | collega | sync"""
import hashlib, json, re, sys
from pathlib import Path
import yaml

VAULT = Path(__file__).resolve().parent.parent / "vault"
META = VAULT / "_meta"
CARTELLE = ["universita", "letture", "idee", "hobby"]  # aggiungi le tue
OBBLIGATORI = ["id", "titolo", "tipo", "cartella", "tags", "stato"]
FM = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)


def leggi(path):
    testo = path.read_text(encoding="utf-8-sig")
    m = FM.match(testo)
    if not m:
        raise ValueError("frontmatter assente o non chiuso")
    dati = yaml.safe_load(m.group(1))
    if not isinstance(dati, dict):
        raise ValueError("frontmatter vuoto")
    return dati, testo[m.end():]


def scrivi(path, dati, corpo):
    testa = yaml.safe_dump(dati, sort_keys=False, allow_unicode=True)
    path.write_text("---\n" + testa + "---\n" + corpo, encoding="utf-8")


def scan():
    nodi, errori = {}, []
    for cartella in CARTELLE:
        for path in sorted((VAULT / cartella).rglob("*.md")):
            rel = path.relative_to(VAULT).as_posix()
            try:
                dati, _ = leggi(path)
                manca = [c for c in OBBLIGATORI if dati.get(c) is None]
                if manca:
                    raise ValueError("campi mancanti: " + ", ".join(manca))
                if dati["tipo"] == "riassunto" and not dati.get("fonte"):
                    raise ValueError("un riassunto deve avere 'fonte'")
                if dati["id"] in nodi:
                    raise ValueError(f"id duplicato: {dati['id']}")
            except (ValueError, yaml.YAMLError) as e:
                errori.append(f"{rel}: {e}")
                continue
            nodi[dati["id"]] = {
                **{c: dati[c] for c in OBBLIGATORI},
                "path": rel,
                "collegamenti": dati.get("collegamenti") or [],
                "hash": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
    META.mkdir(parents=True, exist_ok=True)
    (META / "grafo.json").write_text(
        json.dumps(list(nodi.values()), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    return nodi, errori


def aggiorna_link(dati, nodi):
    """Rigenera 'link' da 'collegamenti' ed elimina quelli verso note sparite."""
    validi = [c for c in dati.get("collegamenti") or [] if c["id"] in nodi]
    link = []
    for c in validi:
        percorso = nodi[c["id"]]["path"][:-3]
        ancora = f"#{c['sezione']}" if c.get("sezione") else ""
        link.append(f"[[vault/{percorso}{ancora}|{Path(percorso).name}]]")
    for chiave, valore in (("collegamenti", validi), ("link", link)):
        if valore:
            dati[chiave] = valore
        else:
            dati.pop(chiave, None)


def collega(da, a, motivo, sezione=None):
    nodi, _ = scan()
    if da not in nodi or a not in nodi or da == a:
        sys.exit(f"Collegamento non valido: {da} -> {a}")
    path = VAULT / nodi[da]["path"]
    dati, corpo = leggi(path)
    voce = {"id": a, "motivo": motivo}
    if sezione:
        voce["sezione"] = sezione
    altri = [c for c in dati.get("collegamenti") or [] if c["id"] != a]
    dati["collegamenti"] = altri + [voce]
    aggiorna_link(dati, nodi)
    scrivi(path, dati, corpo)
    scan()
    print(f"Collegato: {da} -> {a}")


def sync():
    nodi, _ = scan()
    for n in nodi.values():
        path = VAULT / n["path"]
        dati, corpo = leggi(path)
        prima = (dati.get("collegamenti"), dati.get("link"))
        aggiorna_link(dati, nodi)
        if (dati.get("collegamenti"), dati.get("link")) != prima:
            scrivi(path, dati, corpo)
            print("Aggiornata:", n["path"])
    scan()


def stato():
    f = META / ".stato.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else "scan"), sys.argv[2:]
    if cmd == "scan":
        nodi, errori = scan()
        archi = sum(len(n["collegamenti"]) for n in nodi.values())
        print(f"Note: {len(nodi)}  Collegamenti: {archi}")
        for e in errori:
            print("  ESCLUSA", e)
    elif cmd == "nuove":  # note nuove o modificate
        visto = stato()
        for i, n in scan()[0].items():
            if visto.get(i) != n["hash"]:
                print(i, "->", n["path"])
    elif cmd == "fatto" and args:  # segna le note come già analizzate
        nodi, visto = scan()[0], stato()
        visto.update({i: nodi[i]["hash"] for i in args if i in nodi})
        (META / ".stato.json").write_text(json.dumps(visto, indent=2), encoding="utf-8")
    elif cmd == "collega" and len(args) in (3, 4):
        collega(*args)
    elif cmd == "sync":
        sync()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
```

| Comando | A cosa serve |
|---|---|
| `python3 .claude/grafo.py scan` | controlla le note e aggiorna `grafo.json` |
| `python3 .claude/grafo.py nuove` | elenca le note nuove o modificate |
| `python3 .claude/grafo.py fatto ID...` | le segna come analizzate |
| `python3 .claude/grafo.py collega DA A "motivo" ["sezione"]` | scrive un collegamento approvato |
| `python3 .claude/grafo.py sync` | ripara i link dopo aver cancellato o spostato note |

## 4. Le regole per Claude — `CLAUDE.md`

```markdown
# Il mio vault Obsidian

- Le note stanno in `vault/`. Non riorganizzare le cartelle di tua iniziativa.
- Non modificare, spostare o cancellare i file originali (PDF, slide, ecc.).
- Ogni nota nuova ha il frontmatter: id, titolo, tipo, cartella, tags, stato.
- Prima di creare un tag, controlla `vault/_meta/vocabolario.md`.
- I collegamenti si scrivono SOLO con `.claude/grafo.py collega`, dopo la mia
  approvazione. Non modificare mai a mano la proprietà `link`.
- Se un PDF è una scansione illeggibile, dimmelo prima di riassumerlo.
- Rispondi in italiano.
```

## 5. I due comandi

### `.claude/commands/collega.md`

```markdown
---
description: Propone collegamenti tra le note
---
1. Esegui `python3 .claude/grafo.py nuove`. Se non esce nulla, fermati.
2. Per ogni nota elencata leggi il testo completo e confrontalo con TUTTE le
   note di `vault/_meta/grafo.json`, anche di materie diverse. In caso di
   dubbio leggi anche l'altra nota.
3. Proponi solo legami concettuali veri (una applica, generalizza, dimostra o
   contraddice l'altra). Un tag in comune non basta. Massimo 5 per nota.
4. Scrivi le proposte in `vault/_meta/pending.md`: id origine, id destinazione,
   eventuale sezione (titolo esatto), motivo specifico, confidenza
   alta/media/bassa. Non toccare le note.
5. Esegui `python3 .claude/grafo.py fatto <id analizzati>` e riassumi.
```

### `.claude/commands/approva.md`

```markdown
---
description: Approvo o rifiuto i collegamenti proposti
---
1. Leggi `vault/_meta/pending.md`.
2. Chiedimi per ogni proposta: Approva, Rifiuta o Salta. Mostra i titoli delle
   due note, il motivo e la confidenza.
3. Per ogni approvata esegui
   `python3 .claude/grafo.py collega <da> <a> "<motivo>" ["<sezione>"]`.
4. Togli da pending.md approvate e rifiutate; le saltate restano.
5. Esegui `python3 .claude/grafo.py fatto <id delle note modificate>`.
```

## 6. Imposta Obsidian

1. **Apri la cartella** → scegli `MioVault`.
2. Apri la **vista grafo** (`Ctrl+G`).
3. In **Gruppi** assegna un colore a ogni zona, per esempio:
   - `path:universita/materiali` → blu
   - `path:universita/sintesi` → viola
   - `path:_meta` → grigio
   - `path:idee` → verde
4. Filtri: mostra i **tag**, nascondi allegati e note **orfane**.
5. In **Forze** alza la distanza dei collegamenti (circa 250) per un grafo più arioso.

### Estensioni da installare

In Obsidian: **Impostazioni** → **Plugin della community** → attiva i plugin della community → **Sfoglia** → cerca il nome → **Installa** → **Abilita**.

**Quelle che uso:**

| Estensione | A cosa serve |
|---|---|
| **Homepage** | all'avvio apre la nota che scegli (la giornaliera di oggi) |
| **Calendar** | calendario laterale per sfogliare le note giornaliere |
| **Full Calendar** | calendario completo dentro Obsidian, anche da calendari online |
| **Explorer Hider** | nasconde file e cartelle dall'elenco a sinistra |

**Facoltative, se ti servono:**

| Estensione | A cosa serve |
|---|---|
| **Latex Suite** | scrivere formule molto più in fretta |
| **PDF++** | evidenziare e annotare i PDF, con link al punto esatto |
| **Terminal** | terminale dentro Obsidian, per avviare `claude` senza uscire (da computer) |
| **Global Search and Replace** | cerca e sostituisci in tutto il vault |

**Plugin integrati** (Impostazioni → Plugin principali), da tenere attivi: Vista grafo, Backlink, Link in uscita, Tag, Proprietà, Note giornaliere, Modelli, Canvas, Segnalibri, Struttura.

**Tema** (Impostazioni → Aspetto → Temi → Gestisci): **Things**.

Il grafo funziona anche senza nessuna estensione della community.

## 7. Uso di tutti i giorni

Apri il terminale nella cartella `MioVault`, avvia `claude`, poi:

1. Metti il materiale in `MATERIALE/`.
2. Chiedi: *«Riassumi questo PDF in una nota in vault/universita/anno1, tipo riassunto, con la fonte e i titoli numerati»*.
3. `/collega` → Claude cerca i collegamenti.
4. `/approva` → decidi tu.
5. Guarda il grafo crescere.

**Primo avvio rapido:** metti questo file in una cartella vuota, avvia `claude` e scrivi:
*«Leggi il README e crea il vault come descritto, poi fai una prova con due note di esempio»*.

### Consigli

- Parti con poche note fatte bene: un riassunto per materia.
- La rete diventa interessante con le note **sintesi**, che uniscono materie diverse (es. equazioni differenziali ↔ transitori nei circuiti).
- Rifiuta senza esitare i collegamenti deboli: se tutto è collegato a tutto, il grafo non dice più niente.
- Fai un backup del vault prima di operazioni grandi.

## 8. La parte personale

Tutto in `vault/`, accanto allo studio:

| Cartella | Cosa ci metti | Nel grafo? |
|---|---|---|
| `hobby/` | progetti e passioni | sì (è in `CARTELLE`) |
| `mezzi/` | auto, moto, bici | no |
| `personale/` | agenda e da fare | no |
| `giornaliere/` | la pagina del giorno | no |

Le cartelle con «no» non vanno in `CARTELLE` nello script: le cose private restano fuori dai collegamenti.

### Mezzi — `vault/mezzi/nome-mezzo.md`

```markdown
---
id: mezzo-nome
titolo: "Marca e modello"
tipo: log
cartella: mezzi
tags: [mezzi]
stato: attivo
---

## Scheda
- Modello e anno:
- Targa:
- Chilometri:

## Scadenze di manutenzione
- [ ] Assicurazione:
- [ ] Bollo:
- [ ] Revisione:
- [ ] Tagliando:

## Storico lavori
- GG-MM-AAAA — lavoro, km, costo
```

Se un mezzo ha un guasto, aggiungi una sezione `## Diagnosi` con sintomi, ipotesi e piano, e chiedi a Claude di ragionarci insieme.

### Agenda — `vault/personale/agenda.md`

```markdown
---
id: agenda
titolo: "Agenda"
tipo: log
cartella: personale
tags: [personale]
stato: attivo
---

## In arrivo

## Archivio
```

### Da fare — `vault/personale/da-fare.md`

```markdown
---
id: da-fare
titolo: "Da fare"
tipo: log
cartella: personale
tags: [personale]
stato: attivo
---

## Da comprare

## Da fare / parlare con
```

### La pagina giornaliera — `vault/_meta/modelli/giornaliera.md`

```markdown
---
id: "giornaliera-{{date:DD-MM-YYYY}}"
titolo: "Giornaliera {{date:DD-MM-YYYY}}"
tipo: log
cartella: "giornaliere"
tags: [giornaliera]
stato: bozza
data: "{{date:YYYY-MM-DD}}"
---

## Da ricordare
![[agenda#In arrivo]]
![[da-fare#Da comprare]]
![[da-fare#Da fare / parlare con]]

## Studio
- Studiato:
- Non mi torna:
- Ricordo senza guardare:
- Esami / scadenze:

### Appunti liberi
- 

## Personale
- 
```

Le righe `![[...]]` mostrano agenda e cose da fare direttamente nella pagina di oggi.

### Impostazioni

1. Plugin integrato **Modelli**: cartella `vault/_meta/modelli`.
2. Plugin integrato **Note giornaliere**: formato `DD-MM-YYYY`, cartella `vault/giornaliere`, modello `vault/_meta/modelli/giornaliera`.
3. Plugin della community **Homepage**: all'avvio apre la nota giornaliera.
4. Plugin della community **Calendar**: sfogli i giorni. Con **Full Calendar** puoi vedere anche un calendario online.

### Il riepilogo serale

Aggiungi in fondo a `CLAUDE.md`:

```markdown
## Note personali
- `vault/mezzi`, `vault/personale` e `vault/giornaliere` sono private: mai
  proporre collegamenti verso queste note.
- Quando scrivo «buonaserata claude»:
  1. Leggi la giornaliera di oggi e quelle ancora con `stato: bozza`.
  2. Proponi lo smistamento: cose con data ed esami -> agenda.md (In arrivo,
     in ordine di data); cose senza data -> da-fare.md. Scrivi dopo il mio ok,
     poi metti la giornaliera a `stato: archiviato`.
  3. Sposta gli eventi passati in Archivio e togli le voci spuntate.
  4. Ricordami gli impegni di domani, quelli dei prossimi 7 giorni e gli esami
     entro 14.
  5. Riassumi cosa ho studiato e i dubbi rimasti aperti.
```

## 9. Il pannello (facoltativo)

Una piccola app che gira sul tuo computer e si apre nel browser: tutto quello che fai lì finisce negli stessi file `.md` che vedi in Obsidian.

| Scheda | Cosa fa |
|---|---|
| **Oggi** | i prossimi 14 giorni dell'agenda, le cose da fare con le spunte, e campi veloci per scrivere nella giornaliera di oggi |
| **Note** | elenco delle note per cartella, ricerca, editor con anteprima (formule comprese) e creazione di note nuove |
| **Grafo** | il grafo dei collegamenti approvati: clicchi un nodo e vedi a cosa collega, con il motivo |
| **Strumenti** | rilancia `grafo.py scan` e sposta in «Archivio» gli impegni passati |

I file sono nella cartella [`pannello/`](pannello) di questo repository. Copiali in `MioVault/.claude/pannello/`:

```
MioVault/.claude/
├── grafo.py
└── pannello/
    ├── server.py     ← il server (solo Python 3, niente da installare)
    ├── index.html    ← la pagina
    ├── avvia.sh      ← avvio con un clic (Linux/Mac)
    └── icona.svg
```

**Avvio**, dalla cartella `MioVault`:

```
python3 .claude/pannello/server.py
```

Si apre `http://localhost:8787`; lo fermi con `Ctrl+C`. In alternativa `sh .claude/pannello/avvia.sh` lo avvia in sottofondo e apre il browser.

**Cosa si aspetta:** le cartelle e i modelli della parte 8 (`personale/agenda.md` con «In arrivo» e «Archivio», `personale/da-fare.md`, `_meta/modelli/giornaliera.md`) e il `grafo.json` creato da `grafo.py scan`. Gli impegni in agenda hanno la forma `- **GG-MM-AAAA ore HH:MM** — testo`: se li scrivi a mano, rispetta quel formato.

**Sicurezza:**
- risponde solo dal tuo computer (`127.0.0.1`), non dalla rete;
- scrive solo file `.md` dentro `vault/`, mai in `.obsidian`;
- prima di ogni modifica salva una copia in `.claude/pannello/backup/` (tiene le ultime 300);
- se una nota è cambiata in Obsidian dopo che l'hai aperta, non la sovrascrive.

Serve internet solo per caratteri, formule e disegno del grafo (librerie caricate da CDN). Collegamenti tra note e smistamento serale restano nel terminale con Claude (`/collega`, `/approva`, «buonaserata claude»), perché serve la tua approvazione.
