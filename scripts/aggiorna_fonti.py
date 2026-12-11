#!/usr/bin/env python3
"""Studio Sensale: segnalazioni di fonti ufficiali, non pareri professionali."""
import hashlib
import html
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

OUTPUT = Path(__file__).resolve().parent.parent / 'assets' / 'aggiornamenti-ufficiali.json'
FEEDS = [
    ('Agenzia delle Entrate', 'https://www.agenziaentrate.gov.it/portale/c/portal/rss/entrate?idrss=0753fcb1-1a42-4f8c-f40d-02793c6aefb4', 'agenziaentrate.gov.it'),
    # FiscoOggi e' la rivista telematica dell'Agenzia delle Entrate.
    ('FiscoOggi Attualità', 'https://www.fiscooggi.it/feed/rubrica/attualit', 'fiscooggi.it'),
    ('FiscoOggi Normativa', 'https://www.fiscooggi.it/feed/rubrica/normativa-e-prassi', 'fiscooggi.it'),
    ('INPS Notizie', 'https://www.inps.it/it/it.rss.news.xml', 'inps.it'),
    ('INPS Circolari', 'https://www.inps.it/it/it.rss.circolari.xml', 'inps.it'),
    ('INPS Messaggi', 'https://www.inps.it/it/it.rss.messaggi.xml', 'inps.it'),
    ('INAIL Notizie', 'https://www.inail.it/portale/it.rss.news.xml', 'inail.it'),
    ('INAIL Avvisi', 'https://www.inail.it/portale/it.rss.avvisi.xml', 'inail.it'),
    ('Ministero del Lavoro', 'https://lavoro.gov.it/_layouts/15/Lavoro.Web/AppPages/RSS', 'lavoro.gov.it'),
    ('MIMIT Notizie', 'https://www.mimit.gov.it/index.php/it/notizie-stampa?format=feed&type=rss', 'mimit.gov.it'),
    ('Gazzetta Ufficiale - Serie Generale', 'https://www.gazzettaufficiale.it/rss/SG', 'gazzettaufficiale.it'),
    ('MEF Comunicati Stampa', 'https://www.mef.gov.it/rss/rss.asp?t=4&c=200', 'mef.gov.it'),
]
CATEGORIES = [
    ('Bandi e finanziamenti', r'\b(band[oi]|finanziament[oi] agevolat|finanziament[oi] a fondo perduto|voucher|incentiv|agevolazion|fondo perduto|bonus assunzion|credito (?:d.imposta|di imposta)|autoimpiego|start.up)\w*'),
    ('Successioni e tributi locali', r'\b(?:succession\w*|eredit\w*|eredi|imu|tari|tributi locali|imposta di registro|donazion\w*)\b'),
    ('Locazioni e immobili', r'\b(locazion|affitt|catast|immobil|cedolare secca|sister)\w*'),
    ('Famiglie e CAF', r'\b(isee|assegno unico|assegno di inclusione|bonus mamm|famigli|dsu|730|pension|naspi|conged|invalidit|disabilit)\w*'),
    ('Lavoro e paghe', r'\b(contratt[oi] di lavoro|occupazion|cedolin|lavorator|dipendent|assunzion|contributiv|contributi previdenzial|previdenz|sicurezza sul lavoro|infortun|sgrav|dimission|disoccupazion|retribuzion|unilav)\w*'),
    ('Dichiarazioni e Fisco', r'\b(fisco|fiscal|irpef|iva|fattur|imposta|dichiarazion|redditi|770|compliance|accertament|versament|f24|rottamazion|codice tributo|adempiment)\w*'),
    ('Aprire e gestire un’attività', r'\b(partita iva|professionist|impres|societ|attivit[aà] economic|commerc|costituzion|ateco|artigian)\w*')
]
REJECT = r'\b(concors[oi]|selezione del personale|selezione comparativa|incarico a tempo (?:determinato|indeterminato)|visita istituzionale|conferenza stampa)\b'
GENERIC_INPS = re.compile(r'^(?:circolare|messaggio)\s+numero\s+\d+\s+del\s+\d{2}[-/]\d{2}[-/]\d{4}\s*$', re.I)
# Esclusione editoriale esplicita dello Studio (20/11/2026): notizia SEND/recupero indebiti INPS.
EXCLUDED_URL_PARTS = ('piattaforma-send-notifiche-degli-indebiti', 'messaggio-numero-3801-del-19-11-2026')


# Regole editoriali dello Studio: il lettore e' il contribuente, non l'addetto ai lavori.
EDITORIAL_REJECT = re.compile(r'''(?:\b(?:camera di commercio|ministero delle imprese e del made in italy|presidenza del consiglio dei ministri)\b.{0,150}\s[-–]\s(?:comunicato|decreto)(?:\s+\d{1,2}\s+\w+\s+\d{4})?\s*$|\b(?:riforma|ordinamento|elezioni)\b.{0,60}\b(?:ordine|ordini|commercialisti|ordinistic\w*)\b|\b(?:equ[oà] compenso|vi[.\s]?dico[.\s]?web|credenziali sister|docfa e pregeo|pregeo e docfa|conferimento dello studio professionale|dati fiscali accessibili via api|f24 e isa direttamente nei gestionali)\b|\b(?:osservatorio|stati generali|cortometraggio|calendario della solidariet[aà]|mese edufin|stage sugli sport|giornata delle persone con disabilit[aà]|evento per avvicinare|intesa italia.nasa|spazio: comint|protocollo d.intesa|commissione sull.anagrafe tributaria|rilevazione retribuzioni medie|calcio professionistico e salute|ustioni e cicatrici|accordo triennale sulla zes|zes unica.{0,30}intesa|intesa.{0,50}zes unica|si rafforza la cooperazione)\b)''', re.I)
EDITORIAL_OVERRIDES = (
    ("Successioni e tributi locali", r'''\b(?:imu|tari|tasi|succession\w*|eredit\w*|imposta provinciale di trascrizione)\b'''),
    ("Locazioni e immobili", r'''\b(?:prima casa|nuda propriet\w*|locazion\w*|affitt\w*|cedolare secca|fabbricat\w*|ristrutturazion\w*|ecobonus)\b'''),
    ("Famiglie e CAF", r'''\b(?:libretto famiglia|disabilit\w*|grave malatti\w*|gestione separata.{0,30}ricongiunzion\w*|pension\w*|assegno unico|assegno di inclusione|bonus mamm\w*|naspi|campagna red|isee)\b'''),
    ("Lavoro e paghe", r'''\b(?:esonero contributiv\w*|contributi lavoratori domestici|contributi dei lavoratori domestici|uniemens|siisl|rivalutazione del tfr)\b'''),
    ("Bandi e finanziamenti", r'''\b(?:marchi\+|brevetti\+|transizione 5[.,]0|transizione 50|startup innovativ\w*|start.up innovativ\w*)'''),
    ("Aprire e gestire un’attività", r'''\b(?:apertura.{0,25}partit[ae] iva|partit[ae] iva.{0,25}apertura|regime forfettari\w*)\b'''),
)
EDITORIAL_TOPICS = (
    ("maternita-figurativi-fuori-lavoro", r'''(?:maternit\w*.{0,80}(?:fuori (?:dal rapporto di lavoro|dal lavoro)|fuori rapporto).{0,110}(?:contributi|domanda|servizio)|contributi figurativi.{0,55}maternit\w*.{0,55}fuori)'''),
    ("assegno-ordinario-invalidita-chiarimenti", r'''assegno ordinario di invalidit\w*.*chiariment'''),
    ("riforma-disabilita-2027", r'''(?:riforma della disabilit.*2027|accertamento disabilit.*(?:1.{0,4} gennaio|vecchi certificati))'''),
    ("master-detrazione-privati", r'''(?:master.{0,60}(?:privat|fondazion).{0,60}detrazion|master.{0,60}detrazion.{0,60}(?:privat|fondazion)|detrazion.{0,65}master.{0,55}privat)'''),
    ("acconto-iva-2026", r'''acconto iva 2026.*(?:28 dicembre|calcolo|periodicit|esoneri)'''),
    ("plusvalenze-acconti-ires-2026", r'''(?:acconti plusvalenze ires 2026.*previsionale|plusvalenze.*previsionale.*acconti ires 2026)'''),
    ("siisl-cartolina", r'''siisl.*cartolina|cartolina.*siisl'''),
    ("prima-casa-nuda", r'''(?:prima casa.*nuda propriet|nuda propriet.*prima casa)'''),
    ("partita-iva-online", r'''(?:partita iva.*(?:apertura online|nuovo servizio|online per artisti)|apertura.{0,25}(?:online|digitale).{0,30}partita iva|apertura partita iva.*(?:digitale|artist))'''),
    ("pensioni-dicembre-extra", r'''(?:pension.*dicembre.*(?:quattordicesima|154[,.]?94|importi extra)|pension.*importi extra.*dicembre)'''),
    ("alluvioni-cooperative", r'''(?:alluvion.*(?:cooperative|esonero)|cooperative.*alluvion|agricoltura.*esonero.*alluvion)'''),
    ("locazioni-modulo", r'''(?:locazioni brevi.*(?:modul|comunicazione di inizio)|locazioni brevi.*inizio attivit)'''),
    ("reverse-charge-2030", r'''reverse charge.*2030'''),
    ("testo-unico-iva-fattura", r'''testo unico iva.*(?:sanzion|riferimenti normativi)'''),
    ("precompilata-mensa", r'''(?:precompilata.*(?:mensa|scuolabus)|mensa.*scuolabus)'''),
    ("siisl-assunzioni", r'''(?:siisl.*(?:bonus assunzion|vacancy|assunzioni agevolate)|assunzioni agevolate.*siisl)'''),
    ("sgravi-marittimi", r'''(?:marittim.*(?:esonero|sgrav)|gente di mare.*esonero)'''),
    ("tregua-fiscale-dicembre", r'''(?:avvisi bonari.*(?:stop|dicembre)|tregua di natale.*(?:fisco|controlli)|fisco.*tregua di natale)'''),
)

EXTRA_EDITORIAL_REJECT = re.compile(r'''(?:\bsister\b|\bvi[.\s]*di[.\s]*co[.\s]*web\b|\b(?:astronaut\w*|nasa|esa)\b|\bspazio\s*:|\b(?:cartolina|brochure)\b.{0,80}\b(?:siisl|catastal\w*)\b|\b(?:manovra|legge di bilancio)\b.{0,80}\b(?:urso|bene il|dietrofront|ancora stallo|proposta|emendamento|ipotesi|bozza|verso)\b|\b(?:dichiarazion\w*|annunci\w*|soddisfazion\w*)\b.{0,60}\b(?:ministro|urso)\b|\bavviso per la stipula di convenzioni\b|\bconsultazione sul ravvedimento guidato\b|\baccertamento delle medie dei cambi delle valute estere\b)''', re.I)

def editorial_reject(title):
    if not isinstance(title, str):
        return True
    return bool(EXTRA_EDITORIAL_REJECT.search(title) or EDITORIAL_REJECT.search(title) or (re.search(r'\b(?:manovra|legge di bilancio)\b', title, re.I) and re.search(r'\b(?:verso|in stallo|sfuma|esclus[oi]|penalizza|ipotesi)\b', title, re.I)) or re.search(r'\bregime forfettario.{0,20}ibrido\b', title, re.I))

def editorial_category(title):
    # Evita che le parole "tariffa" e "TARI" vengano confuse nei titoli lunghi.
    if re.search(r'\b(?:prima casa|nuda propriet\w*)\b', title, re.I):
        return 'Locazioni e immobili'
    if re.search(r'\b(?:alluvion\w*|esonero)\b', title, re.I) and re.search(r'\b(?:esonero|contributiv\w*)\b', title, re.I):
        return 'Lavoro e paghe'
    for category, pattern in EDITORIAL_OVERRIDES:
        if re.search(pattern, title, re.I):
            return category
    return None

def editorial_topic(title):
    for topic, pattern in EDITORIAL_TOPICS:
        if re.search(pattern, title, re.I):
            return topic
    return None


def excluded_news(title, url=''):
    title = (title or '').lower()
    url = (url or '').lower()
    return (any(fragment in url for fragment in EXCLUDED_URL_PARTS) or
            ('indebit' in title and any(word in title for word in ('send', 'notific', 'gennaio 2027'))))

def headline_key(title):
    # Normalizzazione di punteggiatura/spazi per deduplicare notizie identiche.
    import unicodedata
    folded = unicodedata.normalize('NFKD', title).encode('ascii', 'ignore').decode('ascii')
    return editorial_topic(title) or re.sub(r'[^a-z0-9]+', ' ', folded.lower()).strip()

def simple(tag):
    return tag.rsplit('}', 1)[-1].split(':')[-1].lower()

def child_text(node, keys):
    for child in list(node):
        if simple(child.tag) in keys and child.text and child.text.strip():
            return child.text.strip()
    return ''

def link_of(node):
    for child in node:
        if simple(child.tag) != 'link':
            continue
        href = child.attrib.get('href', '')
        if href and child.attrib.get('rel', 'alternate') in ('alternate', ''):
            return href
        if child.text and child.text.strip():
            return child.text.strip()
    return ''

def pub_date(raw):
    if not raw or not isinstance(raw, str):
        return None
    raw = raw.strip()
    dt = None
    # RSS INPS fornisce spesso la data italiana GG/MM/AAAA (senza orario).
    # Il parser email standard e fromisoformat non riconoscono quel formato.
    for fmt in ('%d/%m/%Y', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M',
                '%d-%m-%Y'):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            break
        except ValueError:
            continue
    if dt is None:
        try:
            dt = parsedate_to_datetime(raw)
        except (ValueError, TypeError, IndexError):
            try:
                dt = datetime.fromisoformat(raw.replace('Z', '+00:00'))
            except (ValueError, TypeError):
                return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

def official_url(raw, institution_host):
    try:
        p = urlsplit(raw.strip())
        host = (p.hostname or '').lower()
        if (p.scheme not in ('https', 'http') or p.username or p.password or
            p.port not in (None, 80, 443) or not
            (host == institution_host or host.endswith('.' + institution_host))):
            return None
        query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                           if not (k.lower().startswith('utm_') or k.lower() in ('fbclid', 'gclid'))])
        return urlunsplit(('https', p.netloc.lower(), p.path or '/', query, ''))
    except (ValueError, AttributeError):
        return None

def classify(title):
    if editorial_reject(title) or excluded_news(title) or re.search(REJECT, title, re.I) or GENERIC_INPS.match(title):
        return None
    preferred = editorial_category(title)
    if preferred:
        return preferred
    # Agevolazioni per disabilita e ISEE sono temi CAF, non bandi impresa.
    if re.search(r'agevolazion\w* disabil|acquisto auto cointestat|\bisee\b|bonus mamm|assegno unico', title, re.I):
        return 'Famiglie e CAF'
    # Gli interpelli molto specialistici non sono automaticamente notizie
    # di interesse generale per famiglie, clienti CAF e piccole imprese.
    if re.match(r'^\s*Interpello:', title, re.I) and not re.search(
        r'agevolazion\w* disabil|regime forfettari|bonus mamm|\bisee\b|succession|\b730\b',
        title, re.I
    ):
        return None
    if re.search(r'fondazioni di origine bancaria', title, re.I):
        return None
    for label, pattern in CATEGORIES:
        if re.search(pattern, title, re.I):
            return label
    return None

def parse(xml_bytes, source, now):
    root = ET.fromstring(xml_bytes)
    nodes = [n for n in root.iter() if simple(n.tag) in ('item', 'entry')]
    if not nodes:
        raise ValueError('Feed RSS/Atom senza voci riconosciute')
    out = []
    for node in nodes[:120]:
        title = html.unescape(re.sub('<[^>]*>', ' ', child_text(node, ('title',))))
        title = re.sub(r'\s+', ' ', title).strip()
        date = pub_date(child_text(node, ('pubdate', 'published', 'updated', 'date', 'created')))
        url = official_url(link_of(node), source[2])
        # La Gazzetta Ufficiale usa titoli generici (es. "DECRETO 23 luglio")
        # e descrizioni ufficiali esplicative; per la scheda preferiamo la
        # descrizione originale, non una sintesi automatica inventata.
        # Se il titolo e' generico, usa la descrizione RSS solo per la categoria.
        # La scheda mostra comunque il titolo originale e un link istituzionale.
        description = html.unescape(re.sub('<[^>]*>', ' ', child_text(node, ('description', 'summary'))))
        description = re.sub(r'\s+', ' ', description).strip()[:650]
        if source[0].startswith('Gazzetta Ufficiale') and description:
            # Titolo = sommario ufficiale dell'atto; mantenere l'URL
            # permanente specifico all'atto (e non solo al fascicolo).
            title = description[:190]
        # Escludi selezioni di personale e titoli privi di contesto anche con sommario pertinente.
        if editorial_reject(title) or re.search(REJECT, title, re.I) or GENERIC_INPS.match(title):
            continue
        group = classify(title)  # Il sommario non deve rendere pubblicabile un titolo irrilevante.
        if not (title and url and date and group) or excluded_news(title, url):
            continue
        if not timedelta(hours=-6) <= now - date <= timedelta(days=14):
            continue
        out.append({
            'id': hashlib.sha256(url.encode()).hexdigest()[:18],
            'title': title[:400], 'url': url, 'source': source[0],
            'category': group, 'published_at': date.isoformat(timespec='seconds'),
        })
    return out

def fetch_feed(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; StudioSensaleFeed/1.0; +https://studiosensale.it)',
                                'Accept': 'application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.9,*/*;q=0.3'})
    with urlopen(req, timeout=20) as resp:
        data = resp.read(3_000_001)
    if len(data) > 3_000_000:
        raise ValueError('Dimensione feed eccessiva')
    return data

def build(fetch=fetch_feed, now=None, previous=None):
    now = now or datetime.now(timezone.utc)
    successes, failures, items = [], [], []
    for source in FEEDS:
        try:
            found = parse(fetch(source[1]), source, now)
            successes.append(source[0])
            items.extend(found)
            print(f"{source[0]}: {len(found)} notizie pertinenti", file=sys.stderr)
        except Exception as exc:
            failures.append(source[0])
            print(f"Feed non disponibile: {source[0]} ({type(exc).__name__}: {exc})", file=sys.stderr)
    if len(successes) < 2:
        raise RuntimeError('Meno di due feed verificati: mantengo i dati precedenti')
    unique = {item['id']: item for item in items}
    # Impedisce a un solo ente di saturare l'intera sezione.
    candidates = sorted(unique.values(), key=lambda x: x['published_at'], reverse=True)
    ordered, source_counts, seen_titles = [], {}, set()
    for item in candidates:
        title_key = headline_key(item['title'])
        if title_key in seen_titles:
            continue
        entity = item['source'].split(' ')[0]
        if source_counts.get(entity, 0) >= 8:
            continue
        source_counts[entity] = source_counts.get(entity, 0) + 1
        seen_titles.add(title_key)
        ordered.append(item)
        if len(ordered) >= 16:
            break
    # Archivio cumulativo delle segnalazioni, preservato tra le esecuzioni.
    old = previous or {}
    keep = {}
    for entry in old.get('items', []):
        if not isinstance(entry, dict):
            continue
        url = entry.get('url', '')
        source = next((src for src in FEEDS if src[0] == entry.get('source')), None)
        if not source or not official_url(url, source[2]) or not pub_date(entry.get('published_at', '')):
            continue
        if not entry.get('title') or not classify(entry['title']) or excluded_news(entry['title'], url):
            continue
        fixed = dict(entry)
        fixed['category'] = classify(entry['title'])
        keep[hashlib.sha256(url.encode()).hexdigest()[:18]] = fixed
    for entry in ordered:
        prior = keep.get(entry['id'], {})
        entry = dict(entry)
        if prior.get('added_at'):
            entry['added_at'] = prior['added_at']
        elif not prior:
            entry['added_at'] = now.isoformat(timespec='seconds')
        keep[entry['id']] = entry
    archive = []
    archived_titles = set()
    for entry in sorted(keep.values(), key=lambda x: x['published_at'], reverse=True):
        key = headline_key(entry['title'])
        if key not in archived_titles:
            archive.append(entry)
            archived_titles.add(key)
    if archive == old.get('items') and successes == old.get('feeds_ok') and failures == old.get('feeds_failed'):
        return None
    return {'schema_version': 1, 'updated_at': now.isoformat(timespec='seconds'),
            'items': archive, 'feeds_ok': successes, 'feeds_failed': failures,
            'note': 'Archivio cumulativo di titoli e link istituzionali; non costituisce un parere dello Studio.'}

if __name__ == '__main__':
    previous = json.loads(OUTPUT.read_text(encoding='utf-8')) if OUTPUT.exists() else {}
    try:
        result = build(previous=previous)
        if result is None:
            print('Nessuna variazione.')
        else:
            OUTPUT.parent.mkdir(parents=True, exist_ok=True)
            OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            print(f"Aggiornate {len(result['items'])} notizie.")
    except Exception as exc:
        print(f"Nessun aggiornamento: {exc}", file=sys.stderr)
        sys.exit(1)
