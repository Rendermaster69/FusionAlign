# FusionAlign – Uitlijnen voor Autodesk Fusion

Een add-in voor Autodesk Fusion die werkt zoals **Align** in Illustrator. Je kunt er bodies, meshes, surfaces en componenten mee uitlijnen, gelijk verdelen, op een lijn zetten en rechtzetten.

## Installeren

**Windows:** dubbelklik op [`installer/Installeer FusionAlign (Windows).cmd`](installer/Installeer%20FusionAlign%20(Windows).cmd).
Of plak dit in PowerShell:

```powershell
irm https://raw.githubusercontent.com/Rendermaster69/FusionAlign/main/installer/install-windows.ps1 | iex
```

**Mac:** open Terminal en plak:

```bash
curl -fsSL https://raw.githubusercontent.com/Rendermaster69/FusionAlign/main/installer/install-mac.sh | bash
```

Je kunt ook `installer/Installeer FusionAlign (Mac).command` gebruiken. Heb je dat bestand doorgestuurd gekregen? Klik er dan met de rechtermuisknop op en kies *Open*. Gebeurt er niets, gebruik dan de Terminal-regel hierboven.

Herstart daarna Fusion. De knop **Uitlijnen** staat onder **Solid → Modify**. Zie je hem niet? Ga dan naar Utilities → Add-ins, zoek *FusionAlign* en zet **Run** aan.

## Gebruik

1. **Snelkeuze** – *Op een lijn langs X/Y/Z*: de objecten komen met gelijke tussenruimte naast elkaar te staan en worden op de andere twee assen gecentreerd.
2. **Objecten** – selecteer de onderdelen van één object en klik op **+ Volgend object**. Herhaal dit voor elk object. Met *Los* aangevinkt is elk geselecteerd item een eigen object.
3. **Uitlijnen** – min, midden of max per as. Je lijnt uit op de selectie, op het eerste object of op de oorsprong. Het midden kan de bounding box zijn of het zwaartepunt.
4. **Op een rij / verdelen** – met een vaste tussenruimte, of gelijk verdeeld tussen de buitenste twee.
5. **Draaien (per object)** – draai om X, Y of Z met een zelfgekozen hoek. **Recht zetten** zet een scheef object automatisch recht.
6. De preview laat zien wat er gebeurt. Met **Done** voer je het uit.

## Updates (voor de beheerder)

De add-in controleert bij elke start van Fusion op de achtergrond of er een nieuwere versie op GitHub staat. Een nieuwe versie wordt gedownload en is bij de **volgende** start van Fusion actief. De gebruiker krijgt dan een melding.

Een nieuwe versie uitrollen:

1. Pas de code aan in `FusionAlign/`.
2. Verhoog `"version"` in `FusionAlign/FusionAlign.manifest`, bijvoorbeeld van `1.0.0` naar `1.0.1`.
3. Commit en push naar `main`.

Zonder ophoging van het versienummer wordt er niets uitgerold. Je kunt dus gerust tussentijds pushen.

## Structuur

```
FusionAlign/                  de add-in (deze map komt in de AddIns-map van Fusion)
  FusionAlign.py              opstarter + automatische updater
  fusionalign_core.py         de tool zelf
  FusionAlign.manifest        versienummer
installer/                    installers voor Windows en Mac
```
