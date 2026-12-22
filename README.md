# IKHP Tävlingsportal – Render testmiljö

**Det här paketet är endast för test med påhittade uppgifter.** Det är inte en produktionslösning för föreningens personuppgifter.

## 1. Publicera på Render (enklaste vägen)
1. Skapa ett **privat** repository på GitHub och ladda upp filerna i den här ZIP-filen direkt till repositoryts rot.
2. Öppna [Render Dashboard](https://dashboard.render.com/) och välj **New → Blueprint**.
3. Koppla GitHub-repositoryt. Render läser `render.yaml` och föreslår en kostnadsfri Python Web Service.
4. Ange **IKHP_ADMIN_PASSWORD** (ett unikt starkt testlösenord) och **IKHP_CLUB_PASSWORD** (ett annat testlösenord) när Render frågar efter miljövariablerna. Spara inte lösenorden i GitHub.
5. Klicka på **Apply / Deploy**. Vänta på lyckad driftsättning.
6. Öppna HTTPS-adressen som Render visar (ofta `https://ikhp-tavlingsportal-test.onrender.com` om namnet är ledigt). Den exakta adressen bestäms av Render.
7. Testa kalendern, **Visa anmälda**, anmälan och administratörens **Historik och anmälningar**.

## 2. Vad är förifyllt?
Två tydligt märkta DEMO-tävlingar för 2027 och tre påhittade deltagare. Alla anmälningar visas offentligt med namn, klass och grenar. Testa gärna med namn som `Testperson Ett` och e-post som `test@example.invalid`.

## 3. Viktiga begränsningar
- **Ingen riktig e-post skickas** i testmiljön, även om SMTP-variabler finns. Bekräftelsen visas i appen.
- **Ingen extern anmälan skickas**. Knappen är inaktiv.
- SQLite-databasen ligger på Render-instansens tillfälliga filsystem. **Data kan försvinna vid omstart, ny driftsättning eller annan återställning**. De inbyggda DEMO-uppgifterna skapas då igen.
- Administratörshistorik kräver inloggning och API:et svarar 403 utan administratörssession.
- Testmiljön har grundläggande skydd men är **inte godkänd för verkliga personuppgifter eller skarp drift**. Produktionsdrift kräver bland annat säkerhetsgranskning, CSRF-strategi, bättre sessions- och lösenordshantering, beständig databas, backup och GDPR-rutiner.
- Det finns ingen import från EasyRecord, Track and Field, Webathletics eller Friidrottsanmälan.
- Bankgiro är en platshållare och efteranmälningsbetalningar ska inte göras i testmiljön.
- Render kan ändra tillgängliga planer och Blueprint-beteende. Kontrollera plan och eventuell kostnad i Render innan du godkänner.

## 4. Köra lokalt
Python 3.10 eller senare, inga extra paket.

Windows PowerShell:
```powershell
$env:IKHP_ADMIN_PASSWORD="eget-starkt-testlösenord"
$env:IKHP_CLUB_PASSWORD="eget-annat-testlösenord"
python server.py
```
macOS/Linux:
```bash
export IKHP_ADMIN_PASSWORD='eget-starkt-testlösenord'
export IKHP_CLUB_PASSWORD='eget-annat-testlösenord'
python3 server.py
```
Öppna http://localhost:8080.

## 5. Förväntat testflöde
1. Kalendern visar två demotävlingar.
2. Visa anmälda visar påhittade deltagare.
3. Gör en anmälan med födelseår 2012 till F15 eller P15 i Junespelen 2027 och med klubbens testlösenord.
4. Appen bekräftar mottagandet, men skickar inget mejl.
5. Logga in under Administration, öppna Historik, markera en anmälan som officiellt registrerad (endast som test).
6. Kontrollera att Historik inte finns i den publika menyn och att admin-API kräver inloggning.

## 6. Filer
- `server.py`: Pythonserver, SQLite, testdata, adminsessioner och API.
- `index.html`: responsivt användargränssnitt.
- `render.yaml`: Render Blueprint.
- `.gitignore`: hindrar oavsiktlig incheckning av lokal databas.

## Redigera manuellt registrerade tävlingar
Under Administration → Tävlingar och publicering, välj **Redigera tävling**. Ändra namn, datum, länk, publicering, klasser, grenar och avgifter. Lägg till eller ta bort klasser och grenar och välj **Spara ändringar**. Endast manuella tävlingar (inklusive demodata) kan ändras. Redan gjorda anmälningar ändras inte retroaktivt.

## Uppdatering v3 – anmälda i tabell
Knappen **Visa anmälda** visar nu en tabell med en rad per anmälan och kolumnerna **Namn**, **Klass** och **Grenar**. Alla grenar för en anmälan står i samma cell. Tabellen kan scrollas i sidled på smala skärmar.

## Uppdatering v4 – klassval
Vid anmälan visas samtliga klasser som finns upplagda för tävlingen, även om klassens ålder eller kategori avviker från deltagarens. Efter att födelseår och kön angetts väljs automatiskt närmaste klass i motsvarande kategori (om sådan finns), märkt "föreslagen". Användaren kan välja en annan klass i listan. Servern kontrollerar att klassen finns i tävlingen men tillämpar inte längre ålders- eller könsspärrar. Administratören behöver därför kontrollera arrangörens regler vid officiell vidareanmälan.


## Uppdatering v5 – klassregler
- Föreslagen klass är den närmaste tillåtna åldersklassen **lika med eller över** deltagarens tävlingsålder. En 12-åring får F13/P13 om 12-årsklass saknas. Om ingen högre tillåten klass finns väljs närmaste yngre klass.
- Klasser med åldersgräns **upp till och med 35** är öppna för deltagare i samma könskategori oavsett ålder.
- Klasser **över 35** kräver att deltagaren uppnått klassens ålder under tävlingsåret.
- **KS** (kvinnor) och **MS** (män) är alltid öppna för alla åldrar inom respektive kategori.
- Endast tillåtna klasser visas i rullistan. Servern gör samma kontroll vid registrering.
- Ålder beräknas som tävlingsår minus födelseår.


## Version 6 – korrigerade klassregler
- Upp till 35 års tävlingsålder: endast närmaste tillgängliga åldersklass som är minst lika hög som deltagarens ålder, och högst 35, plus KS/MS. Exempel: 20 år → M22 och MS om M22 finns.
- Över 35 år: endast klasser med klassålder högst deltagarens tävlingsålder samt KS/MS. Exempel: 42 år → M40, M35 och MS om dessa finns, men aldrig M45.
- Både webbgränssnitt och server validerar samma regler.


## Version 7 – öppna seniorklasser
- **MS** gäller endast pojkar/män (P), **KS** endast flickor/kvinnor (F).
- När MS eller KS anges i klassformuläret töms och låses fältet Klassålder. Klassen sparas med `age: null`.
- Servern kontrollerar könskategori och tom klassålder både när tävling skapas och redigeras.
- Vid anmälan är MS/KS tillgängliga oavsett deltagarens ålder, men bara för rätt könskategori.

## Version 8 – föreslagen åldersklass
- Under 35 år: närmaste tillåtna klass med klassålder minst lika med deltagarens ålder. Aldrig en yngre klass som förslag.
- Från och med 35 år: närmaste tillåtna klass med klassålder högst lika med deltagarens ålder. Aldrig en äldre klass som förslag.
- Om ingen tillåten åldersklass finns föreslås MS eller KS, om den klassen finns i tävlingen.
- Serverns åldersgräns har justerats så att 35-åringar omfattas av reglerna för 35 år och uppåt.

## Version 9 – rättad klassregel 23–34 år
- Under 23 år: närmaste erbjudna åldersklass som är minst deltagarens ålder, högst 22 år, samt MS/KS.
- Från 23 till och med 34 år: endast åldersklasser från 23 år till och med deltagarens egen ålder, samt MS/KS. En 34-åring kan välja M30, men inte M22 eller M35.
- Från 35 år: åldersklasser högst deltagarens egen ålder, samt MS/KS.
- Reglerna kontrolleras både i webbläsaren och på servern.

## Version 10 – klassval under 20 år
Deltagare under 20 år får välja samtliga erbjudna åldersklasser från sin tävlingsålder till och med 22 år, samt MS/KS för rätt kön. Närmaste klass uppåt är förvald. För 20 år och äldre behålls reglerna från version 9.

## Version 11 – klassval och administratörstabell
- Under 20 år visas samtliga erbjudna klasser från egen ålder till och med 22 år (inklusive närmaste klass ovanför egen ålder), samt MS/KS inom rätt kön. Den närmaste klassen uppåt är förvald. Reglerna från 20 år och uppåt är oförändrade.
- Historik och officiell anmälningsstatus visar nu en rad per anmälan i en horisontellt rullbar tabell med namn, födelseår, e-post, tävling, klass, grenar, total avgift, efteranmälningsavgift och två åtgärdsknappar på samma rad. Extern vidareanmälan är fortfarande avstängd i testmiljön.

## Version 12 – kompakt historiktabell
Administrationsvyn visar nu namn och födelseår i samma kolumn (`Namn, födelseår`), klass och grenar i samma kolumn samt `Anmälningsavgift` som totalbelopp med efteranmälningsavgiften inom parentes. Åtgärdsknapparna ligger kvar på samma rad. CSV-exportens detaljerade kolumner är oförändrade.


## Version 13 – Offentligt Övrigt
Fältet **Övrigt** är frivilligt i anmälan och visas i separat kolumn under **Visa anmälda**. Befintliga databaser migreras automatiskt. Texten HTML-escapas och anmälaren informeras om offentligheten.


## Version 14
- Automatisk extern anmälningsöverföring har tagits bort från gränssnitt och server. Endast manuell officiell bekräftelse finns kvar.
- Roster Athletics finns som importkälla i admin. Importen tar strukturerad JSON med `competitions` och kräver `country` = `SE`, `SWE`, `Sweden` eller `Sverige`, en HTTPS-länk på rosterathletics.com, datum och validerade klasser/grenar/avgifter. Poster med annat eller okänt land hoppas över.
- Importerade tävlingar publiceras inte automatiskt. Dubbletter med samma URL hoppas över.
- OBS: Detta är en manuell dataimport, inte en automatisk hämtning från Roster Athletics. API-avtal och dokumenterat läsgränssnitt behövs för automatisk synkronisering.


## Version 15 – Anmälan på egen hand
Administratören kan kryssa i **Anmälaren anmäler själv** per tävling, även för importerade tävlingar. Då leder knappen Anmäl till en särskild informationssida med länk till tävlingshemsidan och IKHP:s ersättningsblankett samt ersättningstaken 350 kr (ungdom/junior) och 280 kr (vuxen) per dag och tävling. Interna anmälningar blockeras också på serversidan för sådana tävlingar. Befintliga databaser migreras automatiskt.

## Version 16
Ordet **anmälningssystem** på informationssidan för egen anmälan länkar till tävlingens angivna hemsida. Kalenderns introduktionstext är uppdaterad enligt önskemål.

## Version 18 – EasyRecord (API v0.6.0)

**Detta är fortsatt en testmiljö. Använd inte riktiga personuppgifter.**
EasyRecord-integrationen använder endast autentisering (POST) och kalenderläsning (GET).
Ingen anmälan, startlista, resultat eller personuppgift överförs till EasyRecord.

### Uppdatera befintlig Render-tjänst

1. Ta backup av befintlig SQLite-databas (IKHP_DB, normalt portal.sqlite3) innan du driftsätter. Använd SQLite:s backupfunktion och kontrollera att kopian går att läsa.
2. Ersätt appfilerna med ZIP-innehållet i samma privata GitHub-repository och driftsätt samma tjänst i Render. Skapa inte en ny tjänst om du vill fortsätta använda befintlig databas. Behåll IKHP_ADMIN_PASSWORD, IKHP_CLUB_PASSWORD och eventuell IKHP_DB.
3. I Render Dashboard → din Web Service → Environment, lägg till:
   - EASYRECORD_USERNAME: användarnamn med API-behörighet.
   - EASYRECORD_PASSWORD: motsvarande lösenord.
   - EASYRECORD_DAILY_SYNC: 1 (standard) för daglig hämtning, 0 för endast manuell.
   - Alternativt EASYRECORD_TOKEN om EasyRecord utfärdar en direkt Bearer-token. Den har företräde. Hantera utgång/rotation enligt leverantörens instruktioner.
   Lägg aldrig lösenord/token i Git, README, klientkod eller loggar. Basadressen är fast https://easyrecord.se/api/; omdirigeringar följs inte.
4. Kontrollera att tjänsten startar. Logga in i Administration och klicka på **Testa API-anslutning**. Ett lyckat test autentiserar och läser dagens kalender (noll tävlingar är ett giltigt svar).
5. Välj datumintervall (högst 366 dagar) och klicka på **Hämta / uppdatera tävlingar**. Granska status och importerade tävlingar. Sök på namn, ort eller källa.
6. Bekräfta att tävlingen verkligen genomförs i Sverige med hjälp av tävlingsort, arena och arrangörens hemsida. Kryssa i att tävlingsplatsen ligger i Sverige. Granska klasser, grenar, avgifter och välj intern eller egen anmälan. Publicera först därefter.

Databasen migreras med nya kolumner och index, utan att radera gamla uppgifter. Publiceringsval, egen anmälan, interna anmälningar och historik behålls vid normal synkronisering. Vid ändrad ort/arena eller om en tävling inte längre finns i det synkade intervallet avpubliceras den för säkerhets skull och kräver ny kontroll. En tävling som inte längre finns raderas aldrig.
**Render Free har ett tillfälligt filsystem.** Uppdateringen bevarar databasen om filen finns kvar; den kan inte rädda en databas som Render raderar vid omstart/driftsättning. Använd en beständig databasfil på permanent disk med lämplig plan och backup om uppgifterna ska finnas kvar. Detta paket byter inte databasplattform.

### Hur hämtningen fungerar

- /user/authenticate: användarnamn/lösenord, därefter JWT Bearer. OpenAPI-filen beskriver inte svarets struktur. Adaptern stöder JSON-sträng eller fälten token, accessToken, access_token eller jwt. Om detta inte stämmer måste mappningen ändras efter riktigt anslutningstest. Vid 401 rapporteras fel; ny synk autentiserar på nytt.
- /calendar/listCompetitions med fromDate och toDate: alla publicerade tävlingar i intervallet.
- /calendar/{competitionCode}/getCompetition: program, alla klasser och erbjudna grenar samt avgiftsrader. Anrop görs för svenska arrangörers tävlingar när programmeAvailable är true.
- Nya kandidater sparas opublicerade. Organisatörens countryShort=SWE är ett första filter, **inte ett bevis på svensk tävlingsplats**. API:et saknar landkod för själva tävlingsplatsen. Därför krävs manuell bekräftelse; svenska tävlingar med utländsk arrangör behöver läggas in manuellt i denna version. Bekräftelsen skyddar inte mot en felaktig bedömning av administratören.
- EasyRecords tävlingskod är stabil unik nyckel. Dubbletter mot manuella eller andra importerade tävlingar med exakt samma länk eller namn+startdatum hoppas över (ingen automatisk sammanslagning av olika koder).
- Saknat program eller misslyckad programtolkning visas som varning. Intern anmälan är inte tillåten då. Välj egen anmälan om lämpligt. Mixklasser och stafetter visas i administrationen men kan inte anmälas individuellt i denna version. Befintliga IKHP-regler för klassval bevaras; för importerade åldersintervall används maxåldern om ändlig, annars minåldern, och KS/MS är fortsatt öppna inom sitt kön. Kontrollera tävlingens särskilda klassregler manuellt.
- Avgift: sista avgiftsrad där validFrom är null eller har passerat används, enligt specifikationen. amountStandard gäller klubbanslutna. Efteranmälans tillägg räknas mot senaste tillämpliga ordinarie avgift. Saknade belopp är aldrig 0 kr. Fulltecknade grenar och stafetter blockeras. Belopp och tidsgränser beräknas serverbaserat vid anmälan; om priset ändrats efter formuläret öppnades måste användaren ladda om. Befintliga anmälningars belopp ändras inte vid synk. Programdata och kapacitet är en ögonblicksbild, inte en reservation i EasyRecord. En manuell synk kan behövas före anmälan. API:et anger ingen valuta eller tidszon; v18 antar SEK och Europe/Stockholm för svenska tävlingar. Verifiera med EasyRecord.
- Daglig synk sker i bakgrundstråd första gången tjänsten är igång under ett nytt svenskt kalenderdygn, med 365 dagar framåt. Senaste dygnsförsök lagras i SQLite. Vid fel kan administratören köra manuellt. Ingen garanti att en sovande kostnadsfri Render-tjänst körs varje dygn; en ständigt aktiv tjänst eller separat scheduler krävs för garanterad körning. Manuell synk går i bakgrunden och har ett gemensamt synklås med den dagliga. Kalenderanrop görs med minst 150 ms mellan anrop; HTTP 429 får ett nytt försök efter 11 sekunder. Delvisa fel redovisas, gamla anmälningar påverkas inte.
- Tävlingshemsidan hämtas från urlHomepage, annars urlEntry. Egen anmälan länkar till denna adress enligt tidigare önskemål.

### Test och kvarstående verifiering

Kör lokalt: python -m unittest -v test_easyrecord.py (inga nätverksanrop till EasyRecord).
Tester använder en separat tillfällig SQLite-databas, simulerade kalender- och programsvar, mockat autentiseringssvar och lokala HTTP-anrop. De kontrollerar import/dubbletter, svensk platsgranskning, bevarade adminval, avgiftsövergångar, saknat program, migrering, administrationens åtkomstkontroll, serverberäknad avgift, Övrigt och blockering av egen anmälan respektive borttagen extern inskickning.

Med riktiga behörigheter återstår att kontrollera:
- autentiseringssvarets exakta format, JWT-livslängd, eventuell refresh, kontots kalenderbehörighet;
- verkliga kalendersvar, avgiftsrader, klassnamn, tidszon, valuta, eventuella null-fält och ovanliga tävlingsprogram;
- att alla relevanta svenska arrangörer täcks och en provtävling kan jämföras mot officiella uppgifter;
- faktisk Render-driftsättning, webbläsarflöden, åtkomstkontroll och beständig databas;
- leverantörens användningsvillkor för automatisk hämtning och återpublicering.

Kända avgränsningar: Ingen automatisk extern inskickning eller e-post i testmiljön. Roster Athletics behåller JSON-importen från tidigare version; Fristart är inte anslutet. Historiska README-noteringar beskriver äldre versioner, inte nuvarande extern vidareanmälan.

## Version 19 – Gemensamma inställningar

Under Administration → Inställningar finns redigerbara belopp per dag och tävling (ungdomar/juniorer och seniorer), länk till ersättningsblankett, bankgiro och gemensamt anmälningslösenord.
Standardvärdena för ersättning är 350 respektive 280 kr. Bankgiro använder tidigare miljövariabel IKHP_BANKGIRO om den finns, annars tomt. Ersättningslänken är IKHP:s befintliga blankett. Inställningar sparas i befintliga SQLite-tabellen settings, med separata nycklar; anmälningslösenordet sparas saltat och hashat (inte i klartext) och visas aldrig i API-svar. Nytt lösenord har minst 8 tecken. Tomma lösenordsfält behåller det gamla lösenordet. IKHP_CLUB_PASSWORD i Render är fortfarande initialt lösenord för en ny databas; en ändring i administrationen gäller den befintliga databasen och ändrar inte miljövariabeln. Administratörslösenord och externa API-hemligheter stannar i miljövariabler.
Ersättningsbeloppen styr informationstexterna för egen och intern anmälan samt den förberedda e-postbekräftelsen. Ingen automatisk utbetalning eller förändring av sparade anmälningsavgifter sker. Faktiska tävlingsavgifter hämtas och beräknas som tidigare; eventuell ersättning bedöms enligt klubbens regelverk. E-post är fortsatt avstängd i testmiljön.
Kvinnor och KS respektive Män och MS behandlas som samma öppna seniorkategori vid import, klassförslag och validering. Originalnamnen bevaras i tävlingsprogram och anmälningar så att historik och erbjudna grenar inte skrivs om. Äldre tävlingsprogram behöver inte importeras om för att den nya klassvalideringen ska gälla.
Alla åtta automatiska tester i test_easyrecord.py har körts med simulerade API-svar och tillfällig SQLite. Nytt: senioralias, spärr mot obehöriga inställningsändringar, validering, beständighet och byte av lösenord. Ingen verklig Render- eller EasyRecord-driftsättning har genomförts.
Ta backup av databasfilen före deployment. Om Render raderar en temporär databas kan ändrade inställningar och lösenord gå förlorade.

## Version 20 – Sortering och permanent uteslutning av tävlingar

Administrationslistan sorteras med kommande tävlingar i stigande datumordning (idag först), följt av tidigare tävlingar med senaste först. Tävlingar samma dag sorteras efter namn.
Varje tävling har knappen **Ta bort från listan**. Efter bekräftelse avpubliceras tävlingen och döljs i administrationslistan och den publika kalendern. Det går inte längre att anmäla sig via portalen eller återpublicera den genom det vanliga API:et. Tidigare anmälningar behålls i administrativ historik.
Uteslutningen lagras permanent i SQLite-kolumnen excluded_at. Kolumnen läggs till automatiskt i befintliga databaser. EasyRecord-synk hoppar över den uteslutna tävlingens stabila kod även om namn/datum ändras; Roster-import hoppar över tidigare utesluten tävlingslänk. Vid import används även exakt namn och datum (skiftlägesokänsligt enligt SQLite COLLATE NOCASE) för att undvika återkomst från en annan källa. Om leverantören byter identifierare och samtidigt ändrar namn/datum kan en tävling inte alltid kännas igen. En medvetet nyskapad manuell tävling är en ny post. Ingen återställningsknapp finns. Inga gamla anmälningar raderas.
Spärrarna måste ligga kvar i databasen; ta backup före driftsättning. En raderad/tillfällig SQLite-databas gör att spärrarna går förlorade.
Nio automatiska tester godkända: bland annat faktisk sortering via admin-API, borttagning med rätt behörighet, uteslutning efter omstart och förnyad simulerad EasyRecord- och Roster-import samt bevarad anmälningshistorik. Inte driftsatt/testad med riktiga EasyRecord-behörigheter eller i Render.

## Version 21 – Intern anmälningsdeadline

Kalenderkortet visar tre tidpunkter för internt hanterade tävlingar. **Sista anmälan via IKHP** visas först och tydligt markerad i en egen ruta med datum, klockslag och status. Ordinarie anmälningsstopp och arrangörens sista anmälningsdag visas under rutan.

Den interna tidpunkten är exakt 24 timmar före ordinarie anmälningsstopp, beräknat i UTC och visat i Europe/Stockholm (även vid sommar-/vintertid). EasyRecord använder lastOrdinaryEntry med exakt klockslag; manuella och Roster-tävlingar som bara har datum använder 23:59:59 svensk tid enligt den tidigare datumtolkningen. Om ordinarie tidpunkt inte finns är intern anmälan inte tillgänglig. Tävlingar som redan är inställda på egen anmälan behåller det anmälningssättet och får ingen tillämplig intern deadline i kalendern.

Servern kontrollerar gränsen vid varje intern anmälan (även direkt före databasinsättning) och nekar från och med den exakta tidpunkten. Ingen schemalagd bakgrundskörning krävs för detta. Webbläsaren använder serverns tid som referens och uppdaterar status även när kalendern eller anmälningsformuläret är öppet. Om användaren försöker anmäla sig efter stängning visas en särskild informationssida med länk till arrangörens anmälningssystem (EasyRecord urlEntry i första hand, tävlingshemsidan som reserv), samt information om eventuell efteranmälningsavgift till föreningens bankgiro från Administration → Inställningar. Om bankgiro eller tävlingslänk saknas visas instruktion att kontakta IKHP/administratören, inte en påhittad uppgift. Om även arrangörens angivna slutdatum har passerat uppmanas deltagaren att kontakta arrangören. Anmälningar på egen hand skapar ingen intern anmälan automatiskt.

Tidigare anmälningar och inställningar ändras inte. Ingen automatisk extern inskickning. Testpaketet har 10 godkända automatiska tester, bland annat exakt gräns före/vid/efter cutoff via lokalt HTTP-API, manuella datum, sommartidsövergång, saknat ordinarie stopp samt länkval. Python och JavaScript har syntaxkontrollerats. Ingen verklig Render-driftsättning, webbläsar-E2E eller EasyRecord-anslutning med riktiga behörigheter har utförts.

## Version 22 – Track & Field och WebAthletics (HTML-import, testversion)

Versionen utgår från v21 och innehåller hela koden. Befintliga SQLite-tabeller, anmälningar,
inställningar, uteslutningar, EasyRecord och Roster-importen bevaras. En ny tabell
webcalendar_overrides och ett unikt index läggs till automatiskt. Ingen extern inskickning eller e-post i testversionen.

### Aktivera på Render

1. Ta backup av den befintliga SQLite-filen. Behåll samma IKHP_DB-sökväg och miljövariabler.
   Gratis Render har temporärt filsystem och kan förlora databasen vid omstart/driftsättning.
2. Ersätt projektfilerna med innehållet i ZIP-filen; använd samma Render Web Service.
3. Kontrollera med respektive leverantör att automatiserad hämtning och återpublicering tillåts.
   HTML-importerna är medvetet avstängda från början. Sätt **TRACK_HTML_SYNC=1** och/eller
   **WEBATHLETICS_HTML_SYNC=1** i Render Environment efter godkänd kontroll.
   Ingen inloggning behövs för de offentliga sidorna. HTTP GET endast, fast tillåtna värdar,
   inga omdirigeringar eller anrop till registrerings-/deltagarlistor; robots.txt kontrolleras,
   minst en sekund mellan anrop (längre om robots.txt anger det), timeout och svarsstorleksgräns.
   Om robots.txt inte kan kontrolleras (utom HTTP 404) eller blockerar sidan avbryts läsningen.
4. Logga in i Administration → Track & Field och WebAthletics. Kör respektive hämtning manuellt
   första gången och kontrollera loggen. Daglig hämtning sker första gången servern är aktiv
   ett nytt svenskt kalenderdygn, även om manuell hämtning körts. Render Free kan sova;
   för garanterad daglig synk krävs en alltid aktiv tjänst. Varje källa har separat synklås.
5. Granska tävlingens svenska plats, program, avgift, deadline och länk före publicering.
   Vid saknade uppgifter öppna **Komplettera program och avgifter**.
   Programmet kan ändras som JSON med samma klass-/grenstruktur som Roster.
   För befintliga grenar finns en knapp för gemensamma avgifter; ändra individuella rader vid behov.
   Lägg till klasser/grenar manuellt för WebAthletics enligt arrangörsinbjudan.
   Okänd ordinarie avgift = null; okänd efteranmälningsavgift = null (inte 0).
   Intern anmälan till gren med okänd ordinarie avgift blockeras. Om alla avgifter eller
   ordinarie deadline saknas är intern anmälan otillgänglig. Alternativt välj egen anmälan.
   Final deadline är okänd om den inte uttryckligen kompletteras; 24-timmarsregeln använder
   ordinarie datum/klockslag. Datum utan klockslag antas 23:59:59 svensk tid – kontrollera!
   Inga efteranmälningsavgifter gissas. Spara tidigare avgifter/anmälningar oförändrade.
   Manuellt kompletterat program och avgifter bevaras vid ny synk om källans grenprogram
   är oförändrat. Ändrat Track & Field-program kräver ny granskning och publicering.
   Om källan har ordinarie deadline har den företräde vid nästa synkronisering.
   Saknat ordinarie och slutdatum kan fyllas manuellt.

### Vad som faktiskt kan läsas

- Track & Field: kalenderlänk med comp-ID och datum → offentlig CompInfo-sida.
  Parsern använder svensk/engelsk rubrik, landskod SWE, namn, datum, ort, arena,
  arrangör, ordinarie deadline och program per klass/dag. M/K mappas till MS/KS.
  P/F/M/K + ålder mappas till motsvarande kategori. Okända klasser och ovanliga
  grenrader måste granskas. Samma gren samma klass/dag slås ihop (exempel: höjdpooler);
  samma gren på olika dagar får dag i namnet. Detaljer om pooler, redskapsvikt och
  olika varianter kräver manuell granskning. Max 150 detaljsidor per körning.
  Källsida med verifierad struktur: https://trackandfield.se/CompInfo?comp=751
  (Scandic Indoor Games).
- WebAthletics: läser den offentliga kalenderns kommande tävlingar med datum, ort,
  länk till inbjudan och offentlig anmälningssida om de finns, samt angiven deadline.
  Kandidatfilter: lista över kända svenska tävlingsorter; kompletterbara via
  WEBATHLETICS_SWEDISH_CITIES (kommaseparerade orter). Listan är inte heltäckande,
  okända orter hoppas över och alla kandidater kräver manuell platsbekräftelse.
  Källa: https://webathletics.se/. Fullständigt program per klass har **inte**
  kunnat verifieras från en separat offentlig programsida. Den här versionen
  importerar därför kalendern men inte WebAthletics grenar/klasser automatiskt.
  Administratören kompletterar från inbjudan. Personuppgifter,
  deltagarlistor och anmälningsformulär hämtas aldrig.
- Båda: avgifter läses inte automatiskt i v22 då tillförlitligt standardformat
  saknas. Komplettera från officiell inbjudan. Nya poster opublicerade; svensk
  tävlingsplats måste godkännas. Dubbletter kontrolleras med stabilt käll-ID,
  namn+datum (SQLite NOCASE), och där det går samma länk. WebAthletics utan
  registreringslänk får ett preliminärt ID; när länken blir tillgänglig byts
  ID på samma post om namn/datum matchar. Ändrade identifierare och samtidigt
  ändrade namn/datum kan fortfarande ge dubbletter. Uteslutna poster återkommer
  inte när identifierare eller namn/datum matchar. Om en post inte längre listas
  avpubliceras den inte automatiskt i HTML-importen, eftersom listan kan vara
  ofullständig; kontrollera inställda tävlingar i administrationen.

### Teststatus

Kör `python -m unittest -v test_easyrecord.py test_webcalendar.py`. Testerna kör
simulerad HTML/API-data, tillfällig SQLite och lokal HTTP-server. HTML-fixturerna
är konstruerade utifrån offentligt indexerade tävlingssidor, **inte** sparade
råa svar från live-webbplatserna. Före skarp drift måste riktiga HTML-svar,
eventuell JavaScript-rendering, servervillkor, robots.txt, URL-struktur,
datum/klassformat, specialgrenar och avgifter jämföras mot faktiska tävlingar.
Ingen live-synk eller Render-driftsättning har utförts i denna session.

## Version 23 – Felsökning av verkliga webbkalendrar

Ersätter v22. Alla tidigare SQLite-tabeller och anmälningar behålls.
V23 innehåller tre förbättringar baserade på faktisk visuell/DOM-inspektion
av de offentliga webbplatserna den 19 december 2026.

* Track & Field visar kommande tävlingar i HTML-kort (upcoming-banner),
  med datum som 08–10 Jan eller Tuesday 22 December och engelsk rubrik
  "Upcoming competitons". V22 sökte bara datum som YY-MM-DD och missade
  därför kalenderkorten. V23 förstår korten, svenska/engelska månader,
  dagens tävlingskort, årsskiften och gamla tabellrader. Detaljsidan
  kontrolleras för svensk landskod innan import.
* WebAthletics är en Angular-app som först visar navigeringen, därefter
  hämtar och renderar kalendern med JavaScript. V23 försöker först läsa
  HTML; vid saknad kalenderrubrik används Chromium för den publika sidan.
  Kontroll av robots.txt, HTTPS och begränsning till tillåtna värdar görs
  fortfarande. Ingen deltagarlista eller anmälningssida hämtas.
  Offentliga tävlings-ID:n läses från länkar i kalenderkorten; program/avgifter
  behöver fortsatt kompletteras. Klockslag som saknas antas 23:59:59.
* Roster Athletics: v22 hade ENDAST en reservimport med JSON; tom ruta
  gav "Unexpected end of JSON input". Den ger nu tydlig svensk uppmaning
  att välja en komplett JSON-fil eller använda nya webbimportknappen.
  En ny experimentell Chromium-import använder det publika landfiltret
  Sweden och tävlingskorten på senaste resultatsidan; föregående sidor
  måste kontrolleras manuellt om alla 15 kort är kommande. Endast kort
  med Sweden, relevanta datum och ej inställda tävlingar väljs.
  Öppnar tävlingsinfo samt Events, inte Registration, Participants,
  Search eller startlistor. Klass och gren mappas bl.a. Senior → MS/KS,
  U18 → P/F17, U20 → P/F19, 13 years → P/F13, veteransiffror när
  formatet stöds. Multiple, mix, stafetter och ej öppna grenar ska
  kompletteras/granskas manuellt. Pris i Events-tabellen visas som
  källpris, inte som verifierad avgift (0 kr betyder inte nödvändigtvis
  gratis: arrangören kan fakturera klubben). Alla avgifter behöver
  bekräftas manuellt. Importerade poster sparas med källan "Roster
  Athletics (webb)" för att skilja dem från tidigare JSON-import med
  annan datamodell. Namn+datum, källa+ID och URL jämförs för dubbletter.
  Kräver bekräftelse av svensk plats före publicering som övriga webbposter.
  Roster kan ändra filterresultat, sidstruktur eller använda nätverksanrop
  som säkerhetsreglerna inte tillåter; ingen behörighets- eller botspärr kringgås.

### Render – viktigt vid uppgradering av redan skapad tjänst

Filerna requirements.txt och webcalendar_browser.py måste följa med.
I Settings → Build & Deploy → Build Command, kontrollera att följande
kommando används (befintlig Render-tjänst behöver inte automatiskt ta
över ändringar ur render.yaml):

    pip install -r requirements.txt && PLAYWRIGHT_BROWSERS_PATH=0 python -m playwright install chromium --only-shell && python -m compileall -q server.py easyrecord.py webcalendar.py webcalendar_browser.py

Start Command: python server.py (som tidigare).
I Environment:

    TRACK_HTML_SYNC=1
    WEBATHLETICS_HTML_SYNC=1
    ROSTER_HTML_SYNC=1
    WEB_JS_RENDER=1
    PLAYWRIGHT_BROWSERS_PATH=0

Aktivera bara källor vars villkor tillåter automatisk hämtning.
Chromium kräver extra RAM, systembibliotek och lagring: Render Free
kan behöva en större instans eller anpassad Docker-runtime om Chromium
inte går att starta. WEB_JS_RENDER=0 stänger av Chromium utan att
påverka Track & Fields vanliga HTML-import eller EasyRecord.
Render-miljöns Chromium-installation och live-synk är ännu inte testade.
Använd i så fall JSON-reservimporten för Roster och komplettera manuellt.

Efter deployment, tryck på respektive Hämta-knapp under Administration.
Status visar hur många kandidater som hittats, HTTP-status, robots.txt-fel,
timeout, Chromium-fel eller problem att tolka enskilt tävlings-ID.
Om problemet kvarstår, kopiera hela det nya statusmeddelandet.
Inga uppgifter eller hemligheter skickas med status. Vid HTTP 403/429
eller blockerad robots.txt ska leverantören kontaktas; importen kringgår
inte blockeringen. Avvakta inte enligt ett antaget "lyckat" resultat när
loggen visar noll kandidater.

### Tester

Kör python -m unittest -v test_easyrecord.py test_webcalendar.py test_v23.py.
19 lokala tester: tidigare API/SQLite-behörighets- och migrationsregressioner,
HTML-fixturer efter observerad Track & Field-kortstruktur, årsskifte,
WebAthletics renderade kort, Roster land/datum-/avgiftsvalidering och
diagnostik. Offentliga sidor har inspekterats i webbläsare; den faktiska
serverbaserade Playwright-importen och Render-byggmiljön har inte körts
mot leverantörerna. Testerna är inte bevis på att en tjänst tillåter eller
är åtkomlig för Render. Python och JavaScript syntaxkontrollerade.

## Version 24 – rullande importperiod och källa i administrationen

- Alla automatiska tävlingsimporter (EasyRecord, Track & Field, WebAthletics och Roster Athletics webb) samt Roster JSON-import begränsas till tävlingar med startdatum från dagens datum i svensk tid (Europe/Stockholm) till motsvarande datum tre kalendermånader senare, båda inklusive. Om slutmånaden saknar motsvarande dag används månadens sista dag. Exempel: 19 december 2026–19 mars 2027, eller 31 januari–30 april.
- EasyRecords manuella och dagliga synkronisering använder samma fasta intervall. Den manuella importen har inga fria datumfält; servern tillämpar gränsen oavsett klientparametrar. Den aktuella perioden visas i administrationsdelen.
- Tidigare sparade tävlingar utanför perioden hämtas inte på nytt och raderas inte. Historik, anmälningar, borttagna tävlingars spärrar och manuellt skapade tävlingar bevaras. En tävling som flyttas in i perioden kan uppdateras normalt.
- Varje tävling i administrationslistan visar källsystem; där finns även ett källfilter. Roster Athletics via JSON skiljs från webbimporten. Manuella tävlingar och demodata märks också.
- Ingen ny databasstruktur, miljövariabel eller Render-bygginställning krävs jämfört med v23. Befintlig beständig databas ska återanvändas. Ingen extern inskickning av anmälningar.
- Testa lokalt: `python -m unittest -q test_easyrecord.py test_webcalendar.py test_v23.py test_v24.py`. Testerna använder simulerade API-svar, HTML, lokala HTTP-anrop och tillfälliga databaser. Verifiering mot riktiga leverantörer och den publicerade Render-instansen återstår.

Version 24:s tremånadersgräns ersätter äldre beskrivningar av importintervallet i denna README.

## Version 25 – Roster Athletics: direkt datumfiltrering och feldiagnostik

Version 24:s Roster-import öppnade landets hela historiska söklista och
förutsatte att minst ett kort syntes inom 20 sekunder. Detta kunde ge samma
fel vid långsam laddning, noll sökresultat eller blockerade anrop.

- Sverige och det aktuella tremånadersintervallet anges nu redan i den
  publika kalenderns URL-filter. Fältnamnen `fromDate`, `toDate` och
  `countryCode` har verifierats genom den publika söksidans egna datumkontroller.
  Både landet och de två datumen kontrolleras i den renderade sidan.
- Importen väntar upp till 60 sekunder per laddningssteg på att
  Chromium och sidans JavaScript ska visa resultat. Rosters uttryckliga
  meddelande "No competitions match your search criteria" räknas som
  noll träffar, inte som timeout.
- Om en sökning innehåller flera sidor delas perioden upp i mindre
  intervall i stället för att bara läsa den senaste resultatsidan.
  Högst 24 delsökningar och 60 tävlingar per synk; om gränsen nås markeras
  resultatet som ofullständigt. Tävlingar identifieras och dubblettkontrolleras
  som tidigare. En tillfälligt saknad grenlista skriver inte över tidigare
  uppgifter om en redan sparad Roster-tävling.
- Diagnostiken skiljer på navigation, filter, sökresultat och detaljsida.
  Vid fel redovisas tillgänglig HTTP-status, nätverksfel, JavaScript-fel och
  blockerade metoder/resurstyper. Ingen autentisering, inga anmälningsanrop,
  inga POST-anrop mot Roster. Robots.txt och leverantörens åtkomstbegränsningar
  respekteras. Vid HTTP 403/429 avbryts hämtningen utan kringgående.

### Uppdatera Render

Ersätt v24 med v25, behåll befintlig databas och tidigare miljövariabler.
Ingen ändring av Build Command behövs om den redan överensstämmer med
render.yaml. ROSTER_HTML_SYNC=1, WEB_JS_RENDER=1 och
PLAYWRIGHT_BROWSERS_PATH=0 krävs när importen är tillåten.

Efter deployment, tryck på Hämta Roster Athletics i administrationen.
Laddningen kan ta längre tid än tidigare. Om hämtningen misslyckas,
kopiera hela nya statusmeddelandet samt relevanta Roster-rader från
Render Logs. Loggarna behövs för att fastställa den faktiska orsaken
i Render. Om leverantören inte tillåter automatisk hämtning, använd
den manuella JSON-importen eller be leverantören om en officiell export/API.

### Test

`python -m unittest -q test_easyrecord.py test_webcalendar.py test_v23.py test_v24.py test_v25.py`

34 ordinarie tester godkända, inklusive simulerade listor, datumfilter,
uppdelning, bevarande av uppgifter, bekräftat tomma resultat och diagnostik.
En extra testklass med tre lokala Chromium-fixturer hoppades över eftersom
körmiljön saknade fungerande Chromium-binär. Rosters publika sida, datumfilter
och tomma resultat verifierades separat i en interaktiv webbläsare den
20 december 2026. Den serverbaserade Playwright-importen på Render är inte
verifierad. Version 25 är en riktad ändring baserad på de observerade
sökfälten och den rapporterade feltypen, inte ett intyg att liveimporten
nu garanterat fungerar.

## Version 26 – Roster: tävlingar försvann trots lyckad synk

Den 20 december 2026 verifierades den exakta tremånaderssökningen
20 december 2026–20 mars 2027 på den publika Roster-sidan. Den visade
Vikt 1, Vikt 2, MAIK Indoor och Vikt 3. Vid återgång till listan visades
först "No competitions match your search criteria", men resultatet
fylldes på strax därpå. En kontroll av Vikt 1 visade dessutom en publik
About-sida med tävlings-ID och arrangör, men ingen Events-flik.

Båda observerade beteendena kunde göra att v25 inte importerade tävlingar.
Version 26:
- Om den initiala listan är tom väntar importen ytterligare upp till 15
  sekunder på tävlingskort innan noll träffar accepteras. Samtidiga
  dataanrops- eller JavaScript-fel gör ett tomt resultat osäkert och
  rapporteras som fel, inte lyckad synk.
- Tävlings-ID, länk, startdatum, ort och tillgängliga grunduppgifter
  läses från About-sidan även när Events-fliken saknas. Ingen avgift,
  gren eller sista anmälningsdag hittas på. Ny tävling sparas som
  opublicerat förslag med meddelande om manuell komplettering.
  Om Events finns hämtas grenprogrammet som tidigare.
- Befintliga Roster-poster med tidigare inlästa eller kompletterade
  uppgifter skrivs inte över av ett tomt grenprogram.
- Status redovisar lästa kort, svenska kandidater, detalj-ID, saknade
  program och orsaker till överhoppade poster (dubblett, tidigare
  borttagen, befintlig post utan nytt program, utanför period).
- Tremånadersgräns, svensk platsgranskning och dubblettkontroll kvarstår.
  Ingen extern anmälan skickas. Inga nya Render-inställningar krävs.

Testkommando:
`python -m unittest -q test_easyrecord.py test_webcalendar.py test_v23.py test_v24.py test_v25.py test_v26.py`

39 ordinarie tester godkända. Regressionstester simulerar fördröjt
sökresultat, genuint tom lista, misslyckat dataanrop, detaljsida utan
Events, tillgängligt grenprogram samt sparning i tillfällig SQLite-databas.
Den extra Chromium-fixturklassen är fortfarande överhoppad när
Chromium-binär saknas. Den faktiska Render-importen är ännu inte
verifierad; den publika sidans beteende verifierades separat i webbläsare.
Efter installation: välj Hämta Roster Athletics. Nya poster visas i
administrationen, inte den offentliga kalendern förrän de granskats
och publicerats. Om problemet kvarstår, kopiera hela statusmeddelandet.

## Version 27 – särskild Roster-diagnostik

Efter v26 rapporterades "blockerad POST xhr (metod eller resurstyp)"
och "blockerad GET script (extern värd)" följt av nätverksfel.
Detta kommer från portalens egen avsiktliga spärr. Det är inte bevis
för att Roster nekar åtkomst. Den exakta POST-destinationen saknades
i v26-loggen. En publikt åtkomlig söksida kan använda POST för en
läsoperation, men metoden ensam säger inte om operationen ändrar data.

Version 27 är en diagnostikversion: inga POST-anrop öppnas ännu.
Vid blockerad POST visas nu den publika destinationens värd och
statiska sökväg (identifierare maskeras). För extern skriptresurs
visas bara värdnamnet. Query, fragment, credentials, headers, cookies
och request body redovisas inte. POST-destinationerna prioriteras
i status, även om andra diagnostikmeddelanden fyllt listan.
Robots.txt och tidigare skydd är oförändrade.

Installera som vanligt, klicka Hämta Roster Athletics, skicka hela
det nya statusmeddelandet eller bara raden "Blockerade POST-destinationer".
Först när läsoperationen är verifierad kan den tillåtas specifikt
utan att möjliggöra externa anmälningar eller andra skrivoperationer.

Alternativ utan ny deployment: öppna den publika Roster-kalendern
i Chrome/Edge som utloggad, tryck F12, välj Network (Nätverk) och
Fetch/XHR, ladda om kalendern och kontrollera POST-anropet som
laddar tävlingar. Skicka endast Request URL fram till eventuellt ?
och Request Method; skicka inte cookies, headers, autentiseringsuppgifter
eller HAR-filer. Om endpointen är generisk kan operationens dokumenterade
namn behövas också. Roster-support kan bekräfta att den är skrivskyddad.

Inga nya miljövariabler, databasändringar eller externa anmälningsanrop.
Test: python -m unittest -q test_easyrecord.py test_webcalendar.py test_v23.py test_v24.py test_v25.py test_v26.py test_v27.py
43 ordinarie tester godkända; extra lokala Chromium-fixturer hoppades
över eftersom Chromium-binären saknas. Ingen liveimport på Render
är verifierad. Diagnostikversionen är avsedd att identifiera
det blockerade anropet, inte att påstå att importen är löst.

## Version 28 – tillåt exakt Roster-sökning

Version 27:s Render-logg identifierade två blockerade POST-destinationer:

- https://api.meets.rosterathletics.com/api/public/meeting/search/v2
- https://api.meets.rosterathletics.com/api/auth/session-restore

Den första är anropet som den publika tävlingssidan gör för sin
sökning. Version 28 tillåter endast POST till exakt den första URL:en,
utan extra sökväg eller query, från den publika tävlingslistan på
meets.rosterathletics.com. Endast XHR/fetch med begränsad nyttolast,
utan Authorization-header, godtas. Den befintliga, utloggade
Chromium-sidan gör anropet; portalen gissar inte API-payload eller
skickar klubbens registreringar.

Playwright vidarebefordrar anropet en gång med max_redirects=0 och
max_retries=0. Svaret lämnas tillbaka utan ändring. Omdirigering,
HTTP 403/429 och nätverksfel respekteras; ingen spärr hos leverantören
kringgås. Sessionsåterställning, Googles externa inloggningsskript
och alla övriga POST-anrop förblir blockerade. Inga privata API:er
eller åtkomstuppgifter används. Aktivera bara importen när leverantörens
villkor tillåter denna användning. Inget officiellt avtal för en
publik kalender-API har verifierats.

Sökstatus skiljer den faktiska sökningens HTTP-svar från den
avsiktligt blockerade sessionsåterställningen. En utebliven
tävlingslista bekräftas inte som noll träffar om sök-POST saknar
lyckat HTTP-svar. Efter en synk visas antal lyckade sök-POST och
antal lästa/nya/uppdaterade/överhoppade tävlingar.

Vid uppgradering från v27: behåll Render Build Command, miljövariabler
och databas. ROSTER_HTML_SYNC=1, WEB_JS_RENDER=1 och
PLAYWRIGHT_BROWSERS_PATH=0 används som tidigare. Tremånadersgräns,
svensk plats, dubblettkontroll, manuell granskning, och förbud mot
extern anmälningsinskickning kvarstår.

Test:
python -m unittest -q test_easyrecord.py test_webcalendar.py test_v23.py test_v24.py test_v25.py test_v26.py test_v27.py test_v28.py

52 ordinarie tester godkända, inklusive exakt sök-URL, vägrad
sessionsåterställning, främmande ursprung, autentisering, omdirigeringar,
HTTP-fel och korrekt hantering av tom lista. En separat lokal Chromium-
testklass hoppades över eftersom Chromium-binär saknades i testmiljön.
Liveanrop och hela synkflödet på Render återstår att verifiera.
Om ett nytt fel uppstår, skicka hela statusmeddelandet; särskilt
HTTP-status för publik sök-POST och eventuell ny blockerad destination.
