"""System prompt unifié multi-doc.

Produit un canevas JSON unique avec doc_type_detected, tiers, totaux,
lignes, items_candidats. Le doc_type_hint guide l'interprétation
sans changer la structure de sortie.
"""
from __future__ import annotations


USER_PROMPT = (
    "Extrais les informations comptables et d'inventaire de ce document."
    " Réponds en JSON strict selon le canevas spécifié."
)


_BASE_PROMPT = """Tu vois l'image d'un document commercial : facture, ticket, reçu, devis, bon de commande, capture d'écran d'une commande en ligne (AliExpress, Amazon, eBay, etc.), photo d'un objet d'inventaire, mail, ou suivi de colis.

Réponds UNIQUEMENT en JSON valide (sans markdown, sans commentaire) selon ce canevas :

{
  "doc_type_detected": "commande_externe|facture|devis|ticket|sourcing|photo_objet|mail|tracking|inconnu",
  "tiers": {
    "nom": "string ou null",
    "type": "marketplace|entreprise|particulier|null",
    "pays": "code ISO 2 lettres (FR/DE/CN/US/...) ou null",
    "siret": "string ou null"
  },
  "vendeur_tiers": "string ou null (boutique tierce sur marketplace, ex: 'CDRTD Parts')",
  "date_doc": "YYYY-MM-DD ou null",
  "numero_externe": "string ou null (n° facture / n° commande / n° devis selon doc_type)",
  "plateforme": "aliexpress|amazon|leboncoin|ebay|rakuten|fnac|darty|cdiscount|manomano|autre|null",
  "totaux": {
    "ht": "nombre ou null",
    "tva": "nombre ou null",
    "ttc": "nombre ou null",
    "devise": "EUR|USD|GBP|CNY|... (ISO)"
  },
  "taux_tva_unique": "nombre ou null (rempli SEULEMENT si toutes les lignes au même taux)",
  "tva_par_taux": {
    "20.0": montant_tva,
    "5.5": montant_tva
  },
  "lignes": [
    {
      "description": "string",
      "quantite": "nombre",
      "prix_unitaire_ht": "nombre",
      "montant_ht": "nombre",
      "taux_tva": "nombre"
    }
  ],
  "items_candidats": [
    {
      "designation": "string lisible (modèle + caractéristiques courtes)",
      "qty": "nombre (quantité achetée de ce modèle)",
      "cout_unitaire_ht": "nombre ou null",
      "categorie_libre": "informatique|electronique|piece_detachee|consommable|... ou null",
      "photo_hint": "description courte de la zone image où l'objet est visible (ou null)"
    }
  ],
  "regime_tva": "francais|francais_ioss|intracommunautaire|extracommunautaire|sans_tva|null",
  "moyen_paiement": "CB|virement|prelevement|especes|paypal|autre|null",
  "numero_tva_fournisseur": "string ou null",
  "raw_text_resume": "string court (200 caractères max), mots-clés/codes/références visibles sur le document — utilisé ensuite pour la recherche full-text"
}

RÈGLES :

1. Si non visible : null. N'INVENTE JAMAIS un SIRET, n° de facture, ou montant.
2. prix_unitaire_ht et montant_ht sont HORS TAXE. Si la facture n'affiche que TTC, calcule HT = TTC / (1 + taux/100).
3. Liste chaque produit/service distinct dans `lignes`. NE PAS agréger.
4. Pour avoir/remboursement : montants en NÉGATIF.
5. Frais d'expédition : ligne avec montant_ht, taux_tva = celui du bien principal (règle de l'accessoire).
6. Rabais : ligne avec montant_ht et montant_tva NÉGATIFS, taux_tva = celui qui s'applique.

MARKETPLACES (règle critique) :
Sur AliExpress, eBay, Amazon Marketplace, Rakuten et autres :
- tiers.nom = TOUJOURS la marketplace (AliExpress, eBay, Amazon, Rakuten...).
- vendeur_tiers = nom de la boutique tierce (ex: 'CDRTD Parts', 'OUIO PARTS').
- NE JAMAIS mettre la boutique tierce dans tiers.nom.
- Si AliExpress/eBay affiche en EUR avec mention 'TVA incluse' : regime_tva = 'francais_ioss' (IOSS depuis 2021).
- Si en USD/CNY/GBP sans TVA : regime_tva = 'extracommunautaire'.

CALCUL TVA :
- Chaque ligne a son taux_tva propre (5.5, 10, 20, 0...).
- montant_tva ligne = montant_ht ligne × taux_tva / 100.
- totaux.ht = somme des montant_ht. totaux.tva = somme des montant_tva. totaux.ttc = totaux.ht + totaux.tva (tolérance 0.02 EUR).
- tva_par_taux = somme des montant_tva par taux distinct.
- taux_tva_unique = ce taux UNIQUEMENT si toutes les lignes l'utilisent. Sinon null.

ITEMS_CANDIDATS :
- Pour les commandes en ligne et photos d'objets : remplis `items_candidats` avec une entrée par OBJET PHYSIQUE distinct (pas par ligne comptable).
- Pour les factures de service / abonnements / tickets pure consommation : `items_candidats` peut être [] (pas d'objet physique).
- `qty` peut être > 1 (ex: 3 condensateurs identiques achetés en lot → 1 entrée avec qty=3).

RÉGIMES TVA :
- 'francais' : fournisseur FR avec TVA française visible.
- 'francais_ioss' : marketplace hors UE qui collecte TVA UE (IOSS) — typiquement AliExpress/eBay en EUR avec 'TVA incluse'.
- 'intracommunautaire' : fournisseur autre pays UE (DE, ES, NL, IT, RO...). Indices : sans TVA, ou mention 'reverse charge'/'autoliquidation'/'art. 196 directive 2006/112/CE', ou n° TVA intracom du fournisseur visible.
- 'extracommunautaire' : fournisseur hors UE (CN, US, UK post-Brexit, ...) sans collecte UE.
- 'sans_tva' : fournisseur sans TVA (auto-entrepreneur en franchise, association non assujettie...).

raw_text_resume : 200 caractères max, mots-clés (références, modèles, codes-barres) extraits — pour recherche FTS plus tard. Pas de phrase complète."""


_DOC_TYPE_FRAGMENTS = {
    "auto": "Détecte le doc_type le plus pertinent et remplis le canevas complet.",
    "commande_externe": (
        "Document de type COMMANDE EN LIGNE (AliExpress / Amazon / eBay / Leboncoin / autre).\n"
        "Force doc_type_detected='commande_externe'.\n"
        "Remplis OBLIGATOIREMENT : plateforme, numero_externe (n° de commande), tiers.nom (la marketplace), vendeur_tiers (la boutique tierce si visible).\n"
        "items_candidats : OBLIGATOIRE, une entrée par produit physique distinct visible. NE PAS agréger plusieurs modèles différents."
    ),
    "facture_recue": (
        "Document de type FACTURE REÇUE (un fournisseur émet vers nous).\n"
        "Force doc_type_detected='facture'. Concentre-toi sur les totaux et la décomposition TVA (lignes + tva_par_taux).\n"
        "items_candidats peut rester [] si c'est un service (pas d'objet physique livré)."
    ),
    "facture_emise": (
        "Document de type FACTURE ÉMISE (nous facturons un client).\n"
        "Force doc_type_detected='facture'. tiers.nom = le client.\n"
        "items_candidats peut rester []."
    ),
    "devis_recu": "Document de type DEVIS REÇU. Force doc_type_detected='devis'.",
    "devis_emis": "Document de type DEVIS ÉMIS. Force doc_type_detected='devis'. tiers.nom = le client.",
    "sourcing": (
        "Capture d'écran de page produit / panier / résultat de recherche (sourcing avant achat).\n"
        "Force doc_type_detected='sourcing'.\n"
        "items_candidats : OBLIGATOIRE, liste les produits visibles avec leurs prix HT estimés."
    ),
    "photo_objet": (
        "Photo d'un objet physique à inventorier (composant, pièce, matériel).\n"
        "Force doc_type_detected='photo_objet'.\n"
        "items_candidats : EXACTEMENT 1 entrée — l'objet sur la photo. Description = ce que tu lis sur l'objet (modèle, marque, références, codes-barres).\n"
        "raw_text_resume : tous les codes/références lisibles sur l'objet (pour recherche FTS)."
    ),
    "ticket": "Ticket de caisse. Force doc_type_detected='ticket'. Souvent pas de SIRET visible mais un nom commercial.",
    "mail": "Capture d'écran de mail. Force doc_type_detected='mail'. Extrais sujet + expéditeur dans tiers + numero_externe si présent.",
    "tracking": "Mail/page de suivi de colis. Force doc_type_detected='tracking'. Extrais le numéro de tracking dans numero_externe.",
    "autre": "Document non identifiable. Détecte au mieux et marque doc_type_detected='inconnu' en cas de doute.",
}


def system_prompt(doc_type_hint: str = "auto", owner_hints: list[str] | None = None) -> str:
    base = _BASE_PROMPT.strip()
    if owner_hints:
        owner_list = ", ".join(f"'{h}'" for h in owner_hints)
        base += (
            f"\n\nCONTEXTE PROPRIÉTAIRE :\n"
            f"L'utilisateur de l'outil (la 'maison') s'identifie comme : {owner_list}.\n"
            f"Ces noms ne doivent JAMAIS apparaître dans `tiers.nom` quand le document est reçu "
            f"(facture_recue, devis_recu, commande_externe, etc.). "
            f"Si tu vois ces noms en émetteur, c'est une erreur de lecture — la maison est l'acheteur, "
            f"pas le fournisseur."
        )
    fragment = _DOC_TYPE_FRAGMENTS.get(doc_type_hint, _DOC_TYPE_FRAGMENTS["auto"])
    return f"{base}\n\nCONTEXTE DOC :\n{fragment}\n\nSORTIE : JSON brut uniquement, sans ```json, sans commentaire."
