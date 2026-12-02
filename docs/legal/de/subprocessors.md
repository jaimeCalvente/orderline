# Unterauftragsverarbeiter und Datenflüsse

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Keine Rechtsberatung. [OFFEN] markiert Fragen an die Rechtsberatung.**

| Unterauftragsverarbeiter | Aufgabe | Personenbezogene Daten, die er sieht | Wann | Ort |
|---|---|---|---|---|
| Twilio | Telefonie: nimmt den Anruf an, überträgt das Gesprächs-Audio zum Server, leitet den Anruf an das Telefon des Restaurants weiter, sendet SMS | Rufnummer, Gesprächs-Audio, SMS-Texte (Tickets für das Personal; optional die Entscheidung für Anrufende) | immer | [OFFEN: Verarbeitungsregionen, Garantien] |
| Server-Hosting: [noch zu benennen] | Betreibt die Anwendung, die Datenbank und die lokalen Modelle | alles, was die Anwendung speichert (siehe AVV) | immer | [OFFEN] |
| Sicherungsspeicher: [noch zu benennen] | Hält die nächtliche Sicherung der Datenbanken, vor dem Hochladen verschlüsselt (restic) | die Datenbanken, verschlüsselt; der Anbieter kann sie nicht lesen | immer, wenn Sicherungen eingeschaltet sind | [OFFEN: EU-Region] |
| OpenAI | Sprach-zu-Sprach-Modell | das Live-Audio des Anrufs und sein Transkript | **nur** wenn `ORDERLINE_ENGINE=realtime` gesetzt ist; **nicht** in der Standardkonfiguration | [OFFEN] |

Komponenten, die auf dem Server selbst laufen und daher **keine** Unterauftragsverarbeiter sind: Spracherkennung (faster-whisper),
das Sprachmodell (Ollama mit dem konfigurierten Modell), die Stimmen (Kokoro, Piper) und die Spracherkennung Silero.

Bei der Standardkonfiguration (lokal) gehen weder Audio noch Text der Anrufe an einen Modell-Anbieter.
[OFFEN: wie Änderungen dieser Liste dem Restaurant mitgeteilt werden.]
