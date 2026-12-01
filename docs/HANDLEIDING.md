# Handleiding: EnBW Laadpalen in Home Assistant

Deze handleiding gaat stap voor stap van installatie tot een dashboard dat laat zien welke
EnBW-laadpunten vrij zijn, met een melding zodra er plek komt. Reken op 10 tot 15 minuten.

**Inhoud**

1. [Wat je nodig hebt](#1-wat-je-nodig-hebt)
2. [Hoe het werkt](#2-hoe-het-werkt)
3. [Installeren](#3-installeren)
4. [API-sleutel en standaardwaarden](#4-api-sleutel-en-standaardwaarden)
5. [Laadpalen toevoegen](#5-laadpalen-toevoegen)
6. [Laadpalen op de kaart](#6-laadpalen-op-de-kaart)
7. [Entiteiten per laadpaal](#7-entiteiten-per-laadpaal)
8. [Verversen in de zone](#8-verversen-in-de-zone)
9. [Activiteit van de Companion-app](#9-activiteit-van-de-companion-app)
10. [Actie en gebeurtenissen](#10-actie-en-gebeurtenissen)
11. [Foutbeveiliging](#11-foutbeveiliging)
12. [Problemen oplossen](#12-problemen-oplossen)

---

## 1. Wat je nodig hebt

- Home Assistant **2026.2 of nieuwer**.
- Een **EnBW API-sleutel** (stap 4).
- Voor automatisch verversen: een of meer **personen** met een locatie, meestal via de Companion-app op de telefoon.

## 2. Hoe het werkt

De integratie vraagt de beschikbaarheid op bij de EnBW-API. Om die API niet onnodig te belasten,
staat de **vernieuwingsfrequentie standaard op *Nooit***. Er wordt alleen ververst als:

- je op **Vernieuwen** drukt of de actie `enbw_charging_stations.refresh` gebruikt;
- een vast **schema** loopt dat je zelf kiest;
- een gevolgde **persoon in de zone** van een laadpaal is (stap 8).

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

1. **API-sleutel** (eenmalig, geldt voor alle laadpalen). EnBW biedt geen publieke registratie.
   Gebruik de sleutel die de EnBW-laadstationkaart in je browser meestuurt (header
   `Ocp-Apim-Subscription-Key`). Wordt de sleutel later geweigerd, dan vraagt Home Assistant
   vanzelf om opnieuw te verifiëren.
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

## 6. Laadpalen op de kaart

Elke laadpaal krijgt een sensor met straat en huisnummer als naam, en als status bijvoorbeeld
`2/10 available`. De sensor heeft `latitude` en `longitude`, en een marker die meeverandert met
de beschikbaarheid:

| Marker | Betekenis |
|:---:|---|
| <img src="../custom_components/enbw_charging_stations/static/station_available_2.png" width="60" alt="Twee vinkjes"> | 2 of meer laadpunten vrij |
| <img src="../custom_components/enbw_charging_stations/static/station_available.png" width="60" alt="Eén vinkje"> | 1 laadpunt vrij |
| <img src="../custom_components/enbw_charging_stations/static/station_unavailable.png" width="60" alt="Rood kruis"> | niets vrij of gesloten |
| <img src="../custom_components/enbw_charging_stations/static/station_unknown.png" width="60" alt="Vraagteken"> | onbekend, geen gegevens of ouder dan 1 dag |

Wil je het gewone icoon, zet de markers dan uit onder *Configureren → Instellingen*.

## 7. Entiteiten per laadpaal

Alle entiteit-id's beginnen met `enbw_chargepoint_<laadpaal>_`, bijvoorbeeld
`sensor.enbw_chargepoint_voorbeeldlaan_14_location`. De namen volgen de taal van Home Assistant;
de id's zijn altijd Engels.

| Entiteit (id-suffix) | Inhoud |
|---|---|
| **Laadpaal op kaart** (`location`) | straat en huisnummer, status `2/4 available`, kaartmarker; attributen `open`, `opening_hours`, `next_opening`, `next_closing` |
| **Beschikbare laadpunten** (`points_available`) | aantal vrije laadpunten, voor automatiseringen en grafieken |
| **Beschikbaarheid (visueel)** (`availability_visual`) | één icoon per laadpunt, bijv. `🅿️/⛔`: 🅿️ vrij, ⛔ bezet of gesloten, ⚫ storing, onbekend of verouderd |
| **Beschikbaar** (`availability`) | aan zodra minstens één laadpunt vrij is |
| **Laadpunt 1 - 17kW**, … (`point_1`, …) | per laadpunt: *Bezet*, *Vrij* of *Onbekend* |
| **Laadpunt vrijgekomen** (`event`) | gebeurtenis-entiteit, zie stap 10 |
| **Personen nabij** (`person_nearby`), **Zone radius** (`zone_radius`) | wie er in de zone is, en hoe groot de zone is |
| **Vernieuwen** (`refresh`), **Vernieuwingsfrequentie** (`refresh_schedule`) | handmatig verversen, en een vast schema |
| **Vernieuwen in zone**, **Vernieuwen bij naderen**, **Vernieuwingsfrequentie in zone**, **Vernieuwen in zone stoppen na** | zie stap 8 |
| **Alle laadpalen vernieuwen** | één knop voor alle laadpalen tegelijk |

**Diagnose** (verborgen onder *Diagnose* op het apparaat): maximaal vermogen, afstand tot persoon
(km, met attributen `person`, `in_zone`, `approaching`), gepauzeerd, opgehaalde laadpunten,
bijgewerkt, locatiecode. Standaard uitgeschakeld: connectortypen, opeenvolgende fouten en afstand
(meters vanaf je thuislocatie).

**Schema's voor de vernieuwingsfrequentie:** *Nooit* (standaard), *Dagelijks (06:00)*, *Ieder uur*,
*Elke 30 min (06–09 uur)*, *Elke 30 min (16–19 uur)*, *Elke 15 min*, *Elke 5 min*,
*Elke 5 min (06–09 en 16–19 uur)*.

## 8. Verversen in de zone

Verversen gaat per **bezoek**, zodat de API niet onnodig wordt aangeroepen:

1. **Afwezig:** er wordt niets ververst.
2. **Binnenkomst:** één verversing, daarna elke X minuten (*Bij binnenkomst (1x)*, 2, 5, 10 of 15 min; standaard 5).
3. **Alleen bij naderen** (standaard aan): alleen verversen als iemand minstens 25 m dichterbij is gekomen.
4. **Stoppen na** 10, 30, 60, 120 min of *Onbeperkt* (standaard 30 min), ook als je er nog bent.
5. **Een nieuw bezoek** begint pas als de zone minstens de *afkoeltijd* leeg was (standaard 15 min).
   Meerdere personen delen één bezoek.

*Vernieuwen in zone* is de hoofdschakelaar: uit betekent geen verversing door aanwezigheid.
Kies de personen die meetellen onder *Configureren → Instellingen*.

## 9. Activiteit van de Companion-app

Heeft de telefoon van een gevolgde persoon in de Companion-app de sensor *Detected activity*
aan staan, dan gebruikt de integratie die automatisch:

- **Lopen** (`walking`), **hardlopen** (`running`) en **fietsen** (`on_bicycle`) tellen niet mee voor
  de zone. Alle andere activiteiten tellen wel, ook `still`: een net geparkeerde auto meldt vaak
  `still`. Zonder die sensor (of als hij `unavailable` is) werkt de zone alleen op locatie.
- Komt een persoon de zone binnen, dan volgt de gebeurtenis `enbw_charging_stations_person_in_zone`
  met `station_id`, `station_name`, `person`, `entity_id`, `activity` en `distance_m`.

## 10. Actie en gebeurtenissen

**Actie** `enbw_charging_stations.refresh` ververst direct. Zonder doel (`data: {}`) alle laadpalen;
met een doel (apparaten, entiteiten of gebied, te kiezen in de UI) alleen de gekozen laadpalen.

**Gebeurtenis** `enbw_charging_stations_charge_point_available`: een **handmatige verversing**
(knop of actie) laat zien dat een laadpunt vrij is geworden (het was bezet, onbekend of buiten
werking). *Vrij naar vrij* en automatische verversingen geven geen gebeurtenis. Gegevens:
`station_id`, `station_name`, `charge_point`, `number`, `evse`, `power_kw`, `connectors`,
`available`, `total`, `persons`.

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

## 11. Foutbeveiliging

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

Alles is instelbaar onder *Configureren → Instellingen*.

## 12. Problemen oplossen

| Probleem | Oplossing |
|---|---|
| Opnieuw verifiëren gevraagd | De API-sleutel is verlopen of gewijzigd. Haal de actuele sleutel op uit de EnBW-kaart in je browser. |
| Er wordt niets ververst | Standaard staat het schema op *Nooit*. Staat *Vernieuwen in zone* aan, is er een persoon gekozen onder *Instellingen*, en heeft die persoon een locatie? |
| Verversen stopt terwijl je er nog bent | *Vernieuwen in zone stoppen na* is bereikt (standaard 30 min). Kies een langere tijd of *Onbeperkt*. |
| Status lijkt niet te kloppen | Download de diagnostiek en vergelijk met het ruwe EnBW-antwoord. |
| ⚫ of grijs vraagteken | De laatste update is ouder dan 1 dag. Druk op *Vernieuwen* of kies een schema. |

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

**Beperkingen:** de EnBW-API is niet officieel gedocumenteerd; velden kunnen veranderen.
Statussen die op een defect duiden (zoals `OUT_OF_SERVICE`, `INOPERATIVE`, `FAULTED`) tellen als
*buiten werking*; `UNKNOWN` telt als onbekend. Een status die de integratie helemaal niet kent telt als
bezet (nooit als vrij), wordt één keer als waarschuwing gelogd en staat onder `unrecognized_statuses` in
de diagnostiek. Meld zo'n status graag als issue.

Dit is een onofficiële integratie, niet gelieerd aan EnBW, en wordt geleverd zonder garantie.
