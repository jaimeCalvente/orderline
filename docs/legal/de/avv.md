# Auftragsverarbeitungsvertrag (Art. 28 DSGVO): Vorlage

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Keine Rechtsberatung. [OFFEN] markiert Fragen an die Rechtsberatung.**

Zwischen **[Restaurant, Anschrift]** (Verantwortlicher) und **[Betreiber von Orderline, Anschrift]** (Auftragsverarbeiter).

## 1. Gegenstand und Dauer

Der Auftragsverarbeiter betreibt für den Verantwortlichen den Telefon-Bestellassistenten „Orderline“: Er nimmt die Anrufe des
Restaurants entgegen, nimmt Abholbestellungen mit einem automatischen (KI-)Assistenten auf, zeigt sie dem Personal des
Restaurants und stellt Anrufe an das Personal durch.
Dauer: solange der Hauptvertrag läuft. [OFFEN: Verweis auf den Hauptvertrag; Kündigungsfristen.]

## 2. Art und Zweck der Verarbeitung

Anrufe entgegennehmen; Spracherkennung und Sprachausgabe während des Anrufs; Bestellung in die Bestellliste des Restaurants
übernehmen; einen Anruf an das Telefon des Restaurants weiterleiten; eine SMS an das Personal senden, wenn niemand abnimmt;
optional eine SMS an die Anruferin oder den Anrufer mit der Entscheidung des Personals zu einer Bestellung (standardmäßig aus);
Daten nach Ablauf der Aufbewahrung oder auf Anfrage löschen.

## 3. Arten personenbezogener Daten

- Rufnummer der Anrufenden (wenn das Netz sie übermittelt);
- der Name, den die Anrufenden für die Abholung nennen;
- Inhalt der Bestellung;
- das Gespräch als Text (was Anrufende und Assistent gesagt haben), Werkzeugaufrufe und Antwortzeiten;
- Gesprächsaufzeichnungen: **nur wenn der Verantwortliche die Aufzeichnung einschaltet** (standardmäßig aus);
- Personal-Konten: Benutzername, Passwort-Hash, gewählte Sprache.

## 4. Kategorien betroffener Personen

Anrufende (Kundinnen und Kunden des Restaurants); Beschäftigte mit Konto.

## 5. Pflichten des Auftragsverarbeiters (Art. 28 Abs. 3)

1. Verarbeitet die Daten nur auf dokumentierte Weisung des Verantwortlichen (dieser Vertrag und die vom Verantwortlichen gewählte Konfiguration).
2. Personen, die mit den Daten umgehen, sind zur Vertraulichkeit verpflichtet. [OFFEN: wie dies dokumentiert wird.]
3. Trifft die Sicherheitsmaßnahmen in Anlage B (technische und organisatorische Maßnahmen, `tom.md`, aus der tatsächlichen Konfiguration erzeugt).
4. Setzt Unterauftragsverarbeiter nur mit Genehmigung des Verantwortlichen ein, wie in Anlage C aufgeführt. [OFFEN: allgemeine oder besondere Genehmigung; Frist bei Änderungen.]
5. Unterstützt bei Anfragen betroffener Personen: Löschung aller Daten zu einer Rufnummer (Befehl und Seite in der Bestelltafel), Aufbewahrungsfristen mit automatischer Löschung (Standard: Aufzeichnungen 7 Tage, Gesprächstext und Anrufdatensätze 30 Tage, Bestellungen 90 Tage; konfigurierbar).
6. Unterstützt bei den Pflichten des Verantwortlichen nach Art. 32 bis 36 (Sicherheit, Meldung von Verletzungen, Folgenabschätzung). [OFFEN: Frist für die Information des Verantwortlichen über eine Verletzung.]
7. Löscht oder gibt die Daten nach Vertragsende zurück. Verschlüsselte Sicherungen laufen nach [OFFEN: Aufbewahrung der Sicherungen] ab.
8. Stellt die Informationen zum Nachweis der Einhaltung bereit und ermöglicht Prüfungen. [OFFEN: Umfang und Häufigkeit.]

## 6. Pflichten des Verantwortlichen

Der Verantwortliche bestimmt Rechtsgrundlage und Zwecke, informiert Anrufende (siehe `caller-notices.md` und `website-privacy.md`)
und entscheidet, ob Gespräche aufgezeichnet werden. [OFFEN: Rechtsgrundlage für die Bestelldaten; ob überhaupt aufgezeichnet wird.]

## 7. Übermittlung in Drittländer

[OFFEN: wo Twilio Anrufdaten verarbeitet und welche Garantien gelten; die Standardkonfiguration nutzt keinen Modell-Anbieter außerhalb des Servers.]

## 8. Haftung und weitere Bestimmungen

[OFFEN: wie im Hauptvertrag.]

## Anlagen

- Anlage A: Einzelheiten in den Abschnitten 2 bis 4.
- Anlage B: technische und organisatorische Maßnahmen: `tom.md`.
- Anlage C: Unterauftragsverarbeiter: `subprocessors.md`.

Ort, Datum, Unterschriften: ______________________
