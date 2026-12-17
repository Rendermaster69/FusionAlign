#!/bin/bash
# FusionAlign installer voor macOS: haalt de nieuwste versie van GitHub en zet hem in de AddIns-map van Fusion.
set -e
REPO="Rendermaster69/FusionAlign"
DEST="$HOME/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/FusionAlign"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "FusionAlign downloaden..."
curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.zip" -o "$TMP/repo.zip"
unzip -q "$TMP/repo.zip" -d "$TMP"
SRC="$(find "$TMP" -mindepth 2 -maxdepth 2 -type d -name FusionAlign | head -n 1)"
mkdir -p "$DEST"
cp -R "$SRC/." "$DEST/"
echo
echo "FusionAlign is geinstalleerd in: $DEST"
echo "Herstart Fusion. De knop \"Uitlijnen\" staat onder Solid > Modify."
echo "Zie je hem niet? Utilities > Add-ins > zoek FusionAlign > zet Run aan."
