#!/bin/bash
# Double-click launcher (macOS) for pca_generate_kits.py: asks the source, then runs it with uv. See README.md.
cd "$(dirname "$0")" || exit 1

echo "=== PCA Grist — fichiers de secours ==="
echo

if ! command -v uv >/dev/null 2>&1; then
  echo "uv est introuvable. Installez-le : https://docs.astral.sh/uv/getting-started/installation/"
  read -r -p "Appuyez sur Entrée pour fermer." _
  exit 1
fi

echo "D'où générer les fichiers ?"
echo "  1. Les documents préfecture (récap du découpage)    <- J-1, période du 3/12 au 18/12"
echo "  2. Un seul document préfecture (son lien)"
echo "  3. Le document national (son lien)                 <- avant le 3/12 ou après le 18/12"
echo "  4. Une copie .grist déjà téléchargée (sans réseau)"
read -r -p "Votre choix (1 à 4) : " CHOICE
echo

case "$CHOICE" in
  1) read -r -p "Fichier récap (Entrée = celui de split-prefecture-recap, ou glisser un fichier ici) : " SRC
     SRC="${SRC%\'}"; SRC="${SRC#\'}"
     read -r -p "Numéro(s) de département, séparés par des virgules (vide = tous) : " DEP
     if [ -n "$SRC" ]; then ARGS=(--recap "$SRC"); else ARGS=(--recap); fi ;;
  2) read -r -p "Lien du document préfecture : " SRC
     read -r -p "Numéro du département de ce document : " DEP
     ARGS=(--doc "$SRC") ;;
  3) read -r -p "Lien du document national : " SRC
     read -r -p "Numéro(s) de département (vide = tous) : " DEP
     ARGS=(--national "$SRC") ;;
  4) read -r -p "Copie .grist (glisser le fichier ici) : " SRC
     SRC="${SRC%\'}"; SRC="${SRC#\'}"
     read -r -p "Numéro(s) de département (obligatoire pour la copie d'un document préfecture) : " DEP
     ARGS=(--grist-file "$SRC") ;;
  *) echo "Choix non reconnu."; read -r -p "Appuyez sur Entrée pour fermer." _; exit 1 ;;
esac

if [ "$CHOICE" != "4" ] && [ -z "$GRIST_API_KEY" ]; then
  # Typed without being displayed, kept only in this window (nothing is written to a file)
  read -r -s -p "Clé API Grist (Profil → Clé API, saisie masquée) : " GRIST_API_KEY
  echo
  export GRIST_API_KEY
fi

# Same folder for the whole day: run again after a failure to resume
OUT="$(pwd)/output/PCA-$(date +%Y-%m-%d)"
[ -n "$DEP" ] && ARGS+=(--departments "$DEP")
echo
uv run pca_generate_kits.py "${ARGS[@]}" --output-dir "$OUT"

echo
echo "Résultat dans : $OUT"
open "$OUT" 2>/dev/null
read -r -p "Appuyez sur Entrée pour fermer." _
