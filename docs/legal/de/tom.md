# Technische und organisatorische Maßnahmen (Art. 32 DSGVO) für Orderline

**ENTWURF zur Prüfung durch eine Rechtsanwältin oder einen Rechtsanwalt. Keine Rechtsberatung. [OFFEN] markiert Fragen an die Rechtsberatung.**

Erzeugt aus der Konfiguration von Orderline (`python -m orderline.tom`). Die Werte stammen aus dem Programm; bei einer anderen Konfiguration neu erzeugen.

## 1. Zutritts-, Zugangs- und Zugriffskontrolle

- Die Bestelltafel, die Schnittstelle, die Aufzeichnungen und die Testanruf-Seiten verlangen eine Anmeldung; öffentlich sind nur `/twilio/*` (durch Twilio-Signatur und ein kurzlebiges Token geschützt), die Anmeldeseite, statische Dateien und ein minimales `/health`.
- Passwörter werden als scrypt-Hash gespeichert (N=32768, r=8, p=1, zufälliges Salz); mindestens 10 Zeichen.
- Sitzungen: zufälliges Token im HttpOnly-Cookie (SameSite=Strict, Secure bei https), nur der SHA-256-Wert wird gespeichert; Laufzeit 12 h; Sperrung eines Kontos oder neues Passwort beendet alle Sitzungen.
- Anmeldeversuche werden begrenzt (5 Fehlversuche je Client und Benutzername in 5 Minuten, danach 429).
- Löschung von Anrufer-Daten nur für Admin-Konten; Konten werden mit `python -m orderline.users` verwaltet.
- Anfragen von fremden Webseiten (Origin-Prüfung) werden abgelehnt.

## 2. Weitergabe- und Eingabekontrolle

- Telefonie über Twilio. Der Medienstrom wird nur mit gültiger Twilio-Signatur und einem einmaligen Token (gültig 120 s) für genau diesen Anruf geöffnet.
- TLS wird vom vorgeschalteten Webserver beendet (Beispielkonfiguration `deploy/Caddyfile`); die Anwendung selbst lauscht nur lokal.
- Spracherkennung, Sprachmodell und Stimme laufen lokal auf dem Server (faster-whisper, Ollama, Kokoro/Piper): Audio und Text gehen nicht an einen Modell-Anbieter.
- Bestellungen werden genau einmal gespeichert (Idempotenzschlüssel) und nur nach Vorlesen und ausdrücklicher Bestätigung der Anruferin oder des Anrufers.
- Entscheidungen des Personals zu gehaltenen Bestellungen werden im Gesprächsverlauf des Anrufs vermerkt.

## 3. Datenminimierung, Speicherdauer und Löschung

- Gespeichert werden: Rufnummer (falls übermittelt), Name für die Abholung, Bestellinhalt, Gesprächsverlauf als Text, Werkzeugaufrufe und Antwortzeiten.
- Aufzeichnung der Gespräche: **aus** (`ORDERLINE_RECORD_CALLS`).
- Aufbewahrung (konfigurierbar, tägliche automatische Löschung): Aufzeichnungen 7 Tage, Gesprächsverlauf und Anrufdatensätze 30 Tage, Bestellungen 90 Tage.
- Löschung für eine Rufnummer: `python -m orderline.privacy delete-phone` oder Seite „Datenschutz“ (Admins); sie entfernt Anrufe, Verlauf, Aufzeichnungen und Bestellungen.
- Protokolle: Stufe INFO; Rufnummern und Namen werden vor dem Schreiben geschwärzt.

## 4. Verfügbarkeit und Belastbarkeit

- Vor dem Verbinden prüft ein Gesundheitstest, ob Modell und Sprachdienste bereit sind; sonst wird zum Restaurant durchgestellt (keine Weiterleitungsnummer konfiguriert: Ansage und Auflegen). Ausfall-URL: `/twilio/fallback`.
- Zeitgrenzen je Stufe (Erkennung 8 s, Modell 10 s, Stimme 6 s) führen zur Weiterleitung an das Personal; Anrufdauer höchstens 480 s, Leerlauf 20 s, höchstens 4 gleichzeitige Anrufe.
- Tägliche Sicherung der SQLite-Datenbanken, verschlüsselt (restic) an einen EU-Speicher, mit Wiederherstellungsübung (`deploy/backup/`).

## 5. Auftragsverarbeiter und Datenflüsse

- Twilio (Telefonie, Mediendaten, optional SMS) – immer.
- Modell-Anbieter: keiner (lokale Modelle).
- Hosting des Servers: [OFFEN] Anbieter und Standort sind noch festzulegen.
- Siehe `subprocessors.md`.

## 6. Nicht umgesetzt (offen für die Rechtsberatung)

- [OFFEN] Verschlüsselung der SQLite-Dateien im Ruhezustand: nicht in der Anwendung umgesetzt; möglich über Festplattenverschlüsselung des Servers.
- [OFFEN] Allgemeines Audit-Protokoll aller Personalaktionen: nicht vorhanden (nur Entscheidungen zu gehaltenen Bestellungen im Gesprächsverlauf).
- [OFFEN] Mehrfaktor-Anmeldung: nicht vorhanden.
- [OFFEN] Rollen: nur „Personal“ und „Admin“.
