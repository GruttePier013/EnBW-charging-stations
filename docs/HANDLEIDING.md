# Handleiding: EnBW Laadpalen in Home Assistant

Zie in Home Assistant **welke laadpunten nu vrij zijn**, bij EnBW zelf én bij alle andere laadnetwerken op
de laadstationkaart van EnBW. Deze handleiding gaat stap voor stap van installatie tot een kaart met
markers en een melding zodra er plek komt. Reken op 10 tot 15 minuten.

> [!IMPORTANT]
> **Onofficiële integratie.** De integratie gebruikt dezelfde API als de openbare laadstationkaart van EnBW,
> met de sleutel die je eigen browser van die pagina krijgt. EnBW publiceert voor die API geen
> ontwikkelaarsvoorwaarden of licentie. Gebruik hem alleen voor jezelf, niet commercieel, en op eigen
> risico. Lees de [disclaimer](#disclaimer-en-gebruik-van-de-enbw-gegevens) voordat je installeert.

> [!TIP]
> **Verse gegevens als je ze nodig hebt, geen verversing elke minuut, dag en nacht.** Standaard ververst
> de integratie niets (*Nooit*). Hij vraagt EnBW alleen om gegevens op het moment dat ze gebruikt worden:
>
> - 📍 **Als je bij een laadpaal in de buurt komt:** een persoon komt de zone binnen (één verversing bij
>   binnenkomst, daarna met het interval dat je kiest zolang er iemand is, tot de tijd die je instelt),
>   eventueel **alleen als iemand dichterbij komt**.
> - 🗓️ **Op een schema per laadpaal**, bijvoorbeeld elke 30 minuten tussen 06:00 en 09:00.
> - 👆 **Op verzoek:** de knop *Vernieuwen*, of de actie `refresh` vanuit je eigen automatisering.
>
> Je ziet ook **sinds wanneer** een laadpunt zijn status heeft (de eigen tijd van EnBW), wie de laadpaal
> **beheert**, en krijgt een melding onder *Reparaties* als EnBW een laadpaal laat vallen of de API
> verhuist. Wie waar is blijft in je eigen Home Assistant: personen zijn opt-in en gaan nooit naar EnBW
> (zie [Privacy en veiligheid](#privacy-en-veiligheid)). Zie [Verversen in de zone](#7-verversen-in-de-zone).

## Wat kan het?

- 🔌 **Vrije laadpunten per laadpaal**, met de status van elk laadpunt, het vermogen, de connectoren en de openingstijden.
- 🌍 **Elke laadpaal op de kaart van EnBW, van welke exploitant ook.** Niet alleen EnBW-palen: de kaart toont
  ook de palen van veel andere netwerken (zie [Welke laadpalen werken er?](#welke-laadpalen-werken-er)).
- 🗺️ **Beschikbaarheidsmarkers op de kaart van Home Assistant:** twee vinkjes, één vinkje, rood kruis of vraagteken,
  zodat je in één oogopslag ziet waar plek is (zie [Markers op de kaart](#markers-op-de-kaart-zie-in-een-oogopslag-waar-plek-is)).
- 🔍 **Zoeken op de kaart** op plaats of adres (typefouten in een straatnaam worden gecorrigeerd), of toevoegen met het stationsnummer.
- 📍 **Slim verversen:** alleen als een gevolgde persoon in de zone van de laadpaal is, eventueel alleen bij naderen,
  per bezoek met een tijdslimiet. Het standaardschema is *Nooit*.
- 🚶 **Companion-app bewust:** lopen, hardlopen en fietsen tellen niet als "onderweg".
- 🔔 **Gebeurtenissen** als een handmatige verversing laat zien dat een laadpunt vrij is geworden, en als een persoon een zone binnenkomt.
- 🏢 **Wie beheert hem:** de exploitant van elke laadpaal, als diagnose-sensor en op de kaartmarker.
- 🕒 **Sinds wanneer:** elk laadpunt toont sinds wanneer het zijn huidige status heeft (`status_changed_at`, het tijdstip dat EnBW zelf opgeeft).
- 🛡️ **Zuinig voor de API:** elke aanroep wordt gespreid, met back-off per laadpaal, een globale pauze bij herhaalde fouten en volledig respect voor HTTP 429.
- 🩺 **Reparaties, log en diagnostiek:** een laadpaal die EnBW niet meer kent, een verhuisde of gewijzigde EnBW-API,
  gepauzeerde laadpalen en begrenzing staan onder *Reparaties* en in het log; de diagnostiek bevat het ruwe
  API-antwoord, met afgeschermde sleutel.

## Markers op de kaart: zie in een oogopslag waar plek is

Elke laadpaal krijgt een kaartsensor met `latitude` en `longitude`, en een plaatje dat meeverandert met de
beschikbaarheid. Zet de sensoren op een **Kaart-kaart** en je ziet voor je vertrekt welke laadpalen plek hebben:

| <img src="../custom_components/enbw_charging_stations/static/station_available_2.png" width="96" alt="Twee vinkjes"> | <img src="../custom_components/enbw_charging_stations/static/station_available.png" width="96" alt="Eén vinkje"> | <img src="../custom_components/enbw_charging_stations/static/station_unavailable.png" width="96" alt="Rood kruis"> | <img src="../custom_components/enbw_charging_stations/static/station_unknown.png" width="96" alt="Vraagteken"> |
|:---:|:---:|:---:|:---:|
| **2 of meer** laadpunten vrij | **1** laadpunt vrij | **Vol** (niets vrij) of gesloten | **Onbekend:** geen gegevens, of ouder dan 1 dag |

- De marker verandert bij elke verversing. Zijn de gegevens ouder dan 1 dag, dan wordt het een grijs vraagteken,
  zodat een oud "vrij" je niet misleidt.
- De plaatjes zijn kleine bestanden die bij de integratie horen en door je eigen Home Assistant worden geleverd:
  er wordt niets van internet geladen.
- De status van dezelfde sensor is leesbare tekst, zoals `2/10 available`, met attributen (`open`,
  `opening_hours`, `next_opening`, `next_closing`, …) die je in kaarten en templates kunt gebruiken.
- Liever het gewone icoon? Zet *Gebruik het beschikbaarheidsplaatje op de HA-kaart* uit onder
  *Configureren → Instellingen*.

Een Kaart-kaart met twee laadpalen en een persoon (de entiteit-id's beginnen met de naam die je de laadpaal gaf):

```yaml
type: map
entities:
  - entity: sensor.enbw_chargepoint_voorbeeldlaan_14_location
  - entity: sensor.enbw_chargepoint_stationsplein_3_location
  - entity: person.alice
```

---

**Inhoud**

1. [Welke laadpalen werken er?](#welke-laadpalen-werken-er)
2. [Wat je nodig hebt](#1-wat-je-nodig-hebt)
3. [Hoe het werkt](#2-hoe-het-werkt)
4. [Installeren](#3-installeren)
5. [API-sleutel en standaardwaarden](#4-api-sleutel-en-standaardwaarden)
6. [Laadpalen toevoegen](#5-laadpalen-toevoegen)
7. [Entiteiten per laadpaal](#6-entiteiten-per-laadpaal)
8. [Verversen in de zone](#7-verversen-in-de-zone)
9. [Activiteit van de Companion-app](#8-activiteit-van-de-companion-app)
10. [Actie en gebeurtenissen](#9-actie-en-gebeurtenissen)
11. [Foutbeveiliging](#10-foutbeveiliging)
12. [Problemen oplossen](#11-problemen-oplossen)
13. [Veelgestelde vragen](#veelgestelde-vragen)
14. [Privacy en veiligheid](#privacy-en-veiligheid)
15. [Disclaimer en gebruik van de EnBW-gegevens](#disclaimer-en-gebruik-van-de-enbw-gegevens)

---

## Welke laadpalen werken er?

**Elke laadpaal die de laadstationkaart van EnBW toont, van welke exploitant ook.** Naast de eigen palen toont
de kaart die van roamingpartners (volgens EnBW honderden andere exploitanten in 17 Europese landen). Je kunt
ze allemaal toevoegen: zoek op plaats of adres, of voer het stationsnummer in.

- **De live status hangt af van de exploitant.** De integratie toont wat EnBW van de exploitant ontvangt. Een
  laadpaal of laadpunt zonder live status staat als *Onbekend*.
- **Zie wie hem beheert.** De sensor *Exploitant* toont de naam van de exploitant als EnBW die meestuurt, anders de
  exploitantcode uit de EVSE-id's van de laadpunten (bijvoorbeeld `DE*ENB`).
- **Drukke gebieden.** Antwoordt EnBW op een zoekopdracht met gegroepeerde items in plaats van laadpalen, dan worden
  die opgesplitst door kleinere delen van het gebied te doorzoeken (een beperkt aantal extra verzoeken), zodat er geen
  laadpaal ontbreekt.
- **Adres zoeken is Nederlands.** Dat gebruikt de Nederlandse PDOK-dienst. Voor laadpalen elders gebruik je
  *Laadpaal toevoegen via stationsnummer* (de locatiecode).
- **Begrippen:** een *laadpaal* is een locatie (één apparaat in Home Assistant); een *laadpunt* is één
  aansluitpunt bij die laadpaal.

## 1. Wat je nodig hebt

- Home Assistant **2026.2 of nieuwer**.
- Een **EnBW API-sleutel** (stap 4).
- Voor automatisch verversen: een of meer **personen** met een locatie, meestal via de Companion-app op de telefoon.

## 2. Hoe het werkt

Je rijdt naar een laadpaal en hij is vol. De app van EnBW kan het vooraf zeggen, maar dan moet je hem openen.
Deze integratie zet de beschikbaarheid in Home Assistant, op een dashboard of de kaart, met een melding zodra
er plek is, en ververst automatisch alleen als **iemand onderweg of in de buurt is**.

Om de API niet onnodig te belasten, staat de **vernieuwingsfrequentie standaard op *Nooit***. Er wordt alleen ververst als:

- je op **Vernieuwen** drukt of de actie `enbw_charging_stations.refresh` gebruikt;
- een vast **schema** loopt dat je zelf kiest;
- een gevolgde **persoon in de zone** van een laadpaal is (stap 7).

## 3. Installeren

**Via HACS:**

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=GruttePier013&repository=EnBW-charging-stations&category=integration)

1. HACS → ⋮ → *Aangepaste repositories* → `https://github.com/GruttePier013/EnBW-charging-stations`, type *Integratie*.
2. Zoek **EnBW Laadpalen** → *Downloaden* → herstart Home Assistant.
3. Instellingen → Apparaten & diensten → *Integratie toevoegen* → **EnBW Laadpalen**.

**Handmatig:** download `enbw_charging_stations.zip` bij de
[nieuwste release](https://github.com/GruttePier013/EnBW-charging-stations/releases/latest), pak hem uit in
`config/custom_components/enbw_charging_stations/` en herstart Home Assistant. Bij elke release staat ook
`enbw_charging_stations.zip.sha256`; controleer de download met `sha256sum -c enbw_charging_stations.zip.sha256`.

Het icoon en logo van de integratie zijn zichtbaar vanaf Home Assistant 2026.3; op 2026.2 werkt de rest gewoon.

## 4. API-sleutel en standaardwaarden

1. **API-sleutel** (eenmalig, geldt voor alle laadpalen). EnBW biedt geen publieke registratie, dus je
   gebruikt de sleutel die de eigen laadstationkaart in je browser meestuurt:
   1. Open de [laadstationkaart van EnBW](https://www.enbw.com/elektromobilitaet/unterwegs-laden#ladestations-finder)
      en open de ontwikkelaarstools van je browser (F12) op het tabblad *Netwerk* (*Network*).
   2. Klik op de kaart een laadpaal aan en zoek het verzoek naar `/emobility-public-api/api/v1/chargestations`.
   3. Kopieer de waarde van de verzoekheader `Ocp-Apim-Subscription-Key` naar Home Assistant.

   Houd de sleutel voor jezelf en plaats hem niet in issues (de diagnostiek schermt hem af). Wordt de
   sleutel later geweigerd, dan vraagt Home Assistant vanzelf om opnieuw te verifiëren. Lees eerst de
   [disclaimer](#disclaimer-en-gebruik-van-de-enbw-gegevens).
2. **Standaardwaarden** voor nieuwe laadpalen: vernieuwingsfrequentie, zone radius, vernieuwen in
   zone, en de bijbehorende frequentie en maximale duur. Je kunt ze later aanpassen onder
   *Configureren → Instellingen*.

## 5. Laadpalen toevoegen

1. **Zoeken op de kaart:** typ een plaatsnaam of adres en druk op Enter; de pin springt erheen.
   Kleine typefouten in een straatnaam (bijvoorbeeld *Voorbeeldlan* in plaats van *Voorbeeldlaan*)
   worden automatisch gecorrigeerd. Verplaats de pin en stel de zoekradius in (50–5000 m).
   Of kies *Laadpaal toevoegen via stationsnummer*.
2. **Resultaten:** vink de gewenste laadpalen aan. Elke laadpaal wordt een eigen apparaat. Per
   laadpaal zie je twee regels:
   ```
   Hoofdlaan 1, Amsterdam
   2/10 beschikbaar, ⚡17kW vermogen, 📍1234567, 140m van huis
   ```
   (vrije/totaal laadpunten, hoogste vermogen, locatiecode en afstand vanaf je thuislocatie)
3. **Per laadpaal:** een naam, en optioneel de **connectortypen** en het **minimale vermogen** dat meetelt.

**Later beheren** gaat via *Configureren*:

| Menu | Wat |
|---|---|
| Laadpalen zoeken in een zone op de kaart | meer laadpalen toevoegen |
| Laadpaal toevoegen via stationsnummer | direct op nummer |
| Laadpaal bewerken | naam, connectoren, vermogen; ook de **pin op de kaart verschuiven** (*EnBW-positie herstellen* zet hem terug) |
| Laadpalen verwijderen | kan ook via *Apparaat verwijderen* |
| Instellingen | personen, standaardwaarden, kaartmarker, foutbeveiliging, API-sleutel |

## 6. Entiteiten per laadpaal

Alle entiteit-id's beginnen met `enbw_chargepoint_<laadpaal>_`, bijvoorbeeld
`sensor.enbw_chargepoint_voorbeeldlaan_14_location`. Nieuwe laadpalen krijgen een naam zonder postcode en
land ("Voorbeeldlaan 14, Voorbeeldstad"); eerder toegevoegde laadpalen houden hun naam en id's. De namen volgen de taal van Home Assistant;
de id's zijn altijd Engels.

| Entiteit (id-suffix) | Inhoud |
|---|---|
| **Laadpaal op kaart** (`location`) | straat en huisnummer, status `2/4 available`, de [kaartmarker](#markers-op-de-kaart-zie-in-een-oogopslag-waar-plek-is); attributen `open`, `opening_hours`, `next_opening`, `next_closing`, `operator`, `operator_id` |
| **Laadpunt 1 - 17kW**, … (`point_1`, …) | per laadpunt: *Bezet*, *Vrij* of *Onbekend*; attribuut `status_changed_at` is het tijdstip dat EnBW opgeeft voor de huidige status (stuurt EnBW dat niet mee, dan het moment dat een verversing de verandering zag; tot dan leeg) |
| **Laadpunt gewijzigd** (`event`) | gebeurtenis-entiteit (typen *vrijgekomen* en *bezet*), zie stap 9; niet beschikbaar zolang niemand in de zone is, tenzij een vernieuwingsfrequentie is ingesteld |
| **Laatste statuswijziging** (`last_status_change`) | tijdstempel van de nieuwste statuswijziging van een laadpunt bij deze laadpaal (tijd van EnBW) |
| **Zone-activiteit** (`zone`), **Zone radius** (`zone_radius`) | gebeurtenis-entiteit (alleen met gekozen personen): iemand komt de zone in of gaat eruit, een verversbezoek begint of eindigt (zie stap 9); en hoe groot de zone is |
| **Vernieuwen** (`refresh`), **Vernieuwingsfrequentie** (`refresh_schedule`) | handmatig verversen, en een vast schema |
| **Vernieuwen in zone**, **Vernieuwen bij naderen**, **Vernieuwingsfrequentie in zone**, **Vernieuwen in zone stoppen na** | zie stap 7 |
| **Alle laadpalen vernieuwen** | één knop voor alle laadpalen tegelijk |

**Diagnose** (verborgen onder *Diagnose* op het apparaat): exploitant (naam, of de exploitantcode van de EVSE-id's), maximaal vermogen, gepauzeerd en
bijgewerkt. Standaard uitgeschakeld: connectortypen, opeenvolgende fouten, afstand (meters vanaf je
thuislocatie), opgehaalde laadpunten en locatiecode. De afstand tot de dichtstbijzijnde persoon is
geen entiteit meer, maar zit in de diagnostiek.

**Standaard uitgeschakeld, want ze herhalen wat de kaartsensor en de laadpunten al zeggen:**
*Beschikbare laadpunten* (`points_available`, aantal vrij, voor grafieken), *Beschikbaarheid
(visueel)* (`availability_visual`, één icoon per laadpunt) en *Beschikbaar* (`availability`, aan als
minstens één laadpunt vrij is). Zet ze aan onder *Instellingen → Apparaten en diensten → EnBW Laadpalen
→ Entiteiten* als je ze wilt (laadpalen die al waren ingesteld houden wat ze hadden).

**Schema's voor de vernieuwingsfrequentie:** *Nooit* (standaard), *Dagelijks (06:00)*, *Ieder uur*,
*Elke 30 min (06–09 uur)*, *Elke 30 min (16–19 uur)*, *Elke 15 min*, *Elke 5 min*,
*Elke 5 min (06–09 en 16–19 uur)*.

## 7. Verversen in de zone

Verversen gaat per **bezoek**, zodat de API niet onnodig wordt aangeroepen:

1. **Afwezig:** er wordt niets ververst.
2. **Binnenkomst:** één verversing, daarna elke X minuten (*Bij binnenkomst (1x)*, 2, 5, 10 of 15 min; standaard 5).
3. **Alleen bij naderen** (standaard aan): alleen verversen als iemand minstens 25 m dichterbij is gekomen.
4. **Stoppen na** 10, 30, 60, 120 min of *Onbeperkt* (standaard 30 min), ook als je er nog bent.
5. **Een nieuw bezoek** begint pas als de zone minstens de *afkoeltijd* leeg was (standaard 15 min).
   Meerdere personen delen één bezoek.

*Vernieuwen in zone* is de hoofdschakelaar: uit betekent geen verversing door aanwezigheid.

**Personen zijn opt-in.** Alleen de personen die je kiest onder *Configureren → Instellingen* (*Gevolgde
personen*) worden gevolgd. Kies je niemand, dan is er geen verversen in de zone en geen entiteit *Zone-activiteit*.

## 8. Activiteit van de Companion-app

Heeft de telefoon van een gevolgde persoon in de Companion-app de sensor *Detected activity*
aan staan, dan gebruikt de integratie die automatisch:

- **Lopen** (`walking`), **hardlopen** (`running`) en **fietsen** (`on_bicycle`) tellen niet mee voor
  de zone. Alle andere activiteiten tellen wel, ook `still`: een net geparkeerde auto meldt vaak
  `still`. Zonder die sensor (of als hij `unavailable` is) werkt de zone alleen op locatie.
- De activiteit op het moment dat iemand de zone in komt, staat in het attribuut `activity` van de
  zonegebeurtenis (stap 9).

## 9. Actie en gebeurtenissen

**Actie** `enbw_charging_stations.refresh` ververst direct. Zonder doel (`data: {}`) alle laadpalen;
met een doel (apparaten, entiteiten of gebied, te kiezen in de UI) alleen de gekozen laadpalen.

**Gebeurtenissen** `enbw_charging_stations_charge_point_available` en
`enbw_charging_stations_charge_point_occupied` gaan af bij **elke verversing** (automatisch, zone,
handmatig of actie) die laat zien dat een laadpunt vrij of bezet is geworden sinds de vorige. De eerste
verversing na het laden geeft niets. Een wijziging wordt herkend aan de status, of aan het eigen
wijzigingstijdstip van EnBW als de status gelijk lijkt (hij is tussendoor veranderd en teruggegaan).
Van of naar *onbekend* en *buiten werking* komt alleen *vrijgekomen*. Gegevens: `station_id`,
`station_name`, `charge_point`, `number`, `evse`, `power_kw`, `connectors`, `available`, `total`,
`changed_at` (tijd van de wijziging volgens EnBW, indien meegestuurd), `previous_status`.

De evententiteit (*Laadpunt gewijzigd*) toont beide gebeurtenissen. Hij is **niet beschikbaar** zolang
niemand in de zone is, want dan worden alleen bij een handmatige verversing gegevens opgehaald; met een
vernieuwingsfrequentie blijft hij beschikbaar. De gebeurtenissen zelf gaan altijd af: gebruik die als
trigger in automatiseringen.

Melding op je telefoon:

```yaml
triggers:
  - trigger: event
    event_type: enbw_charging_stations_charge_point_available
actions:
  - action: notify.mobile_app_telefoon
    data:
      message: "{{ trigger.event.data.charge_point }} is vrij bij {{ trigger.event.data.station_name }}"
```

### Zonegebeurtenissen

Wie er bij een laadpaal is, staat niet in de status van een sensor (dan bouw je een locatiegeschiedenis op
in de database), maar in de gebeurtenis-entiteit **Zone-activiteit** (`event.enbw_chargepoint_<laadpaal>_zone`).
Typen:

| Type | Wanneer |
|---|---|
| `person_entered` | een gevolgde persoon komt binnen de straal (lopend of fietsend telt niet, zie stap 8) |
| `person_left` | een gevolgde persoon gaat buiten de straal |
| `visit_started` | een verversbezoek begint (alleen met *Vernieuwen in zone* aan) |
| `visit_ended` | het bezoek eindigt: de zone bleef leeg gedurende de afkoeltijd, of *Vernieuwen in zone* ging uit |

Attributen: `person` (naam), `entity_id`, `distance_m` (afgerond), `activity` en `in_zone` (hoeveel
personen er nu in de zone zijn). De recorder bewaart alleen het tijdstip en het type; de attributen worden
nooit opgeslagen. Gebruik ze dus vanuit de trigger:

```yaml
triggers:
  - trigger: state
    entity_id: event.enbw_chargepoint_voorbeeldlaan_14_zone
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'person_entered' }}"
actions:
  - action: notify.mobile_app_telefoon
    data:
      message: >
        {{ trigger.to_state.attributes.person }} is bij de laadpaal
        ({{ trigger.to_state.attributes.distance_m }} m)
```

## 10. Foutbeveiliging

- **Per laadpaal:** na een fout wacht de integratie steeds langer (tot 15 min). Na X fouten achter
  elkaar (standaard 5) wordt de laadpaal gepauzeerd, met de melding *Laadpaal gepauzeerd* onder *Reparaties*.
  Een gepauzeerde laadpaal wordt elke 60 minuten automatisch opnieuw geprobeerd en hervat bij succes.
- **Hele API:** na X fouten achter elkaar (standaard 10), of X mislukte aanroepen binnen de laatste 2·X,
  pauzeren alle automatische aanroepen tijdelijk (*EnBW-API tijdelijk gepauzeerd*), steeds iets langer
  als het opnieuw gebeurt.
- **Begrenzing (HTTP 429):** helemaal geen aanroepen, ook geen handmatige, tot de `Retry-After` van
  EnBW voorbij is (seconden of een datum; 5 minuten als die ontbreekt, hooguit 30 minuten). Melding
  *Begrenzing door EnBW*.
- **Spreiding:** elke API-aanroep, automatisch of handmatig, wacht tot er minstens N seconden
  (standaard 3 s) sinds de vorige zijn verstreken. *Alles vernieuwen* en het vernieuwen na een herstart
  vormen een wachtrij, geen piek.
- **Eén aanroep per laadpaal:** vragen een schema, het binnenkomen van de zone en de knop tegelijk om
  dezelfde laadpaal, dan delen ze één aanroep.
- De knop *Vernieuwen* en de actie `enbw_charging_stations.refresh` omzeilen de pauze en back-off van
  een laadpaal en de API-pauze na fouten (om te controleren of het weer werkt), en hervatten bij succes.
  De spreiding en een begrenzing door EnBW omzeilen ze niet.

Alles is instelbaar onder *Configureren → Instellingen*. Houd de spreiding en het schema bescheiden: de API
is van EnBW (zie de [disclaimer](#disclaimer-en-gebruik-van-de-enbw-gegevens)).

## 11. Problemen oplossen

| Probleem | Oplossing |
|---|---|
| Opnieuw verifiëren gevraagd | De API-sleutel is verlopen of gewijzigd. Haal de actuele sleutel op uit de laadstationkaart van EnBW in je browser (zie [stap 4](#4-api-sleutel-en-standaardwaarden)). |
| Er wordt niets ververst | Standaard staat het schema op *Nooit*. Staat *Vernieuwen in zone* aan, is er een persoon gekozen onder *Instellingen*, en heeft die persoon een locatie? |
| Verversen stopt terwijl je er nog bent | *Vernieuwen in zone stoppen na* is bereikt (standaard 30 min). Kies een langere tijd of *Onbeperkt*. |
| Een laadpaal of laadpunt is *Onbekend* | EnBW heeft er geen live status van (de exploitant deelt hem misschien niet), of de gegevens zijn ouder dan 1 dag. Druk op *Vernieuwen*. |
| Status lijkt niet te kloppen | Download de diagnostiek en vergelijk met het ruwe EnBW-antwoord. |
| ⚫ of grijs vraagteken | De laatste update is ouder dan 1 dag. Druk op *Vernieuwen* of kies een schema. |
| Geen markers op de kaart | Zet de `…_location`-sensor van de laadpaal op een **Kaart-kaart**, en controleer dat *Gebruik het beschikbaarheidsplaatje op de HA-kaart* aan staat. |
| *Laadpaal niet meer bekend bij EnBW* | EnBW gaf de laadpaal een nieuw nummer of heeft hem verwijderd. Verwijder de laadpaal onder *Configureren* en voeg hem opnieuw toe via zoeken (de entiteit-id's volgen de naam die je geeft). |
| *EnBW-API gewijzigd of verhuisd* | Werk de integratie bij in HACS. Is er nog geen update, open dan een issue en voeg de diagnostiek toe. |
| Laadpaal gepauzeerd | Zie *Reparaties*. Hij wordt elk uur opnieuw geprobeerd; druk op *Vernieuwen* om nu te proberen. |

**Reparaties bij "niet gevonden":** antwoordt EnBW voor één laadpaal *niet gevonden* (HTTP 404) terwijl de rest van de API werkt,
dan staat er *Laadpaal niet meer bekend bij EnBW*. Antwoordt EnBW zowel voor de laadpalen als voor het zoeken in een gebied
*niet gevonden*, dan staat er één melding *EnBW-API gewijzigd of verhuisd* en geen melding per laadpaal. Beide komen ook één keer
als waarschuwing in het log. Welke van de twee het is, bepaalt één extra zoekopdracht rond de laadpaal, die alle laadpalen een
paar minuten delen. Mislukt die controle zelf, dan geldt het als een gewone fout (*Laadpaal gepauzeerd* na de foutgrens).

**Diagnostiek:** *Apparaten & diensten → EnBW Laadpalen → ⋮ → Diagnostiek downloaden*. Bevat de
configuratie, de API-gezondheid, de stand van het zonebezoek en het ruwe EnBW-antwoord per laadpaal.
Omdat diagnostiek vaak in openbare issues belandt, zijn de API-sleutel, de gekozen personen en alle
coördinaten afgeschermd; personen in de zone heten daarin `person_1`, `person_2`, …

**Debug-logging:**

```yaml
logger:
  logs:
    custom_components.enbw_charging_stations: debug
```

**Onbekende statussen:** statussen die op een defect duiden (zoals `OUT_OF_SERVICE`, `INOPERATIVE`,
`FAULTED`) tellen als *buiten werking*; `UNKNOWN` telt als onbekend. Een status die de integratie helemaal
niet kent telt als bezet (nooit als vrij), wordt één keer als waarschuwing gelogd en staat onder
`unrecognized_statuses` in de diagnostiek. Meld zo'n status graag als issue.

## Veelgestelde vragen

**Is dit de officiële EnBW-integratie?**
Nee, zie de [disclaimer](#disclaimer-en-gebruik-van-de-enbw-gegevens).

**Toont het alleen laadpalen van EnBW zelf?**
Nee. Het toont elke laadpaal op de kaart van EnBW, ook die van andere exploitanten. Zie
[Welke laadpalen werken er?](#welke-laadpalen-werken-er).

**Is de EnBW-API gratis te gebruiken?**
Je betaalt er niet voor, maar er is geen publieke registratie, documentatie of licentie, dus nergens staat dat
het mag. Zie het als een gunst die EnBW kan intrekken: gebruik hem alleen voor jezelf en houd de belasting laag.
Meer in de [disclaimer](#disclaimer-en-gebruik-van-de-enbw-gegevens).

**Waarom staat het standaardschema op "Nooit"?**
De API is niet gedocumenteerd. Alleen aanroepen als het ertoe doet (knop, aanwezigheid, je eigen automatisering) houdt de belasting laag.

**Werkt het buiten Nederland?**
Ja, elke laadpaal op de kaart van EnBW kan worden toegevoegd. Het zoeken op adres gebruikt de Nederlandse
PDOK-dienst, maar *Laadpaal toevoegen via stationsnummer* werkt voor elke laadpaal.

**Waar gaan mijn gegevens naartoe?**
Alleen naar EnBW (status van de laadpalen, met je sleutel) en, als je op adres zoekt, naar de Nederlandse PDOK-dienst.
Geen telemetrie. Zie [Privacy en veiligheid](#privacy-en-veiligheid).

**Blijft een vrij laadpunt vrij?**
Nee. De status is een momentopname en er wordt niets gereserveerd. Reken er niet op voor iets waar de tijd telt.

## Privacy en veiligheid

- **Geen telemetrie.** De integratie neemt alleen contact op met twee diensten: EnBW (`api.emp.emob-enbw.com`) voor de
  laadpaalgegevens, en de Nederlandse PDOK Locatieserver (`api.pdok.nl`) om een plaatsnaam of adres om te zetten in coördinaten.
- **Wat EnBW ontvangt:** de stationsnummers die je hebt toegevoegd en, terwijl je zoekt, het gebied rond de pin op de
  zoekkaart (standaard je thuislocatie in Home Assistant, tenzij je de pin verplaatst), samen met je API-sleutel. De posities
  van je gevolgde personen worden nooit verstuurd; zones en afstanden worden binnen Home Assistant berekend.
- **Wat PDOK ontvangt:** de tekst die je in het adres zoeken typt, alleen terwijl je zoekt.
- **De API-sleutel** staat in de configuratie van de integratie (en kan dus in back-ups van Home Assistant staan) en gaat
  alleen naar EnBW. De integratie schrijft hem niet naar het log en de diagnostiek schermt hem af.
- **Personen zijn opt-in:** alleen de personen die je kiest worden gevolgd; niemand gekozen = niemand gevolgd.
- **Personen en coördinaten** blijven binnen Home Assistant. De diagnostiek schermt alle coördinaten af, toont personen
  als `person_1`, `person_2`, … en laadpalen als `station_1`, `station_2`, …, en verbergt wat een laadpaal aanwijst:
  naam, adres, station- en EVSE-id's en de afstand tot thuis. Het debug-log noemt geen personen.
- **Geen locatiegeschiedenis in de database.** Wie er bij een laadpaal is, staat alleen in de attributen van de
  zonegebeurtenis, die de recorder niet opslaat, en in geen enkele bus-gebeurtenis.
- **Logs of diagnostiek delen?** Controleer ze eerst en plaats nooit je sleutel.
- **Beveiligingsproblemen:** meld ze liever privé, zie [SECURITY.md](../SECURITY.md).

## Disclaimer en gebruik van de EnBW-gegevens

**Niet gelieerd.** Dit is een onofficiële integratie van de community. Ze is niet gelieerd aan, goedgekeurd door
of ondersteund door EnBW of een exploitant wiens laadpalen je ziet. *EnBW* en het logo zijn van hun eigenaren
en worden hier alleen gebruikt om te zeggen waar de gegevens vandaan komen.

**Waar de gegevens vandaan komen.** De integratie roept de API aan achter de openbare laadstationkaart van EnBW
(`api.emp.emob-enbw.com`). De auteur levert of verspreidt geen API-sleutel: je gebruikt de sleutel die de
kaart naar je eigen browser stuurt.

**Geen toestemming gevonden.** Bij controle (december 2026) bood EnBW voor deze API geen openbaar
ontwikkelaarsportaal, documentatie, registratie, gebruiksvoorwaarden of open licentie. Wat EnBW wél publiceert,
wijst de andere kant op:

- de gebruiksvoorwaarden van de EnBW-website geven geen garantie voor de juistheid, volledigheid of actualiteit van
  de informatie, en EnBW mag die zonder bericht wijzigen;
- de gebruiksvoorwaarden van de EnBW mobility+-app zeggen, voor zover ze te vinden waren, dat de daar getoonde
  locatiegegevens van laadstations van EnBW zijn en niet commercieel gebruikt mogen worden.

De gegevens zijn dus technisch gratis bereikbaar, maar dat is geen licentie. Wil je gegevens met een duidelijke
licentie, kijk dan naar officiële open-databronnen; dat kan deze integratie niet bieden.

**Wat dat voor jou betekent**

- Gebruik het alleen **persoonlijk en niet commercieel**. Verkoop, publiceer of verspreid de gegevens niet
  (bijvoorbeeld op een openbaar scherm of in een product).
- Jij bent verantwoordelijk voor hoe je het gebruikt en voor de sleutel die je gebruikt. Of EnBW het toestaat, is
  tussen jou en EnBW. Deel je sleutel niet en plaats hem niet in issues.
- EnBW kan de API of de sleutel op elk moment wijzigen, blokkeren of intrekken, zonder bericht. De integratie kan
  dan stoppen met werken en moet misschien worden aangepast of verwijderd.
- Houd de belasting laag. De standaardwaarden (schema *Nooit*, spreiding, back-off, respect voor HTTP 429) zijn er
  daarom; zet ze niet lager om agressief te pollen.
- De gegevens kunnen fout, te laat of onbekend zijn, en een vrij laadpunt is niet voor jou gereserveerd. Reken er
  niet op voor iets waar de tijd telt.
- Dit is geen juridisch advies.

De integratie wordt geleverd **zonder enige garantie** en de auteur aanvaardt geen aansprakelijkheid voor het gebruik ervan.
