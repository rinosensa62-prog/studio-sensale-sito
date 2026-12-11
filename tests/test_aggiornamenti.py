import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

p = Path(__file__).resolve().parent.parent / 'scripts' / 'aggiorna_fonti.py'
s = importlib.util.spec_from_file_location('aggiorna_fonti', p)
m = importlib.util.module_from_spec(s)
s.loader.exec_module(m)
NOW = datetime(2026, 11, 19, 9, 0, tzinfo=timezone.utc)
SOURCE = ('INPS Notizie', 'https://www.inps.it/it/it.rss.news.xml', 'inps.it')

def rss(title='Bonus mamme 2026: domanda', link='https://www.inps.it/info/bonus', date='Wed, 18 Nov 2026 13:00:00 +0000'):
    return f'''<rss version="2.0"><channel><item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate></item></channel></rss>'''.encode()

class ParserTests(unittest.TestCase):
    def test_legitimate_news(self):
        a = m.parse(rss(), SOURCE, NOW)
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]['category'], 'Famiglie e CAF')
    def test_reject_external_url(self):
        self.assertEqual(m.parse(rss(link='https://example.org/bonus'), SOURCE, NOW), [])
        self.assertIsNone(m.official_url('https://inps.it.example.com/abc', 'inps.it'))
        self.assertIsNone(m.official_url('javascript:alert(1)', 'inps.it'))
    def test_age_window(self):
        self.assertEqual(m.parse(rss(date='Tue, 10 Nov 2026 12:00:00 +0000'), SOURCE, NOW)[0]['source'], 'INPS Notizie')
        self.assertEqual(m.parse(rss(date='Tue, 01 Sep 2026 12:00:00 +0000'), SOURCE, NOW), [])
    def test_no_fabricated_news(self):
        self.assertIsNone(m.classify('Comunicato stampa di apertura della mostra'))
        self.assertEqual(m.parse(rss(title='Concorso per nuovi dipendenti'), SOURCE, NOW), [])
    def test_editorial_customer_filter(self):
        for title in ('MINISTERO DELLE IMPRESE E DEL MADE IN ITALY - COMUNICATO', 'Riforma ordinamento commercialisti', 'Folgaria: stage sugli sport invernali per gli assistiti INAIL', 'INAIL agli Stati generali della prevenzione', 'Dismissione credenziali Sister, più tempo per i professionisti'):
            self.assertIsNone(m.classify(title), title)
        self.assertEqual(m.classify('Prima casa: credito d’imposta per la nuda proprietà'), 'Locazioni e immobili')
        self.assertEqual(m.classify('Contributi per disabilità e grave malattia: pubblicato bando 2026'), 'Famiglie e CAF')
        self.assertEqual(m.headline_key('Prima casa: credito d’imposta per la nuda proprietà'), m.headline_key('Credito d’imposta prima casa anche per nuda proprietà'))
    def test_filtro_ambiguo_e_annunci(self):
        for title in ('Spazio: Urso, la prima casa degli astronauti sulla Luna', 'Catasto, SPID può attendere: SISTER fino al 31 luglio 2027 per i professionisti', 'Manovra: Urso, Bene il nuovo pacchetto imprese', 'Al via la distribuzione della cartolina dedicata al SIISL'):
            self.assertIsNone(m.classify(title), title)
        self.assertEqual(m.classify('Interpello: prima casa e articolo 1 della tariffa'), 'Locazioni e immobili')
        self.assertEqual(m.classify('TARI: scadenza pagamento'), 'Successioni e tributi locali')
        self.assertEqual(m.headline_key('Assegno ordinario di invalidità: chiarimenti'), m.headline_key('Assegno ordinario di invalidit e lavoro nuovi chiarimenti esempio e FAQ'))
    def test_atom_feed(self):
        doc = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Partita IVA e obblighi fiscali</title><link rel="alternate" href="https://www.inps.it/info/partita-iva"/><updated>2026-11-18T12:00:00Z</updated></entry></feed>'
        self.assertEqual(len(m.parse(doc, SOURCE, NOW)), 1)
    def test_inps_italian_date(self):
        self.assertEqual(m.pub_date('20/11/2026').date().isoformat(), '2026-11-20')
        sample = rss(title='Bonus mamme: istruzioni INPS', date='18/11/2026')
        self.assertEqual(len(m.parse(sample, SOURCE, NOW)), 1)
    def test_fiscooggi_rss(self):
        source = ('FiscoOggi Attualità', 'https://www.fiscooggi.it/feed/rubrica/attualit', 'fiscooggi.it')
        sample = rss(title='Credito imposta ZES: comunicazioni integrative', link='https://www.fiscooggi.it/portale/-/credito-imposta-zes', date='Wed, 18 Nov 2026 13:00:00 +0000')
        got = m.parse(sample, source, NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['source'], 'FiscoOggi Attualità')
    def test_excluded_send_indebiti(self):
        self.assertIsNone(m.classify('INPS: notifiche SEND degli indebiti da gennaio 2027'))
        self.assertEqual(m.parse(rss(title='Notifiche SEND per gli indebiti da gennaio 2027'), SOURCE, NOW), [])
    def test_deduplicate_same_title(self):
        a = m.build(fetch=lambda _: rss(), now=NOW)
        self.assertEqual(len(a['items']), 1)
    def test_stop_on_unavailable_sources(self):
        def fail(_):
            raise OSError('offline')
        with self.assertRaises(RuntimeError):
            m.build(fetch=fail, now=NOW)
    def test_avoid_repeated_commit(self):
        a = m.build(fetch=lambda _:rss(), now=NOW)
        self.assertIsNotNone(a)
        self.assertIsNone(m.build(fetch=lambda _:rss(), now=NOW,previous=a))

if __name__ == '__main__':
    unittest.main()
