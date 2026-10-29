# Padhoc — concept

Oct 26, 2026, herzien 27 okt 2026 · @Thierry de Reus

## Samenvatting

**Padhoc — sealed snapshots for agents.**

Padhoc laat een AI-agent een vraag stellen aan je data (in v1 een PostgreSQL-database; later ook bronnen als ClickHouse of Shopify), voert die alleen-lezend uit en bevriest het resultaat als een verzegelde snapshot: Parquet-bestanden plus een ondertekend manifest met vingerafdruk. De agent krijgt alleen een rapport en een nummer terug, nooit de rijen zelf. Andere systemen, zoals Brevo of later Rondo, halen de data op via dat nummer, controleren de vingerafdruk en leggen elke stap vast in een auditlog.

Padhoc doet drie dingen die een verzender zelf niet kan:

1. **Herkomst vastleggen.** Welke bron, welke query, welke catalogusversie, op welk moment, hoeveel rijen. Een verzender weet wie hij gemaild heeft; Padhoc weet waarom precies die mensen op de lijst stonden.
2. **Verzegelen.** De lijst kan na het maken niet meer veranderen, en elke overdracht wordt tegen de vingerafdruk gecontroleerd.
3. **Laten goedkeuren.** Een mens keurt précies deze lijst goed voor précies deze bestemming, buiten het taalmodel om.

Elke snapshot heeft een **sleutelkolom**: een e-mailadres, een telefoonnummer of een ID. Doelgroepen voor e-mail zijn de eerste toepassing, maar hetzelfde mechanisme werkt voor elke lijst die een beslissing of actie voedt.

**De eerste gebruiker is Fanalists**, een fan-dataplatform voor sport en entertainment, met per klant een eigen PostgreSQL-database met dezelfde tabelstructuur. De agent is Claude; de verzender wordt waarschijnlijk Brevo. **Rondo**, een eigen toekomstig bedrijf, wordt later een agent-first verzender die rechtstreeks op Padhoc aansluit.

Padhoc wordt een open source-project (AGPL-kern, Apache-spec) met workspaces, zodat het zowel zelf te hosten is als als gehoste dienst kan worden aangeboden.

De naam combineert *paddock*, het afgezette terrein waar alles wordt gekeurd voordat het de baan op mag, met *ad hoc*: een agent stelt een vraag op het moment zelf, en Padhoc houdt het antwoord apart tot een mens het vrijgeeft. Tot 27 oktober 2026 heette het project Sealpod. De technische uitwerking voor het bouwteam staat in Bouwspecificatie.

## Het probleem

Agents kunnen steeds beter doelgroepen bedenken en campagnes voorbereiden, maar er ontbreekt een veilige manier om de lijst met mensen van de data naar de verzender te krijgen, en om achteraf te laten zien hoe die lijst tot stand kwam.

- **Bij 10 ontvangers** kan een agent de adressen gewoon meegeven. **Bij 1.000.000** gaat dat mis: het is traag, duur en foutgevoelig, en persoonsgegevens belanden in de context van een taalmodel.
- **Een mens moet goedkeuren**, maar dan wel precies déze lijst, niet "een lijst". Dat kan alleen als de lijst na goedkeuring niet meer kan veranderen.
- **Achteraf moet je kunnen aantonen** wie op de lijst stond, op basis van welke data en welke query. Dat vraagt de AVG, en het helpt bij elke klacht of audit.

Bestaande tools lossen dit niet op:

- **E-mailplatforms** zoals Brevo, Notifuse, Dittofeed, Plunk en listmonk hebben import-API's, maar geen proefrun, geen verzegeling en geen goedkeuring per lijst.
- **Reverse ETL** (Hightouch, Census) synchroniseert continu. Hightouch heeft goedkeuringsflows, maar die gaan over wijzigingen aan de pijplijn, niet over de data van één run. Precies dat gat vult Padhoc.
- **Tabelformaten** zoals Iceberg en Delta kennen ook "snapshots" en "manifests", maar op tabelniveau: zonder doel, goedkeuring, bewaartermijn of afnemer.
- **MCP-servers voor databases** zijn bedoeld voor verkenning en hebben een plafond op het aantal rijen.
- **Agent-first verzenders** zoals Rondo accepteren een snapshot-ID voor grote lijsten, maar kunnen niet weten waar die lijst vandaan komt.

De kern van het probleem is het verschil tussen **besturing** (het denkwerk van de agent), **datatransport** (de rijen zelf) en **herkomst** (het bewijs). Padhoc scheidt de eerste twee en legt de derde vast.

## Het kernidee: de verzegelde snapshot

Een snapshot is een **foto** van een lijst op één moment, die daarna nooit meer verandert. Reverse ETL is eerder een live camerabeeld.

Een snapshot bestaat uit:

- **Parquet-bestand(en)** met alleen de kolommen die op de allowlist staan, zoals de sleutelkolom en merge-velden.
- **Een manifest**: snapshot-ID, tijdstip, bron, catalogusversie, doel, de query en een hash daarvan, het schema, de sleutelkolom en het sleuteltype, aantal rijen, aantal ongeldige en dubbele rijen, de ontdubbelregel, de SHA-256 van elk bestand, de vervaldatum en eventueel het ID van de oudersnapshot.
- **Een lidmaatschapsindex**: per rij een HMAC-SHA256 van de genormaliseerde sleutel, met een geheime sleutel per workspace. Dit bestand bevat geen persoonsgegevens in leesbare vorm en blijft bewaard nadat de Parquet-bestanden zijn verwijderd. Zie Bewaring en verwijdering.
- **Een vingerafdruk**: de hash van het manifest, **ondertekend** met de sleutel van de workspace. Een goedkeuring hangt daaraan vast. Verandert er één adres, dan klopt de vingerafdruk niet meer en vervalt de goedkeuring. Dankzij de handtekening kan een afnemer een snapshot ook controleren zonder de Padhoc-API te vertrouwen.

De agent ziet alleen een rapport (aantallen, verdelingen, gemaskeerde voorbeelden, waarschuwingen en het verschil met de oudersnapshot) en geeft alleen het snapshotnummer door.

### Afgeleide snapshots

Een snapshot kan een **kind** zijn van een andere snapshot: dezelfde data, met één vastgelegde bewerking erop, bijvoorbeeld "rijen zonder consent eruit" of "dit ene adres verwijderd na een verwijderverzoek". Een kind heeft een eigen manifest en vingerafdruk en verwijst via `parent_id` naar de ouder. Zo blijft de goedkeuring altijd gebonden aan de lijst die ook écht geleverd wordt, en niet aan een eerdere versie waar later nog iets van af ging.

Regel: een kind dat het systeem zelf maakt en dat alleen rijen verwijdert, erft de goedkeuring van de ouder. Alles wat rijen toevoegt of verandert, vraagt een nieuwe goedkeuring.

### Waarom het geen reverse ETL is


|             | Reverse ETL                    | Padhoc                                                   |
| ----------- | ------------------------------ | --------------------------------------------------------- |
| Doel        | Systemen continu gelijk houden | Een beslismoment vastleggen                               |
| Data        | Verandert mee met de bron      | Bevroren en verzegeld                                     |
| Richting    | Duwt naar bekende bestemmingen | Op referentie ophalen of eenmalig leveren                 |
| Gebruiker   | Een vooraf ingerichte pijplijn | Losse vragen van een agent, met samenvattingen en grenzen |
| Goedkeuring | Op wijzigingen aan de pijplijn | Op de data van één run, per bestemming                    |
| Bewijs      | Hoe de data nu is              | Hoe de data was toen er besloten werd                     |


Reverse ETL-tools gebruiken intern ook snapshots, maar dan als tussenstap. Bij Padhoc is de snapshot het eindproduct.

## Hoe het werkt, end-to-end

De agent stuurt alleen: hij verkent, probeert, vraagt aan, beoordeelt en geeft een nummer door. De data gaat rechtstreeks van database naar opslag naar afnemer.

[embedded content: Padhoc-flow · besturing boven, datatransport onder

Boven loopt de besturing: de agent vraagt en krijgt een rapport met een nummer terug. Onder loopt de data, van database via opslag naar de afnemer, die hash en handtekening controleert.

1. **Inrichting (eenmalig).** In de database komt een read-only gebruiker en een apart schema met views, bijvoorbeeld `padhoc.marketing_contacts`. De views zíjn het beleid: alleen toegestane kolommen, en bijvoorbeeld alleen mensen met marketingconsent. In Padhoc registreer je een bron met sleutelkolom en sleuteltype, een maximum aantal rijen en een standaard bewaartermijn. Per workspace staan de toegestane **doelen** vast (bijvoorbeeld `marketing`, `service`, `wettelijke_melding`, `analyse`), elk gekoppeld aan de views die ervoor gebruikt mogen worden. Er zijn drie soorten tokens: agent, service en admin.
2. **Verkennen.** Via `describe_source` en `get_dataset` leert de agent wat er in een bron zit: datasets, kolommen, segmenten, voorbeeldqueries. Nooit rijen.
3. **Proefrun (seconden, niets opgeslagen).** `preview_query(source, query, purpose)` controleert de query en geeft aantallen, verdelingen en gemaskeerde voorbeelden terug zonder iets te materialiseren. Hier itereert de agent, goedkoop en zo vaak als nodig.
4. **Aanvraag.** `create_snapshot(source, query, purpose, ttl_days)`. Dezelfde controle als bij de proefrun: precies één SELECT, alleen views die bij dit doel horen, de sleutelkolom erin, geen niet-deterministische functies, rijschatting onder het maximum. Te groot of ongeldig betekent een duidelijke foutcode; anders status `queued`.
5. **Uitvoeren (worker).** In één transactie met `REPEATABLE READ`, zodat de hele snapshot één moment in de tijd is. De data wordt met een server-side cursor in delen van 50.000 rijen gestreamd: sleutel normaliseren en valideren volgens het sleuteltype, ontdubbelen op de sleutel (eerste rij wint; de regel staat in het manifest), afwijkende rijen markeren. Het resultaat wordt Parquet.
6. **Verzegelen.** Per bestand een SHA-256, de lidmaatschapsindex, het manifest en de handtekening. Alles gaat naar `ws/{workspace_id}/snapshots/{snapshot_id}/` in de opslag; de velden van het manifest en de vingerafdruk komen daarnaast in Postgres (zie Waar de data staat). Padhoc overschrijft nooit iets. Status `sealed`.
7. **Rapport.** `get_snapshot(id)` geeft aantallen, verdelingen, vijf gemaskeerde voorbeelden, waarschuwingen en, als er een ouder is, het verschil: hoeveel erbij, hoeveel eraf. Geen adressen, geen URL.
8. **Bijsturen.** Een andere query geeft een nieuwe snapshot met `parent_id`. De oude blijft tot de vervaldatum.
9. **Levering aanvragen.** `deliver_snapshot(snapshot_id, destination, list_name)` maakt een goedkeuringsverzoek aan. Standaard vraagt élke levering om een mens; automatisch goedkeuren is een bewuste instelling per bestemming en doel.
10. **Goedkeuren (mens, in Padhoc).** De goedkeurder ziet het rapport, de query, het doel, de catalogusversie, de bestemming en het verschil met de vorige snapshot, en keurt goed of af. De goedkeuring wordt vastgelegd aan de ondertekende vingerafdruk én de bestemming. Zie Goedkeuring.
11. **Overdracht.** De worker levert de data aan de bestemming (bijvoorbeeld Brevo), of een afnemer haalt hem op met een eigen service-token: kortlevende presigned URLs plus het ondertekende manifest. De afnemer controleert hashes en handtekening. Klopt iets niet, dan stopt alles. De agent geeft alleen het snapshot-ID door.
12. **Bij de afnemer.** Brevo past zijn eigen blokkades toe; Padhoc legt vast dat de data het systeem heeft verlaten. Bij Rondo, later: Rondo filtert op consent en suppressies, laat de verzending goedkeuren en verstuurt. Padhoc keurt de data-overdracht goed; de verzender keurt de verzending goed.
13. **Opruimen.** Na de bewaartermijn verdwijnen de Parquet-bestanden; manifest, query, auditlog en lidmaatschapsindex blijven. Zie Bewaring en verwijdering.

## Sleutelkolom

Elke bron heeft één sleutelkolom. Het sleuteltype bepaalt hoe Padhoc normaliseert, valideert en ontdubbelt, en welke bestemmingen de snapshot aankunnen.


| Sleuteltype | Normalisatie                          | Validatie               | Voorbeeldbestemmingen                                |
| ----------- | ------------------------------------- | ----------------------- | ---------------------------------------------------- |
| `email`     | Kleine letters, witruimte weg         | Syntax, domein met punt | Brevo, Resend, Rondo, advertentieplatforms (gehasht) |
| `phone`     | E.164, met een standaardland per bron | Lengte en landcode      | SMS, WhatsApp, advertentieplatforms (gehasht)        |
| `id`        | Geen                                  | Niet leeg               | Finance, sales, partners, analyses                   |


Alle drie zitten in v1. Een bestemming meldt welke sleuteltypen ze accepteert; een levering met het verkeerde type wordt geweigerd vóór de goedkeuring. Andere kolommen (merge-velden) gaan ongewijzigd mee, zolang ze op de allowlist staan.

## Bronnen

Elke bron is een losse adapter met vier taken: velden beschrijven, een aanvraag controleren, rijen streamen en melden welke querytaal hij spreekt. Het manifest legt brontype, querytaal en API-versie vast, en `describe_source` vertelt de agent wat een bron kan.

**In v1 werkt alleen PostgreSQL.** ClickHouse, Shopify en andere bronnen volgen na v1. Ze staan in de tabel om te laten zien dat de adapter-interface ze later aankan; er wordt nu nog niet aan gebouwd.


| Bron                | Querytaal              | Hoe de data binnenkomt                             | Aandachtspunten                                                                                             |
| ------------------- | ---------------------- | -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| **PostgreSQL (v1)** | SQL                    | Server-side cursor, gestreamd in delen             | Read-only rol en views; statement timeout; bij voorkeur een read replica                                    |
| ClickHouse (na v1)  | SQL                    | Native Parquet-output                              | Niet als managed database bij DigitalOcean: zelf hosten of ClickHouse Cloud; read-only via `readonly=1`     |
| Shopify (na v1)     | ShopifyQL-segmentquery | Segmentleden per 1.000, of Bulk Operations (JSONL) | Beschermde klantdata niveau 2 voor e-mail en naam; bij een publieke app drie verplichte compliance-webhooks |


### Bronsjablonen: het Fanalists-model

Fanalists heeft per klant een eigen PostgreSQL-database met dezelfde tabelstructuur. Daarom kent Padhoc **bronsjablonen**: één catalogus plus één set view-definities, gedeeld door veel verbindingen. Elke klantdatabase is een bron die het sjabloon gebruikt; de catalogus wordt één keer goed gemaakt en geldt overal.

- De views worden per klantdatabase aangemaakt, als onderdeel van de migraties die Fanalists toch al draait voor schemawijzigingen. Zo zit het beleid in de database zelf en niet alleen in Padhoc.
- Agent-tokens kunnen worden beperkt tot één of meer bronnen, zodat een agent die voor klant A werkt niet bij klant B kan.
- Snapshots zijn per bron, dus data van twee klanten komt nooit in één snapshot.

**Shopify kan in v1 al indirect:** eerst naar de database syncen met Airbyte of dlt, waarna Padhoc puur SQL blijft. Dat is simpeler, maar geeft vertraging en een extra kopie van persoonsgegevens.

**Bonus bij een latere Shopify-adapter:** per klant zijn de e-mailmarketingstatus, het consent-tijdstip en het opt-in-niveau beschikbaar. Die kunnen als kolom mee, als goed onderbouwde input voor de consent-administratie van de afnemer. De webhook `customers/redact` sluit aan op verwijderverzoeken.

## Semantische laag (catalogus)

Een agent kan alleen een goede query schrijven als hij weet wat er in een bron zit. Dat verschilt per database en per organisatie, en het mag niet worden afgeleid door de agent rijen te laten bekijken. Daarom legt de gebruiker per bronsjabloon een **catalogus** vast: een semantische laag die tegelijk documentatie voor de agent is en beleid voor Padhoc.

- **Wat erin staat:** datasets (de views) met omschrijving en grain, kolommen met betekenis, type, toegestane waarden en PII-niveau, relaties tussen datasets, benoemde segmenten zoals "actieve klant", een woordenlijst met bedrijfstermen, voorbeeldqueries, en per dataset de doelen waarvoor hij gebruikt mag worden.
- **Hoe hij ontstaat:** Padhoc leest de structuur en de `COMMENT ON`-teksten uit de database (nooit de data zelf) en maakt een concept. De admin vult aan en publiceert, in de console of als YAML-bestand dat in git kan leven.
- **Hoe de agent hem gebruikt:** via `describe_source` en `get_dataset` leert de agent wat er is; met `preview_query` controleert hij zijn query vooraf. Segmenten gebruikt hij als `{{segment:actieve_klant}}`, zodat businesslogica op één plek beheerd blijft.
- **Beleid:** wat niet in de catalogus staat, bestaat voor de agent niet. Alleen kolommen die als exporteerbaar zijn gemarkeerd mogen in een snapshot, en elke snapshot legt de catalogusversie vast.

De volledige uitwerking, met een voorbeeldcatalogus, staat in het tabblad Bouwspecificatie.

## Querytaal: SQL met structurele grenzen

De agent schrijft gewone SQL. Dat is een bewuste keuze boven een eigen filtertaal:

- Claude schrijft uitstekende SQL en kent elke constructie; een eigen filtertaal moet hij eerst leren uit tool-beschrijvingen en is altijd minder uitdrukkingsvol.
- De grootste fout is niet kwaadaardige SQL maar geldige SQL die iets vergeet, zoals het consentfilter. Dat lost een filtertaal niet op; dat lost beleid in de database op.
- Een filtertaal is veel bouwwerk en levert in v1, met één bron, weinig op.

Daarom liggen de grenzen niet in de querytaal maar eromheen:

1. **Views zijn beleid.** Consent, toegestane kolommen en zichtbare rijen zitten in de view, afgedwongen door de database.
2. **Doelen beperken views.** Een query met doel `marketing` mag alleen datasets gebruiken die voor marketing zijn vrijgegeven.
3. **Vormcontrole met sqlglot.** Precies één SELECT, alleen bekende views, de sleutelkolom in het resultaat, geen DDL en geen `INTO`. Niet-deterministische functies zijn niet toegestaan; `now()` wordt vervangen door een parameter `:asof` die Padhoc invult en in het manifest vastlegt, zodat de query later exact herhaald kan worden. Dit is een tweede slot, naast de read-only rol.
4. **Segmenten als macro's.** `{{segment:actieve_klant}}` wordt server-side vervangen door de definitie uit de catalogus.
5. **Rijplafond en statement timeout** per bron, en een aanbeveling om op een read replica te werken.

Een filtertaal die naar SQL compileert kan later alsnog, als tweede manier: voor bronnen die geen SQL spreken (Shopify) en voor omgevingen waar een agent geen SQL mag schrijven.

## Leveringen

Een snapshot bereikt een ander systeem op één van drie manieren, en altijd zonder dat de rijen door de agent gaan.


| Manier                             | Hoe                                                                                                                                   | Voorbeeld                                                                                                    |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| De bestemming haalt zelf op        | Padhoc geeft een kortlevende presigned link naar een CSV-variant (ook gehasht); de bestemming meldt via een callback dat ze klaar is | Brevo: import met `fileUrl` en `notifyUrl`, optioneel in een nieuwe lijst                                    |
| Padhoc pusht zelf                 | De worker zet Parquet om naar het gevraagde formaat en uploadt                                                                        | Resend Contacts Import (CSV); later Rondo's audiences-endpoint en advertentieplatforms met gehashte sleutels |
| Een afnemer haalt op via een grant | Service-token, presigned URLs, ondertekend manifest, hashcontrole                                                                     | Rondo (later), n8n, Airbyte, een eigen script                                                                |


De agent roept `deliver_snapshot(snapshot_id, destination, list_name)` aan. Daarbij gelden drie regels:

1. **Alleen vooraf ingestelde bestemmingen.** Een admin stelt per workspace in waarheen geleverd mag worden, met versleutelde inloggegevens. Een agent kan nooit "lever aan deze URL" vragen. Dit is de belangrijkste bescherming tegen datalekken via prompt injection.
2. **Goedkeuring standaard aan.** Elke levering wacht op een mens, tenzij een admin voor een bestemming en doel bewust automatisch goedkeuren heeft ingesteld. Zie Goedkeuring.
3. **Elke levering in het auditlog:** snapshot, vingerafdruk, bestemming, goedkeurder, tijdstip en resultaat.

### Brevo in detail

- Contacten worden herkend op e-mail. `updateExistingContacts` staat standaard aan en overschrijft attributen; `emptyContactsAttributes` staat standaard uit, zodat lege velden niets wissen.
- Attributen die niet in het Brevo-account bestaan, worden stilzwijgend genegeerd. Padhoc controleert ze daarom vooraf en stopt anders met een duidelijke fout.
- **Veilige standaard:** alleen e-mail plus een nieuwe lijst per snapshot (`padhoc-{id}-{naam}`). Bestaande contacten worden dan alleen aan de lijst toegevoegd.
- Attributen alleen via een expliciete mapping per bestemming, met `emptyContactsAttributes` altijd uit.
- Padhoc zet nooit `emailBlacklist` en probeert nooit blokkades op te heffen. Consent verandert nooit via een import.
- Na de levering staan de contacten in Brevo, waar de bewaartermijn van Padhoc niet meer geldt. Het auditlog legt vast dat de data het systeem heeft verlaten.

## Goedkeuring

Goedkeuring gebeurt in Padhoc, altijd, ook als de bestemming later zelf nog een goedkeuring kent.

- **Wat wordt goedgekeurd:** één snapshot (ondertekende vingerafdruk) naar één bestemming, met lijstnaam en doel. Niet "een lijst", maar déze lijst.
- **Wat de goedkeurder ziet:** het rapport (aantallen, verdelingen, gemaskeerde voorbeelden, waarschuwingen), de query en het doel, de catalogusversie, de bron, de bestemming en de mapping, en het verschil met de vorige snapshot uit dezelfde reeks. Zonder dat verschil wordt een goedkeuring van een miljoen rijen een stempel; met "12.431 erbij sinds vorige week, drie nieuwe landen" is het een beslissing.
- **Wie mag goedkeuren:** ingelogde leden met de rol owner of admin; later een aparte rol approver. Een agent-token kan nooit goedkeuren; er is geen tool voor, bewust.
- **Hoe, vóór de console:** in M4 een goedkeuringspagina achter de login, met de openstaande verzoeken als eerste versie van de inbox. Wie e-mail, Slack of een webhook heeft ingesteld, krijgt daarnaast een melding met een link naar het verzoek. De volledige console komt in M5. Zie Meldingen.
- **Standaard:** elke levering vraagt goedkeuring. Automatisch goedkeuren is een instelling per bestemming en doel, met een rijplafond, bijvoorbeeld: doel `analyse` naar de eigen bucket tot 10.000 rijen.
- **Vervalt bij:** een andere vingerafdruk, een andere bestemming of het verlopen van de snapshot. Een kind dat alleen rijen verwijdert, erft de goedkeuring.
- **Later, met Rondo:** Padhoc keurt de data-overdracht goed, Rondo de verzending (inhoud, consent, timing). Twee beslissingen, twee logs, één snapshot-ID dat ze verbindt.

## Meldingen

Padhoc heeft een eigen inbox die altijd werkt. E-mail, Slack en webhooks zijn optioneel: wie niets koppelt, ziet elk goedkeuringsverzoek toch in de console.

- **Wat een melding is.** Een gebeurtenis die een mens moet zien, zoals "levering wacht op goedkeuring", "levering mislukt" of "snapshot verloopt morgen". Elke melding is een rij in de tabel `notifications`: workspace, ontvanger, type, de snapshot of levering waar het om gaat, en of hij gelezen is. Die rij wordt weggeschreven in dezelfde transactie als de gebeurtenis zelf, zodat er geen melding kwijtraakt.
- **In de console.** Een bel met een teller en een lijst "Wacht op jouw goedkeuring". Elke 30 seconden verversen is genoeg; er is geen realtime-verbinding nodig.
- **Doorsturen.** Een procrastinate-job stuurt elke melding door naar de ingestelde kanalen. Elke gebruiker kiest per type melding de kanalen; de inbox staat altijd aan.


| Kanaal                   | Instelling                          | Opmerking                                                                                                   |
| ------------------------ | ----------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| E-mail via SMTP          | `PADHOC_SMTP_URL`, per installatie | Werkt met elke aanbieder: Brevo, Resend (`smtp.resend.com`), SES, Postmark, Mailgun of een eigen mailserver |
| E-mail via de Resend-API | API-sleutel, per installatie        | Via HTTPS, voor hosts die uitgaande SMTP-poorten blokkeren; DigitalOcean doet dat bij Droplets voor veel accounts |
| Slack                    | Incoming webhook, per workspace     | Korte samenvatting met een link                                                                             |
| Webhook                  | URL en geheim, per workspace        | Ondertekende JSON; dekt Teams, n8n, Discord en eigen systemen                                               |


- **Geen persoonsgegevens in meldingen.** Alleen nummer, aantallen, doel en bestemming, plus een link: "Goedkeuring gevraagd: snapshot 123, 12.431 rijen, doel marketing, naar Brevo." De details blijven achter de login.
- **Kanalen stelt een admin in.** Net als bij bestemmingen kan een agent geen kanaal toevoegen of een melding naar een vrij adres laten sturen.
- **E-mail achter een interface.** SMTP en de Resend-API zijn de eerste twee implementaties. Andere aanbieders kunnen als bijdrage worden toegevoegd zonder de kern aan te passen.
- **Los van Resend als bestemming.** Resend kan ook een bestemming voor leveringen zijn (zie Leveringen). Dat is een aparte instelling met een eigen API-sleutel: de e-mails van Padhoc zelf lopen nooit via het account van een bestemming.

## Beveiliging, privacy en AVG

De veiligheid zit in het systeem, niet in instructies aan de agent: wat de agent niet mag, kan hij ook niet.

- **Alleen lezen, afgedwongen door de database.** Een read-only gebruiker op een apart schema met views. De database bepaalt wat Padhoc ooit kan zien.
- **Dataminimalisatie.** Alleen kolommen op de allowlist komen in een snapshot.
- **De agent ziet geen rijen.** Alleen aantallen, verdelingen en gemaskeerde voorbeelden zoals `j***@gmail.com`.
- **Geen URL's naar de agent.** Alleen een snapshotnummer. Afnemers vragen met hun eigen service-token toegang aan.
- **Hash- en handtekeningcontrole bij elke overdracht.** Een gewijzigd of verwisseld bestand wordt geweigerd, ook door een afnemer die de Padhoc-API niet vertrouwt.
- **Goedkeuring buiten het model**, gebonden aan de vingerafdruk én de bestemming, standaard verplicht.
- **Alleen vooraf ingestelde bestemmingen.**
- **Korte bewaartermijn.** Standaard 7 dagen, maximaal 30 dagen in de gehoste versie; daarna verdwijnt de data en blijft alleen het bewijs.
- **Opslag in de EU.** Bijvoorbeeld DigitalOcean Spaces in Amsterdam (AMS3).
- **Versleutelde inloggegevens en sleutels.** Wachtwoorden van bronnen en bestemmingen worden per workspace versleuteld. De HMAC-sleutel en de handtekeningsleutel zijn ook per workspace, met de hoofdsleutel buiten de database.

### Dreigingsmodel

Waartegen Padhoc beschermt:

- Persoonsgegevens in bulk in de context van een taalmodel.
- Prompt injection die de agent "stuur dit naar deze URL" laat doen: er zijn geen vrije bestemmingen en geen downloadtool.
- Een lijst die tussen goedkeuring en verzending verandert of wordt verwisseld.
- Een agent die ongemerkt een andere lijst levert dan is goedgekeurd.

Waartegen Padhoc níet volledig beschermt, en wat we eraan doen:

- **Een gecompromitteerde agent die aantallen en voorbeelden als orakel gebruikt.** Een query op één persoon geeft aantal 1 en een gemaskeerd domein; verschilvragen lekken meer. Maatregelen: geen voorbeelden en geen fijne verdelingen onder een minimum van k rijen, een limiet op proefruns en snapshots per token per uur, en alles in het auditlog.
- **Een agent die een legitieme bestemming misbruikt**, bijvoorbeeld iedereen in een Brevo-lijst zetten. Maatregel: goedkeuring standaard aan.
- **De beheerder van de gehoste dienst zelf.** Maatregel: verwerkersovereenkomst, EU-opslag, en later de optie om worker en opslag bij de klant te laten draaien.

### Bewaring en verwijdering

- Parquet-bestanden verdwijnen na de bewaartermijn.
- Manifest, query, auditlog en lidmaatschapsindex blijven zolang het auditlog bewaard wordt (instelbaar per workspace, standaard twee jaar). De index bevat alleen HMAC's en beantwoordt "stond dit adres in snapshot 123?" en "in welke snapshots stond dit adres?" zonder dat Padhoc adressen bewaart.
- **Verwijderverzoek.** Padhoc zoekt de HMAC in alle indexen. Actieve, nog niet geleverde snapshots krijgen een kind zonder die rij, dat de goedkeuring erft. Al geleverde snapshots worden alleen gelogd; de bestemming verwerkt het verzoek in haar eigen suppressielijst. Een hele snapshot laten vervallen om één persoon is niet nodig en helpt ook niet.
- **Crypto-shredding.** Wie een workspace opheft, vernietigt de HMAC-sleutel, waarna alle indexen betekenisloos worden.
- **Juridisch.** Een HMAC met geheime sleutel is pseudonimisering, geen anonimisering: de index blijft persoonsgegevens, bewaard op grond van de verantwoordingsplicht. Of de entry van iemand met een verwijderverzoek mag blijven staan, moet juridisch worden getoetst; zie open vragen.

Voor de gehoste versie wordt Padhoc verwerker van persoonsgegevens. Daar horen een verwerkersovereenkomst, een lijst van subverwerkers, een procedure voor datalekken en korte standaard-bewaartermijnen bij.

## Agent-interface

De agent krijgt bewust weinig tools via MCP; alles wat data verplaatst, ligt bij services met een eigen token.


| MCP-tool                                                | Doet                                                                                                                               |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `list_sources`, `describe_source`, `get_dataset`        | Bronnen en hun catalogus: datasets, kolommen, segmenten, voorbeeldqueries                                                          |
| `preview_query`                                         | Query controleren en een proefrun doen: aantallen, verdelingen, gemaskeerde voorbeelden, uitleg bij fouten; niets wordt opgeslagen |
| `create_snapshot`, `get_snapshot`, `list_snapshots`     | Snapshot aanvragen, status en rapport ophalen, overzicht                                                                           |
| `list_destinations`, `deliver_snapshot`, `get_delivery` | Levering aanvragen naar een vooraf ingestelde bestemming, en de status (wacht op goedkeuring, geleverd, geweigerd) volgen          |


Geen tool om data te downloaden, toegang aan te vragen of goed te keuren: dat kan alleen een service via `POST /snapshots/{id}/grants`, respectievelijk een mens in de goedkeuringspagina.

Dezelfde functies zijn beschikbaar via een REST API, met foutcodes die een agent kan lezen en idempotency-keys voor alles wat iets verandert.

**Tokens en rollen per workspace:**

- **Agent-token:** snapshots maken, rapporten lezen, leveringen aanvragen; optioneel beperkt tot bepaalde bronnen en doelen.
- **Service-token:** per afnemer, alleen toegang aanvragen tot goedgekeurde data.
- **Admin-token:** bronnen, bestemmingen, beleid en leden beheren.
- **Leden:** owner, admin en viewer; later approver. Zie Leden en inloggen.

## Leden en inloggen

Tokens zijn voor machines, mensen loggen in. Inloggen hangt niet af van een externe dienst, zodat zelf hosten zonder account bij een derde partij blijft werken.

- **Wachtwoord, altijd beschikbaar.** Gehasht met argon2. Sessies staan in Postgres en lopen via een cookie van de API.
- **Magic link**, alleen als er e-mail is ingesteld (zie Meldingen).
- **OIDC, later.** Met elke aanbieder: Google, Microsoft, Keycloak of Authentik. Of dat in de kern komt of alleen in de gehoste versie, is een open vraag.
- **De eerste admin.** Bij de eerste start zet Padhoc een eenmalige setup-link in de logs, zoals Jupyter dat met zijn token-URL doet. Daarnaast is er `padhoc admin create` op de commandoregel. Dit is de enige link die ooit in de logs komt; links om in te loggen of goed te keuren nooit.
- **Gebruikers en workspaces.** Een gebruiker bestaat los van een workspace en kan lid zijn van meerdere. Het lidmaatschap en de rol (owner, admin, viewer, later approver) horen bij de workspace.
- **Goedkeuren kan alleen ingelogd.** Een link in een e-mail of Slack-bericht opent het verzoek, maar keurt niets goed. Zo wordt een doorgestuurde e-mail nooit een goedkeuring.

## Architectuur en stack

Python voor alles wat met data werkt, Next.js voor de console, en DigitalOcean als standaard-hosting, met opslag die werkt bij elke S3-compatibele aanbieder.


| Onderdeel                              | Techniek                                                                                                                                               | Op DigitalOcean                             |
| -------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------- |
| API + MCP-server                       | FastAPI + MCP Python SDK                                                                                                                               | App Platform web service                    |
| Worker (exports, leveringen)           | Python: psycopg 3, pyarrow, sqlglot, phonenumbers (latere bronnen krijgen hun eigen driver)                                                            | App Platform worker (geen eigen URL)        |
| Metadata, auditlog, meldingen en queue | Postgres, met procrastinate als queue (zie Waar de data staat)                                                                                         | Managed Postgres                            |
| Opslag                                 | S3-API via boto3, of Apache OpenDAL                                                                                                                    | Spaces in AMS3, private bucket              |
| Handtekeningen en index                | Ed25519 per workspace voor manifesten; HMAC-SHA256 per workspace voor de lidmaatschapsindex; sleutels versleuteld met een hoofdsleutel uit de omgeving | Hoofdsleutel als secret in App Platform     |
| Inloggen                               | Wachtwoorden met argon2, sessies in Postgres, magic links via e-mail                                                                                   | Onderdeel van de API                        |
| E-mail en meldingen                    | SMTP (elke aanbieder) of de Resend-API; Slack en webhooks via HTTPS                                                                                    | Bij geblokkeerde SMTP-poorten: Resend-API   |
| Opruimen                               | Scheduled job                                                                                                                                          | App Platform job (minimaal elke 15 minuten) |
| Console                                | React, Tailwind en shadcn/ui; Next.js of een Vite-SPA die de API-container meelevert (zie Open source)                                                 | App Platform of static site                 |
| Vaste IP-adressen voor klant-firewalls | Dedicated egress IPs                                                                                                                                   | Betaalde functie, niet met VPC              |


**Opslag bij andere aanbieders.** Omdat alles tegen de S3-API is geschreven, werken ook AWS S3, Cloudflare R2 (met EU-jurisdictie), Hetzner, Scaleway, OVH en zelf gehoste MinIO of Garage. Google Cloud Storage en Azure Blob gaan via OpenDAL. Aandachtspunten:

- Sinds boto3 1.36 zijn standaard-checksums bij sommige S3-compatibele aanbieders een probleem. Zet voor niet-AWS-endpoints `request_checksum_calculation` en `response_checksum_validation` op `when_required`.
- Lifecycle-regels worden niet overal ondersteund: de eigen scheduled job verwijdert, de lifecycle-regel is vangnet.
- "Nooit overschrijven" dwingt Padhoc zelf af met unieke sleutels, niet via functies van een specifieke aanbieder.
- Adresstijl (pad of subdomein) is een instelling per opslagconfiguratie.

**Schaal.** Een miljoen rijen met e-mail en een paar velden is als Parquet naar schatting enkele tientallen MB; de lidmaatschapsindex komt daar zo'n 32 MB bij. Omdat de worker in delen streamt, volstaat een kleine instance.

### Waar de data staat

Alles wat Padhoc zelf bijhoudt, staat in Postgres. Alleen de bestanden van een snapshot staan in de objectopslag.


| Wat                                                      | Waar                                                              | Opmerking                                                                                                                                 |
| -------------------------------------------------------- | ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Gebruikers en sessies                                    | Postgres                                                          | De enige tabellen zonder `workspace_id` (zie Leden en inloggen)                                                                           |
| Workspaces, lidmaatschappen en tokens                    | Postgres                                                          | Elk met `workspace_id`                                                                                                                    |
| Bronnen, bestemmingen, kanalen, doelen, catalogusversies | Postgres                                                          | Inloggegevens versleuteld per workspace                                                                                                   |
| Snapshots, goedkeuringen, leveringen, grants             | Postgres                                                          | Met de velden van het manifest en de vingerafdruk, zodat `list_snapshots`, goedkeuringen en het auditlog geen bestanden hoeven te lezen |
| Auditlog en meldingen                                    | Postgres                                                          | Auditlog standaard twee jaar bewaard                                                                                                      |
| Jobqueue                                                 | Postgres, via procrastinate                                       | Geen aparte Redis of broker nodig                                                                                                         |
| Parquet, manifest, handtekening, lidmaatschapsindex      | Objectopslag, onder `ws/{workspace_id}/snapshots/{snapshot_id}/` | Het ondertekende manifest in de opslag is leidend: dat controleert een afnemer. De kopie in Postgres is om op te zoeken                   |
| Hoofdsleutel                                             | Omgevingsvariabele (secret)                                       | Nooit in de database                                                                                                                      |


**Alleen gewone Postgres en een S3-API.** Dat zijn de enige harde afhankelijkheden, ingesteld met `PADHOC_DATABASE_URL` en de `PADHOC_S3_*`-variabelen. Padhoc gebruikt geen functies van een specifieke Postgres-aanbieder, dus elke host werkt: DigitalOcean Managed Postgres, Amazon RDS, Neon, Supabase of een eigen server. Diensten van zo'n platform, zoals Supabase Auth of PostgREST, gebruikt Padhoc bewust niet: de API is de enige weg naar de data, omdat daar tokens, doelen en goedkeuring worden afgedwongen. Procrastinate gebruikt LISTEN/NOTIFY; verbind daarom rechtstreeks of via een pooler in sessiemodus, niet via een transactie-pooler (bij Supabase poort 6543).

## Multi-tenancy, licentie en gehoste versie

Eén codebase: wie zelf host draait één workspace, de gehoste versie draait er duizenden.

### Workspaces

- **Harde grens.** Elke tabel heeft vanaf dag één een `workspace_id` (behalve gebruikers en sessies, want een gebruiker kan lid zijn van meerdere workspaces), in een gedeeld schema, en de applicatie filtert er altijd zelf op. Postgres row-level security als vangnet, en limieten per workspace, komen met de gehoste versie; ze hoeven de eerste snapshot niet op te houden.
- **Opslag per workspace.** Een eigen prefix: `ws/{workspace_id}/snapshots/{snapshot_id}/`. Later "bring your own bucket": de data blijft bij de klant, Padhoc host alleen de besturing.
- **Limieten per workspace** (gehoste versie). Gelijktijdige exports, rijen per maand en opslag. Zo legt één klant de rest niet stil, en de limieten vormen de prijsbasis.

### Hosting: direct verbinden

De gehoste versie verbindt rechtstreeks met de database van de klant, vanaf vaste egress-IP's die de klant op zijn firewall toestaat. Dat is de lichtste vorm: geen software bij de klant. Wie zijn database niet open wil zetten, host Padhoc zelf.

Later kan daar een tussenvorm bij: dezelfde worker, maar draaiend bij de klant naast de database, met de Parquet-bestanden in de bucket van de klant en alleen manifesten en hashes naar de gehoste besturing. Omdat de worker in de open source-versie al los draait, is dat vooral configuratie, geen nieuw product.

### Licentie


| Onderdeel                         | Licentie   | Waarom                                                                                                                               |
| --------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| Kern (API, worker, console)       | AGPL-3.0   | Echt open source; wie het als dienst aanbiedt, deelt aanpassingen. Gebruikelijk in deze categorie (Plunk, listmonk, Keila, Notifuse) |
| Snapshot-spec, SDK's, MCP-clients | Apache-2.0 | Anderen kunnen het formaat vrij overnemen en snapshots offline verifiëren, zodat het een standaard kan worden                        |


Daarnaast een CLA voor bijdragers en een geregistreerd merk "Padhoc": de code is open, de naam beschermt de gehoste dienst. De CLA houdt bewust ruimte voor latere commerciële licenties; dat zeggen we hardop in de README, zodat niemand zich later bedrogen voelt. FSL (van Sentry) is een alternatief: twee jaar geen concurrerende commerciële versie, daarna Apache of MIT, maar geen officiële OSI-open source.

### Gehoste versie

Betalen voor gemak: geen beheer, hosting in de EU, vaste egress-IP's, hogere limieten, SSO, export van het auditlog, SLA's en "bring your own bucket". De zelf-gehoste versie blijft volwaardig.

## Open source: repo, onboarding en community

Padhoc is vanaf de eerste commit publiek. Dat vraagt meer dan een licentiebestand: een buitenstaander moet het binnen een kwartier kunnen draaien, binnen een uur kunnen begrijpen en binnen een dag kunnen bijdragen. Dit hoort bij M0, niet bij "later".

**Repo-indeling** (één monorepo, `padhoc/padhoc`):


| Map                              | Inhoud                                                                                        | Licentie   |
| -------------------------------- | --------------------------------------------------------------------------------------------- | ---------- |
| `api/`                           | FastAPI, MCP-server, REST                                                                     | AGPL-3.0   |
| `worker/`                        | Exports, verzegeling, leveringen, opruimen                                                    | AGPL-3.0   |
| `console/`                       | Beheeromgeving                                                                                | AGPL-3.0   |
| `spec/`                          | Snapshot-spec: manifest als JSON Schema, lidmaatschapsindex, handtekening, versiebeleid       | Apache-2.0 |
| `sdk/python/`, `sdk/typescript/` | Snapshots ophalen en verifiëren, MCP-client                                                   | Apache-2.0 |
| `deploy/`                        | Docker Compose, later Helm                                                                    | AGPL-3.0   |
| `examples/`                      | Demo-database met catalogus-YAML, in de stijl van een Fanalists-klant maar met verzonnen data | AGPL-3.0   |
| `docs/`                          | Architectuur, ontwikkelen, uitrollen, configuratie, releases, dreigingsmodel, beslissingen    | CC-BY-4.0  |


Code die alleen de gehoste dienst nodig heeft (aanmelden, facturatie, limieten) leeft in een aparte privérepo. De grens staat in de README, zodat niemand hoeft te raden wat open is.

**Binnen een kwartier draaien.** `docker compose up` start API, worker, Postgres, MinIO en console, met een demo-bron en catalogus al ingericht. Geen account bij een derde partij, geen API-sleutel, geen gehoste dienst nodig; dat is een harde eis. Ook geen mailserver: inloggen gaat met een wachtwoord, en de eerste admin krijgt een setup-link in de logs. Wie de e-mails wil zien, start Mailpit mee met `docker compose --profile mail up`. Daarnaast een gepubliceerd Docker-image op GHCR, `padhoc` op PyPI (SDK plus CLI) en `@padhoc/sdk` op npm. Omdat de gebruikers agents zijn: een MCP-configuratiesnippet in de README en een `AGENTS.md` die een agent kan lezen om de repo op te zetten, zoals OpenBot doet met zijn `prompt.txt`.

**Contributor-bestanden.** README met wat, waarom, status (alpha, eerlijk), quickstart en architectuurdiagram; `CONTRIBUTING.md`; `CODE_OF_CONDUCT.md`; `SECURITY.md` met een meldprocedure voor kwetsbaarheden, wat voor een privacyproduct geen formaliteit is; `LICENSE` en `LICENSE-APACHE`; CLA via cla-assistant; issue- en PR-templates; `CODEOWNERS`; `CHANGELOG.md` met semver; beslissingen als ADR in `docs/decisions/`, te beginnen met "SQL in plaats van een filtertaal"; de roadmap als publieke GitHub-milestones.

**CI en supply chain.** Lint en types (ruff en mypy; biome voor de console), tests tegen een echte Postgres in CI, een smoke-test die de compose-stack opstart en één snapshot maakt, scans van workflows (zizmor), dependencies (pip-audit, renovate) en images (trivy), en ondertekende releases met SBOM (sigstore). Voor een product dat vertrouwen verkoopt, is dit ook marketing.

**Ontwikkelervaring.** `uv` voor Python, één `make dev`, `.env.example`, pre-commit, een devcontainer, en elke tool-beschrijving van de MCP-server vastgelegd in een snapshot-test, zodat een wijziging aan de agent-interface zichtbaar is in de PR.

**Console-stack.** Tailwind plus shadcn/ui: de componenten komen als broncode in de repo, zodat bijdragers gewone React lezen in plaats van een bibliotheek te leren. Dat is de gangbare keuze in open source-consoles van deze generatie (Langfuse, Formbricks, Documenso, OpenStatus, OpenBot). Open keuze: Next.js, of een Vite-SPA die de API-container als statische bestanden meelevert, zodat zelf hosten één container is zonder Node-runtime.

**Governance.** Eén maintainer in het begin, beslissingen als ADR, een versiebeleid (semver; de spec los van de code), en een supportbeleid: community voor zelf gehost, SLA voor de gehoste dienst.

## Use cases

Overal waar een lijst van mensen of records een beslissing of actie voedt, past Padhoc. Veel toepassingen werken direct, zonder agent-first verzender.


| Use case                                                              | Sleutel          | Wat Padhoc toevoegt                                                              | Direct bruikbaar |
| --------------------------------------------------------------------- | ---------------- | --------------------------------------------------------------------------------- | ---------------- |
| Importeren in bestaande ESP's (Brevo, Resend, Mailchimp)              | e-mail           | Lijst plus bewijs van wie erin zat en waarom                                      | Ja               |
| Reproduceerbare analyses door agents                                  | id               | Exact dezelfde data opnieuw draaien; test- en evaluatiesets voor ML               | Ja               |
| Verplichte meldingen (storing, terugroeping, prijswijziging, datalek) | e-mail, telefoon | Vastleggen wie op dat moment geraakt was                                          | Ja               |
| Uitbetalingen, vouchers, tegoeden                                     | id               | Bevroren, goedgekeurde lijst voor finance                                         | Ja               |
| Enquêtes en panels                                                    | e-mail, id       | Vaste, reproduceerbare steekproef                                                 | Ja               |
| Data delen met partners of bureaus                                    | elk              | Minimale dataset die vanzelf verloopt, met log van wie hem ophaalde               | Ja               |
| Direct mail                                                           | id               | Adressenbestand met alleen de nodige velden                                       | Ja               |
| Sales-overdracht                                                      | id               | Accountlijst op referentie in plaats van gekopieerd                               | Ja               |
| Overdracht tussen agents                                              | elk              | "Geef een nummer door, niet de data" als standaardpatroon                         | Ja               |
| SMS, WhatsApp, push                                                   | telefoon         | Dezelfde snapshot voor elk kanaal                                                 | Via een afnemer  |
| Advertentiedoelgroepen (Meta, Google, LinkedIn)                       | e-mail, telefoon | Gehashte sleutels; achteraf aantoonbaar welke doelgroep bij welke campagne hoorde | Na v1            |


Voor de lancering ligt de focus op twee toepassingen: **Fanalists die met Claude doelgroepen bouwt en via Brevo verstuurt**, en **reproduceerbare datasets voor agents** (de AI- en data-community). Advertentiedoelgroepen volgen daarna: ze vragen een eigen adapter en een eigen juridische toets.

## Positionering: wat Padhoc wel en niet is

Padhoc levert beslissingen aantoonbaar af; het is geen ESP, geen ETL en geen vervanger van een synchronisatiepijplijn.

**Wel:**

- Het platform waarlangs agents data verplaatsen: naar een andere agent, of naar de systemen waarmee ze werken, op infrastructuur die je zelf host. Omdat je het zelf host, bepaal je wat een agent met elk bestand mag. Agents leveren zelf af via MCP, API of browser; rijen komen nooit in de context van het model, en een mens keurt goed (ADR 0009, 29 oktober 2026).
- De herkomstlaag voor lijsten die agents maken: welke data, welke query, welk moment, wie keurde goed.
- De standaard voor hoe agents data aan elkaar en aan systemen overdragen: op referentie, verzegeld en offline controleerbaar.
- De databron voor **Rondo**, de agent-first verzender die later volgt: die ontvangt het snapshot-ID, filtert op consent en suppressies, laat een mens de verzending goedkeuren en verstuurt. Padhoc beslist welke data er is; Rondo beslist wie er echt een mail mag krijgen.

**Niet:**

- **Geen ETL.** Data uit bronnen de database in halen blijft werk voor Airbyte, dlt of eigen scripts.
- **Geen reverse ETL.** Realtime of zeer frequente synchronisatie van alle attributen past niet bij het snapshotmodel.
- **Geen consent-administratie.** Die hoort bij de bron (de views) en bij de afnemer. Padhoc kan consentvelden uit een bron meenemen, maar neemt nooit zelf consentbeslissingen.
- **Geen verzender.** Padhoc verstuurt zelf geen e-mail.

**Wie al iets vergelijkbaars doet:** Hightouch heeft goedkeuringsflows, maar op pijplijnwijzigingen in plaats van op de data van een run. Sendsets (cold email voor agents) laat zien dat de agent-first aanpak werkt. Rondo (eigen project) wordt de verzender aan de andere kant van Padhoc. Geen van deze is een open, verzegelde herkomstlaag tussen database en verzender.

## Later

- **Opgeslagen definities en delta's.** Een vastgelegde query plus bestemming die op vaste tijden draait, eerst als volledige snapshot. Delta's met een watermerk (`WHERE updated_at > :since`, door Padhoc ingevuld en vastgelegd) en een `action`-kolom (`upsert` of `remove`) zijn in wezen reverse ETL met bewijs per stap: ze vragen een betrouwbare wijzigingskolom, kennis van de toestand bij de bestemming, en het segmentpredicaat moet ook op gewijzigde rijen worden geëvalueerd om "eruit gevallen" te kunnen zien. Pas bouwen als een klant het nodig heeft.
- **Advertentiedoelgroepen** (Meta, Google, LinkedIn): gehashte sleutels pushen; eigen adapter en eigen juridische toets.
- **ClickHouse- en Shopify-bronnen**, en een filtertaal voor bronnen zonder SQL.
- **Rondo als bestemming:** Rondo haalt op via een grant (voorkeur), of Padhoc pusht in delen naar Rondo's audiences-endpoint; Rondo's filterrapport wordt een afgeleide snapshot.
- **Diffs tussen willekeurige snapshots** via de lidmaatschapsindex, ook buiten een ouder-kindrelatie.
- **Worker en opslag bij de klant** ("bring your own bucket", "bring your own worker").
- **OIDC-login** (Google, Microsoft, Keycloak, Authentik); zie open vragen.
- **Gehoste versie:** aanmelden, facturatie, row-level security, limieten, dedicated egress-IP's, SSO, export van het auditlog.

## Roadmap en open vragen

De bouw volgt zes mijlpalen, elk met acceptatiecriteria in het tabblad Bouwspecificatie:

1. **M0 Fundament:** workspaces (`workspace_id` overal), tokens, leden en inloggen (wachtwoord, setup-link), versleuteling, sleutels per workspace, auditlog, plus het repo-skelet: Docker Compose-quickstart, CI en contributor-bestanden.
2. **M1 Bron en catalogus:** PostgreSQL-adapter, bronsjablonen, semantische laag, doelen, SQL-validatie, `preview_query`.
3. **M2 Snapshots en MCP:** Parquet, manifest, lidmaatschapsindex, handtekening, rapport met verschil, MCP-server, open snapshotspec.
4. **M3 Grants, bewaring en verwijdering:** presigned URLs, SDK met hash- en handtekeningcontrole, opruimen, verwijderverzoeken met afgeleide snapshots.
5. **M4 Leveringen en goedkeuring:** Brevo en Resend, goedkeuringspagina achter de login als eerste inbox, meldingen via e-mail (SMTP of Resend-API), Slack en webhook, beleid per bestemming en doel.
6. **M5 Console:** de Next.js-beheeromgeving, met de bel en meldingsvoorkeuren per gebruiker.

**Eerste doel:** Fanalists maakt met Claude een doelgroep uit één klantdatabase, een mens keurt goed, Brevo ontvangt de lijst, en het auditlog laat de hele keten zien.

### Open vragen

**Nog open:**

- Fanalists: worden de Padhoc-views per klantdatabase aangemaakt via de bestaande migraties? Welke tabellen en kolommen komen in de eerste catalogus? Is Brevo definitief?
- Rondo-koppeling: haalt Rondo op via een grant, of pusht Padhoc naar Rondo's audiences-endpoint? (Voorkeur: grant, zodra Rondo bestaat.)
- Juridisch: mag de entry in de lidmaatschapsindex van iemand met een verwijderverzoek blijven staan op grond van de verantwoordingsplicht, en hoe lang?
- Minimum aantal rijen (k) waaronder rapporten geen voorbeelden en fijne verdelingen geven. Voorstel: 100.
- Tagline: "sealed audience snapshots" of "sealed snapshots"? Nu de sleutelkolom vrij is, dekt "audience" niet alles meer.
- Console: Next.js, of een Vite-SPA die door de API-container wordt meegeleverd zodat zelf hosten één container is?
- OIDC-login: in de open source-kern, of alleen in de gehoste versie als onderdeel van SSO? (SSO staat nu als extra van de gehoste versie.)
- Worden Shopify-segmentleden ook via Bulk Operations ondersteund, of alleen per pagina?
- Heft een Brevo-import een bestaande blokkade op? En worden contacten bij een import uit andere lijsten gehaald? (Verwachting: nee; testen.)
- Naam vastleggen. Op 27 oktober 2026 waren de domeinen padhoc.com, .io, .dev, .app en .tech vrij, net als `padhoc` op npm, PyPI en GitHub, en zoeken gaf geen treffers. Nog doen: domeinen registreren, npm en PyPI reserveren, de GitHub-organisatie `padhoc` aanmaken en EUIPO en TMview controleren.

**Besloten:**

- Naam: Padhoc (27 oktober 2026). De oude naam Sealpod viel af op smaak en omdat "SealPod" al een merk voor koffiecapsules is.
- Querytaal: SQL met structurele grenzen; een filtertaal later, voor bronnen zonder SQL.
- Goedkeuring: altijd in Padhoc, standaard verplicht.
- Hosting: direct verbinden met vaste egress-IP's; zelf hosten als alternatief; worker bij de klant later.
- Delta's en opgeslagen definities: na v1.
- Sleutelkolom: vrij per bron (e-mail, telefoon, ID).
- Lidmaatschapsindex: ja, HMAC per workspace, bewaard met het auditlog.
- Console-UI: Tailwind plus shadcn/ui.
- Open source vanaf de eerste commit; repo-skelet, compose-quickstart en contributor-bestanden horen bij M0.
- Standaard-bewaartermijn: 7 dagen, maximaal 30 in de gehoste versie.
- Licentie van de kern: AGPL-3.0, met Apache-2.0 voor spec en SDK.
- Opslag: gewone Postgres en een S3-API zijn de enige harde afhankelijkheden; elke Postgres-host werkt, zonder functies van een specifieke aanbieder.
- Inloggen: wachtwoord altijd, magic link als e-mail is ingesteld; geen externe auth-dienst.
- Meldingen: eigen inbox altijd aan; e-mail (SMTP of Resend-API), Slack en webhook optioneel.

