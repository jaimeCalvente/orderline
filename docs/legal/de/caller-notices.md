# Texte, die Anrufende hören: KI-Hinweis und Aufzeichnungshinweis

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Keine Rechtsberatung. [OFFEN] markiert Fragen an die Rechtsberatung.**

Der Wortlaut unten ist der, den die Dateien des Demo-Restaurants heute enthalten. Jedes Restaurant legt seine Begrüßung in seiner
Menüdatei fest (`menus/<restaurant>.yaml`: `greeting` und `recording_notice`); die festen Antworten stehen in `orderline/texts/de.json`
(auch `en.json`, `es.json`). Einen Text hier zu ändern heißt, ihn dort zu ändern.

## 1. Hinweis auf die KI (Verordnung (EU) 2024/1689, Art. 50)

Art. 50 der KI-Verordnung betrifft die Information von Personen darüber, dass sie mit einem KI-System interagieren. Der Assistent sagt es
zu Beginn jedes Anrufs in der Sprache des Anrufs:

- Deutsch: „Tres Molinos, hallo! Hier spricht der KI-Assistent des Restaurants. Was darf ich Ihnen bringen?“
- Englisch: „Thanks for calling Tres Molinos. This is the restaurant's AI assistant. What can I get you?“
- Spanisch: „Gracias por llamar a Tres Molinos. Soy el asistente de inteligencia artificial del restaurante. ¿Qué le preparo?“

Fragen Anrufende, ob sie mit einem Menschen, einem Roboter oder einer KI sprechen, antwortet ein fester Text (vom Programm geschrieben, nicht vom Modell):

- Deutsch: „Ich bin der automatische Sprachassistent von Tres Molinos Taquería, also kein Mensch, sondern eine künstliche Intelligenz. Wenn Sie lieber mit einem Mitarbeiter sprechen möchten, sagen Sie es einfach, sonst nehme ich gern Ihre Bestellung auf.“
- Englisch: „I'm the automated phone assistant of Tres Molinos Taquería, an AI, not a person. If you'd rather speak to a member of staff, just say so; otherwise I'm happy to take your order.“
- Spanisch: „Soy el asistente telefónico automático de Tres Molinos Taquería, una inteligencia artificial, no una persona. Si prefiere hablar con alguien del equipo, dígalo; si no, con gusto tomo su pedido.“

[OFFEN: Genügt dieser Wortlaut für Art. 50 bei einem Telefonanruf? Ab wann gilt die Pflicht für diese Nutzung?]

## 2. Aufzeichnungshinweis (nur wenn die Aufzeichnung eingeschaltet ist)

Die Aufzeichnung ist **standardmäßig aus** (`ORDERLINE_RECORD_CALLS=0`). Ist sie an, ergänzt die Begrüßung vor der Frage diesen Satz:

- Deutsch: „Dieser Anruf wird aufgezeichnet, damit wir Ihre Bestellung prüfen können; wenn Sie das nicht möchten, sagen Sie es einfach.“
- Englisch: „This call is recorded so we can check your order; if you'd rather it wasn't, just say so.“
- Spanisch: „Esta llamada se graba para revisar su pedido; si prefiere que no, dígalo.“

Verhalten des Programms (aus dem Code; noch nicht mit echten Anrufen geprüft): Die Aufzeichnung beginnt mit dem Verbindungsaufbau, das Audio liegt im Arbeitsspeicher; die Datei wird am Ende des
Anrufs geschrieben. Sagen Anrufende, dass sie das nicht möchten, wird die Aufzeichnung beendet und nichts geschrieben. Aufzeichnungen
werden nach `ORDERLINE_RETENTION_RECORDINGS_DAYS` Tagen gelöscht (Standard 7).

### Deutschland: § 201 StGB

§ 201 des Strafgesetzbuchs betrifft die unbefugte Aufnahme des nichtöffentlich gesprochenen Wortes. Er ist hier als Vorschrift genannt, die die
Rechtsberatung prüfen muss, bevor in Deutschland aufgezeichnet wird.
[OFFEN: Genügt der Hinweis mit Widerspruchsmöglichkeit („sagen Sie es einfach“), oder braucht es eine ausdrückliche Einwilligung vor Beginn der Aufzeichnung?
Die Aufzeichnung beginnt mit der Verbindung, die ersten Sekunden einschließlich des Hinweises liegen also im Puffer, bis die Anrufenden widersprechen.
Soll die Aufzeichnung erst nach Zustimmung beginnen?]

### Spanien: AEPD

Die spanische Datenschutzbehörde (AEPD) veröffentlicht Hinweise zur Information betroffener Personen und zur Aufzeichnung von Anrufen.
Sie ist hier als Quelle genannt, die die Rechtsberatung für eine spanische Pilotphase heranziehen sollte.
[OFFEN: erforderlicher Inhalt und Form der Information (Art. 13 DSGVO, mehrstufige Information), Rechtsgrundlage der Aufzeichnung, Speicherdauer.]

## 3. Information nach Art. 13 DSGVO

In den Anrufen wird die vollständige Datenschutzinformation derzeit nicht gespielt; `website-privacy.md` ist der Text für die Webseite des Restaurants.
[OFFEN: Braucht es einen gesprochenen Satz mit Verweis auf die Webseite oder eine SMS mit Link? Vorschlag für einen Satz: „Hinweise zum Datenschutz finden Sie auf unserer Webseite.“]
