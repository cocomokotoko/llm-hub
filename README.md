# LLM Hub - nieuwste versie - Windows .exe met auto-update

Een lokale Windows-app die GGUF-LLM's downloadt, installeert en draait — met
een modern startscherm (paarse header, preset-knoppen, chatvenster, statusbalk),
auto-update en een gecombineerde geheugendatabase (SQLite + vectoren)
waarin het model **volledige lees- en schrijfrechten** heeft.

## Regels voor AI-assistenten en ontwikkelaars

Dit zijn de vaste afspraken van de eigenaar (cocomokotoko) voor iedereen die in
deze repo werkt, mens of AI, met welk hulpmiddel dan ook. Ze gelden voor elke
versie van LLM Hub en zijn bedoeld om niet te breken. Ze beschrijven wat je
**zonder te vragen** niet doet; met uitdrukkelijke toestemming van de eigenaar
mag een uitzondering, voor die ene situatie.

1. **Publiceer en commit altijd.** Elke wijziging wordt gecommit en naar GitHub (`main`) gepusht.
2. **Pas de UI nooit aan zonder toestemming.** Geen wijzigingen aan uiterlijk, indeling, kleuren, knoppen of teksten in `gui.py`, `chat_window.py`, `study.py`, `mindmap.py` en `dbgraph.py` zonder dat de eigenaar daar eerst expliciet ja op zegt. Bugfixes die het uiterlijk niet veranderen mogen wel.
3. **Maak altijd voor meerdere besturingssystemen.** Nieuwe code moet op Windows, macOS en Linux werken: gebruik `pathlib`, geen vaste `C:\`-paden, geen Windows-only aanroepen zonder alternatief voor de andere systemen.
4. **Haal nooit iets weg zonder toestemming.** Geen functies, knoppen, menu-items, tabellen of kolommen, bestanden, modules, instellingen, sneltoetsen of teksten verwijderen, vervangen of verplaatsen zonder dat de eigenaar daar eerst expliciet ja op zegt. Ook niet als onderdeel van een herschrijving, opschoning of nieuwe UI. Wil iets weg of anders, dan eerst vragen en benoemen wat er verdwijnt.
5. **Maak nooit versie 2.0.** Het versienummer in `version.py` blijft op 1.x. Versie 2.0 komt pas als de eigenaar zegt dat alles perfect is; ook niet "omdat het een grote update is".

Technisch: smoke-tests draaien met `python -m unittest discover -s tests` (de CI
doet dat vóór de build) en de versie staat in `version.py`.

## Windows .exe

Elke push bouwt GitHub Actions automatisch `LLMHub.exe` en publiceert die
als release onder het Releases-tabblad. Dubbelklikken en klaar.

## Uitgever en SmartScreen

Windows toont "Onbekende uitgever" en de SmartScreen-waarschuwing bij elk programma
dat niet digitaal is ondertekend. De naam van de uitgever kan alleen komen uit een
**code-signing-certificaat** dat op jouw naam is uitgegeven door een erkende
certificaatautoriteit (betaald, met identiteitscontrole). Zelf een certificaat maken
helpt niet: alleen jouw pc vertrouwt het.

De build is klaar om te ondertekenen zodra je er een hebt. Voeg in GitHub onder
*Settings > Secrets and variables > Actions* twee secrets toe:
`WINDOWS_CERT_PFX_BASE64` (het .pfx-bestand als base64) en `WINDOWS_CERT_PASSWORD`.
Vanaf de volgende build worden `LLMHub.exe` en `LLMHub-Setup.exe` ondertekend en
staat de uitgever erop. Een nieuw certificaat bouwt SmartScreen-reputatie nog op;
een EV-certificaat of Azure Artifact Signing (voor wie daarvoor in aanmerking komt)
is direct vertrouwd. Zonder certificaat staat `cocomokotoko` wel in de
bestandseigenschappen (Details-tab), maar blijft de waarschuwing.

## Startscherms-UI

- **Header** met titel, omschrijving en huidige versie
- **Preset-kaart**: klein / gebalanceerd / kwaliteit, elk met uitleg; met
  een klik downloadt en installeert de app het model (achtergrondthread)
- **Sleutel-kaart**: API-sleutel aanmaken (wordt direct naar het klembord
  gekopieerd) en update controleren
- **Modeloverzicht**: geinstalleerde modellen met grootte in MB;
  dubbelklik of selecteer + "Chatten met selectie" voor het chatvenster
- **Chatvenster**: praat met het model; het heeft tooltoegang tot de
  database (SQL, feiten onthouden, notities) tijdens het gesprek
- **Activiteitenlog**: alles wat de app doet
- **Statusbalk** onderaan met de huidige taak
- Bij start checkt de app automatisch op een nieuwere versie (met
  API-fallbacks en webpagina-route; zie updater.py)

## CLI-gebruik

```bash
python main.py preset list          # klein | gebalanceerd | kwaliteit
python main.py preset apply klein   # downloadt + registreert het model
python main.py chat <model-bestandsnaam>
python main.py update               # auto-update check
python main.py key create/list/revoke
```

## Connectoren

Naast GitHub koppelt de app (menu **Verbindingen > Alle verbindingen...**) met
**Zoho Desk** (koppelen met een klik: de app opent Zoho in je browser; tickets lezen/zoeken, alleen prive-opmerkingen plaatsen),
**Google Drive en Gmail** (alleen lezen) en **Proton Mail** (alleen lezen, via de
officiele Proton Mail Bridge op je eigen pc). De AI gebruikt ze als tools in het
chatvenster. Gegevens staan alleen lokaal in `~/.llm_hub/connectors.json`.

## Virtuele machines

Menu **Model > Virtuele machines...** (of de knop onder Onderhoud) maakt, start en
sluit virtuele machines af met het gratis **QEMU**, dat je apart installeert
(Windows: `winget install SoftwareFreedomConservancy.QEMU`, macOS: `brew install qemu`,
Linux: `sudo apt install qemu-system-x86 qemu-utils`). VM's staan in
`~/.llm_hub/vms/`. Versnelling via KVM, HVF of WHPX, anders software-emulatie.
Het netwerk is alleen uitgaand (NAT). De AI mag VM's maken, starten en netjes
afsluiten (`vm_create`, `vm_start`, `vm_stop`, `vm_list`, `vm_status`), maar niet
verwijderen; dat doe jij zelf met de knop **Verwijderen...** in het VM-venster (met bevestiging;
een draaiende VM kan niet verwijderd worden).

**Autosave, meerdere VM's en de muis:** *Autosave* staat standaard aan: zolang een VM draait
bewaart de app elke 15 minuten zijn toestand (een snapshot met de naam `autosave`; de VM staat
dan even stil en de schijf groeit mee). *Starten vanaf autosave* zet de VM terug op dat
moment. Je kunt meerdere VM's tegelijk draaien (elk een eigen QEMU-venster); de app waarschuwt
als ze samen meer dan driekwart van het geheugen van je pc vragen. *Muis vastleggen* staat
standaard aan: de muis blijft in het VM-venster zodra je erboven zweeft (vrijgeven:
**Ctrl+Alt+G**). Zet je het uit, dan loopt de muis vrij tussen pc en VM. Vastleggen werkt
op Windows en Linux met het GTK-scherm van QEMU; op macOS legt QEMU de muis zelf vast bij een klik.

**Volledig scherm en LLM Hub in de VM:** de knop *Volledig scherm* start de VM de volgende
keer schermvullend (in een draaiende VM wissel je met Ctrl+Alt+F). *LLM Hub automatisch
installeren* haalt de nieuwste `LLMHub-Setup.exe` op en installeert hem stil in Windows bij
de eerste keer inloggen na de installatie (werkt samen met de Windows 11-modus, die dan
ook aangaat).

**Windows 11 in een VM:** zet de *Windows 11-modus* aan (vinkje bij een nieuwe VM, of de
knop in het VM-venster). De VM krijgt dan UEFI (als QEMU die meelevert), schijf en
netwerk waar Windows zelf stuurprogramma's voor heeft, en een virtueel USB-station met
een `autounattend.xml` waarmee Setup de TPM-, Secure Boot-, RAM-, schijf- en CPU-controle
over slaat. Gebruik minstens 4096 MB, 2 processors en 64 GB schijf.

Met de knop **Setup nu laten doorgaan** typt de app die opdrachten zelf in de draaiende VM
(Shift+F10, de twee `reg add`-regels, `exit`); klik daarna in Setup op Vorige en Volgende.
Dat werkt met een US-toetsenbord in Setup.

Blokkeert Setup toch op TPM of Secure Boot (nieuwere Windows-versies kunnen de
automatische methode negeren)? Klik in het VM-scherm op de foutmelding, druk
**Shift+F10** en typ:

```
reg add HKLM\SYSTEM\Setup\LabConfig /v BypassTPMCheck /t REG_DWORD /d 1 /f
reg add HKLM\SYSTEM\Setup\LabConfig /v BypassSecureBootCheck /t REG_DWORD /d 1 /f
exit
```

Klik daarna **Vorige** en weer **Volgende**. Helpt dat niet, start dan in de
opdrachtprompt `setup.exe /product server` vanuit de map `sources` van het
ISO-station.

## Uiterlijk en bediening

Licht of donker (menu **Beeld > Donkere modus**, onthouden voor de volgende keer),
lettergrootte instelbaar, en menubalk, werkbalk en sneltoetsen in elk venster
(**F1** toont de lijst). Strakke stijl in een petrol-kleurenthema (diepe werk- en statusbalk, lichte
groenblauwe vlakken, ook in donkere modus) met veel witruimte, zelfgetekende
pictogrammen, een chat met berichtblokken, codeblokken en een Kopieer-knop per
antwoord (Enter verstuurt, Shift+Enter geeft een nieuwe regel) en mindmaps met een
eigen kleur per tak. De belangrijkste:

| Toets | Actie |
|---|---|
| Ctrl+O / F5 | model toevoegen / map opnieuw scannen |
| Ctrl+F | zoeken (modellen, notities, flashcards, mindmap, tabellen) |
| Ctrl+Shift+D | donkere modus |
| Ctrl++ / Ctrl+- / Ctrl+0 | lettergrootte (in een mindmap: zoomen) |
| Tab / Insert / Enter / Delete | mindmap: kind, zusje, hernoemen, verwijderen |
| Ctrl+Z / Ctrl+Y | mindmap: ongedaan maken / opnieuw |
| Ctrl+muiswiel | mindmap en database-mindmap: zoomen |

Op macOS vervangt Cmd de Ctrl-toets. Mindmaps zijn te exporteren als SVG of
tekstlijst (en een tekstlijst is weer te importeren), notities als `.txt`,
flashcards als `.csv`. Notities, flashcards en mindmaps werken zonder
geladen model; alleen de AI-onderdelen hebben er een nodig.

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db` (tabellen: models, kv, notes,
vectors, api_keys, presets). Het model mag via de `sql`-tool elke query
draaien; bewust "alles mag", maar alles blijft lokaal.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.

## Systemen

| Systeem | Download (Releases) | Starten |
|---|---|---|
| Windows | `LLMHub-Setup.exe` of `LLMHub.exe` | dubbelklikken |
| macOS (Apple Silicon) | `LLMHub-macos-arm64` | `chmod +x LLMHub-macos-arm64 && ./LLMHub-macos-arm64` |
| Linux (x86_64) | `LLMHub-linux-x64` | `chmod +x LLMHub-linux-x64 && ./LLMHub-linux-x64` |

Andere systemen (bijv. Intel-Mac, ARM-Linux): draai vanuit de broncode met
`pip install -r requirements.txt` en `python gui.py`.

## Snelle builds

GitHub Actions bouwt alle systemen parallel. De llama.cpp-engine (het
langzame deel) wordt na de eerste keer uit de cache gehaald, een
mislukte build op één systeem blokkeert de rest niet, en een nieuwere
push annuleert een nog lopende build. Een snelle smoke-test
(`python -m unittest discover -s tests`) stopt kapotte code vóór de build.
