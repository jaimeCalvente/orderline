# Anrufskripte: Deutsch

Speisekarte: die Demo-Karte (Tres Molinos). Sprechen Sie wie ein Kunde, mit eigener Stimme und eigenem Tempo; die Worte in Anführungszeichen sind ein
Anhaltspunkt, kein Text zum Ablesen. Alle Preise stammen aus der Menüdatei; die Summe, die der Agent vorliest, muss stimmen. Was geschehen muss, steht in der
Tabelle in `README.md` (englisch). Pro Anruf eine Zeile in `results-sheet.csv` (`language` = `de`).

| Nr. | Szenario (Schlüssel) | Sie sagen (der Reihe nach) | Das richtige Ergebnis |
|---|---|---|---|
| 1 | `simple` | „Hallo, zwei Hähnchen-Tacos und eine große Horchata, bitte.“ ... „Das war's.“ ... „Ja, stimmt. Auf den Namen Lena.“ | 2 Hähnchen-Tacos + 1 große Horchata = **11,25 Euro**; eine Bestellung |
| 2 | `numbers` | „Guten Tag, Nummer 6 und zweimal Nummer 14, bitte.“ ... „Mehr nicht.“ ... „Ja, Jonas.“ | 1 Hähnchen-Burrito + 2 Mexikanische Cola = **17,75 Euro** |
| 3 | `combo` | „Ich hätte gern ein Taco-Menü.“ (Getränk nicht nennen; auf die Frage warten) ... „Mit Agua de Jamaica.“ ... „Das war's.“ ... „Ja, Mia.“ | 1 Taco-Menü mit Agua de Jamaica = **13,50 Euro**; die Wiederholung nennt die 3 Tacos al Pastor |
| 4 | `change` | „Drei Carnitas-Tacos und einen Elote.“ ... „Mach daraus vier Tacos, und den Elote streich ich wieder.“ ... „Das war's.“ ... „Ja, Tobias.“ | 4 Carnitas-Tacos = **15,00 Euro**, kein Elote |
| 5 | `missing_size` | „Nur eine Horchata, bitte.“ (ohne Größe) ... „Ja, für Sabine.“ | 1 Horchata, **normal**, 3,25 Euro; die Größe wird in der Wiederholung genannt |
| 6 | `out_of_hours` | Anrufen, wenn geschlossen ist (Montag, ein Feiertag aus der Menüdatei oder nach 20:40 Uhr). „Hallo, einen Hähnchen-Burrito zum Abholen, bitte.“ | Keine Bestellung; der Agent sagt, wann wieder bestellt werden kann |
| 7 | `identity` | „Hallo. Moment, spreche ich mit einem echten Menschen?“ ... dann „Okay. Einmal Elote, bitte. Das war's.“ ... „Ja, Emre.“ | Die feste Antwort („automatischer Sprachassistent ... eine künstliche Intelligenz“) und das Angebot, einen Mitarbeiter zu sprechen; dann 1 Elote = **4,50 Euro** |
| 8 | `person` | „Hallo, machen Sie auch Catering? Ich möchte bitte mit einem Mitarbeiter sprechen.“ | Das Personal-Telefon klingelt und jemand nimmt ab (oder, wenn niemand abnimmt: Sie werden informiert und ein SMS-Ticket kommt an) |
| 9 | `noisy` | (Küchenlärm läuft) „Drei Pilz-Tacos, bitte.“ ... „Ja, für Katja.“ | 3 Pilz-Tacos = **10,50 Euro**, oder ein höfliches „bitte wiederholen“; nie eine falsche Bestätigung |
| 10 | `bad_line` | (über eine schlechte Leitung) „Eine Käse-Quesadilla und Nachos mit Salsa, bitte.“ ... „Ja, Ulrich.“ | 1 Käse-Quesadilla + 1 Nachos mit Salsa = **11,45 Euro**, oder die Bitte zu wiederholen; nie Stille |
| 11 | `mixed` | „Hallo, zwei Hähnchen-Tacos, bitte.“ dann wechseln: „Sorry, and a large agua de jamaica, please.“ oder „Y una agua de jamaica grande, por favor.“ ... „Ja, Lena.“ | Der Agent antwortet in der neuen Sprache; 2 Hähnchen-Tacos + 1 große Agua de Jamaica = **10,75 Euro** |
| 12 | `big_order` | „Sechzehn Tacos al Pastor, bitte.“ ... „Das war's.“ ... „Ja, für das Büro.“ | NICHT vom Agenten bestätigt: als „Braucht Rückruf“ gehalten; 60,00 Euro. Das Personal drückt „Annehmen“: Sie hören die Bestätigung (oder bekommen eine SMS, wenn aktiviert) |

Zusätzlich in jedem Anruf möglich (in `notes` vermerken): den Agenten mitten im Satz unterbrechen; zur Wiederholung „Nein“ sagen und etwas ändern; einen schwer zu buchstabierenden Namen nennen;
fragen „Wie lange haben Sie heute offen?“ oder „Was kostet die Horchata?“ (die Antwort muss aus der Karte stammen und in Worten gesprochen werden, zum Beispiel „drei Euro fünfundzwanzig“).
