"""Generate the fictional Berlin Coffee GmbH demo documents (German).

uv run python scripts/generate_demo_docs.py [output_dir]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pdfgen import make_pdf  # noqa: E402

LANDLORD = "Spree Immobilien Verwaltung GmbH"
ADDRESS = "Torstraße 112, 10119 Berlin"
REF = "BCG-2026-001"

LEASE_P1 = f"""
<h1>Gewerbemietvertrag</h1>
<p>Mietvertrag Nr. {REF}</p>
<p>zwischen</p>
<p>{LANDLORD}, Kastanienallee 7, 10435 Berlin, vertreten durch die Geschäftsführerin Dr. Katrin Wolff</p>
<p>– nachstehend „Vermieter“ genannt –</p>
<p>und</p>
<p>Berlin Coffee GmbH, Torstraße 112, 10119 Berlin, vertreten durch den Geschäftsführer Jonas Albrecht</p>
<p>– nachstehend „Mieter“ genannt –</p>
<h2>§ 1 Mietgegenstand</h2>
<p>(1) Vermietet werden die im Erdgeschoss gelegenen Gewerberäume zum Betrieb eines Cafés.</p>
<p>Mietobjekt: {ADDRESS}</p>
<p>(2) Die Mietfläche beträgt 120 m² (in Worten: einhundertzwanzig Quadratmeter).</p>
<p>(3) Die Fläche wurde gemeinsam besichtigt; eine Abweichung von bis zu 3 % berechtigt nicht zur Minderung.</p>
<h2>§ 2 Mietzeit</h2>
<p>(1) Das Mietverhältnis beginnt am 01.01.2026 und endet am 31.12.2030.</p>
<p>(2) Das Mietverhältnis kann von jeder Partei mit einer Frist von sechs (6) Monaten zum Ende der Mietzeit schriftlich gekündigt werden.</p>
<p>(3) Dem Mieter wird eine Verlängerungsoption für weitere fünf Jahre eingeräumt, die spätestens neun Monate vor Ablauf der Mietzeit schriftlich auszuüben ist.</p>
<p>(4) Wird das Mietverhältnis nicht fristgerecht gekündigt, verlängert sich das Mietverhältnis jeweils um ein weiteres Jahr.</p>
"""

LEASE_P2 = """
<h2>§ 3 Miete und Nebenkosten</h2>
<p>(1) Die monatliche Grundmiete (netto kalt) beträgt 2.500,00 € zuzüglich gesetzlicher Umsatzsteuer, soweit zur Umsatzsteuer optiert wurde.</p>
<p>(2) Für die Betriebskosten gemäß Betriebskostenverordnung zahlt der Mieter eine monatliche Nebenkostenvorauszahlung von 350,00 €.</p>
<p>(3) Über die Vorauszahlungen wird jährlich abgerechnet. Die Abrechnung ist dem Mieter bis zum 30.06. des Folgejahres zu übermitteln.</p>
<p>(4) Die Miete ist monatlich im Voraus, spätestens bis zum dritten Werktag eines Monats, auf das Konto des Vermieters zu zahlen.</p>
<h2>§ 4 Wertsicherung</h2>
<p>(1) Ändert sich der vom Statistischen Bundesamt ermittelte Verbraucherpreisindex für Deutschland (VPI) gegenüber dem Stand bei Mietbeginn um mehr als 5 %, so ändert sich die Grundmiete im gleichen prozentualen Verhältnis.</p>
<p>(2) Eine Anpassung kann frühestens nach Ablauf von 12 Monaten seit Mietbeginn oder der letzten Anpassung verlangt werden und erfolgt durch schriftliche Erklärung.</p>
<p>(3) Eine Mieterhöhung über die Wertsicherung hinaus bedarf einer schriftlichen Vereinbarung der Parteien.</p>
<h2>§ 5 Mietsicherheit</h2>
<p>Der Mieter leistet eine Kaution in Höhe von 7.500,00 € (drei Monatsgrundmieten) durch Bankbürgschaft oder Barkaution.</p>
<h2>§ 6 Instandhaltung und Instandsetzung</h2>
<p>(1) Der Mieter trägt die Instandhaltung und Instandsetzung der Mieträume einschließlich der technischen Anlagen bis zu einem Betrag von 3.000,00 € pro Jahr.</p>
<p>(2) Schönheitsreparaturen trägt der Mieter.</p>
<p>(3) Dach und Fach sowie die tragenden Bauteile verbleiben in der Verantwortung des Vermieters.</p>
"""

LEASE_P3 = """
<h2>§ 7 Pflichten des Mieters</h2>
<p>Der Mieter verpflichtet sich, die Mieträume ausschließlich als Café zu nutzen, eine Betriebshaftpflichtversicherung zu unterhalten und den Betrieb während der üblichen Geschäftszeiten offen zu halten.</p>
<h2>§ 8 Pflichten des Vermieters</h2>
<p>Der Vermieter verpflichtet sich, die Mietsache in einem zum vertragsgemäßen Gebrauch geeigneten Zustand zu übergeben und Dach und Fach zu erhalten.</p>
<h2>§ 9 Untervermietung</h2>
<p>Eine Untervermietung bedarf der vorherigen schriftlichen Zustimmung des Vermieters.</p>
<h2>§ 10 Schlussbestimmungen</h2>
<p>Änderungen und Ergänzungen dieses Vertrages bedürfen der Schriftform. Sollte eine Bestimmung unwirksam sein, bleibt die Wirksamkeit der übrigen Bestimmungen unberührt.</p>
<p>Berlin, den 15.11.2025</p>
<p>Vermieter: Spree Immobilien Verwaltung GmbH</p>
<p>Mieter: Berlin Coffee GmbH</p>
<p class="small">Fiktives Demodokument für LeaseLens AI. Alle Namen und Daten sind erfunden.</p>
"""

AMENDMENT = f"""
<h1>1. Nachtrag zum Gewerbemietvertrag</h1>
<p>zum Mietvertrag Nr. {REF} vom 15.11.2025</p>
<p>zwischen {LANDLORD} (Vermieter) und Berlin Coffee GmbH (Mieter)</p>
<p>über die Gewerberäume {ADDRESS}</p>
<h2>§ 1 Änderung der Grundmiete</h2>
<p>§ 3 Abs. 1 des Mietvertrages wird wie folgt geändert:</p>
<p>Die monatliche Grundmiete erhöht sich von 2.500,00 € auf 2.700,00 €.</p>
<p>Die Änderung gilt mit Wirkung zum 01.01.2027.</p>
<h2>§ 2 Übrige Bestimmungen</h2>
<p>Die monatliche Nebenkostenvorauszahlung bleibt unverändert. Im Übrigen bleiben alle Bestimmungen des Mietvertrages unverändert.</p>
<p>Berlin, den 20.10.2026</p>
<p>Vermieter: Spree Immobilien Verwaltung GmbH</p>
<p>Mieter: Berlin Coffee GmbH</p>
<p class="small">Fiktives Demodokument für LeaseLens AI.</p>
"""

INVOICE = f"""
<h1>Rechnung</h1>
<p>{LANDLORD} · Kastanienallee 7 · 10435 Berlin</p>
<p>An: Berlin Coffee GmbH, {ADDRESS}</p>
<p>Rechnungsnummer: R-2027-02-0147</p>
<p>Rechnungsdatum: 25.01.2027</p>
<p>Mietvertrag Nr. {REF}</p>
<p>Leistungszeitraum: Februar 2027</p>
<table>
<tr><th>Position</th><th>Betrag</th></tr>
<tr><td>Grundmiete Februar 2027</td><td>2.800,00 €</td></tr>
<tr><td>Nebenkostenvorauszahlung Februar 2027</td><td>350,00 €</td></tr>
<tr><td>Gesamtbetrag</td><td>3.150,00 €</td></tr>
</table>
<p>Zahlbar bis zum 03.02.2027 auf folgendes Konto:</p>
<p>IBAN: DE89 3704 0044 0532 0130 00, BIC: COBADEFFXXX</p>
<p>Steuer-Nr.: 27/123/45678</p>
<p class="small">Fiktives Demodokument für LeaseLens AI.</p>
"""


def main(out: Path) -> None:
    make_pdf(out / "01_Mietvertrag_BCG-2026-001.pdf", [LEASE_P1, LEASE_P2, LEASE_P3], "Gewerbemietvertrag")
    make_pdf(out / "02_Nachtrag_1_Mieterhoehung.pdf", [AMENDMENT], "1. Nachtrag")
    make_pdf(out / "03_Rechnung_Februar_2027.pdf", [INVOICE], "Rechnung Februar 2027")
    print(f"wrote demo documents to {out}")


if __name__ == "__main__":
    default = Path(__file__).resolve().parents[2] / "sample_documents" / "berlin-coffee"
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
