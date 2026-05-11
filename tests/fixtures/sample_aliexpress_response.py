"""Réponse LLM simulée pour une capture AliExpress (utilisée par test_ingest)."""

ALIEXPRESS_RESPONSE = {
    "doc_type_detected": "commande_externe",
    "tiers": {"nom": "AliExpress", "type": "marketplace", "pays": "CN", "siret": None},
    "vendeur_tiers": "CDRTD Parts",
    "date_doc": "2025-02-03",
    "numero_externe": "3049058586603743",
    "plateforme": "aliexpress",
    "totaux": {"ht": 18.29, "tva": 3.90, "ttc": 23.43, "devise": "EUR"},
    "taux_tva_unique": None,
    "tva_par_taux": {"20.0": 3.90},
    "lignes": [
        {"description": "AR élasticité eria FR Clavier Pour CL FR Gray Frame",
         "quantite": 1, "prix_unitaire_ht": 18.29, "montant_ht": 18.29, "taux_tva": 20.0},
    ],
    "items_candidats": [
        {"designation": "AR Clavier FR Gray Frame", "qty": 1,
         "cout_unitaire_ht": 18.29, "categorie_libre": "informatique",
         "photo_hint": "centre"},
    ],
    "regime_tva": "francais_ioss",
    "moyen_paiement": "CB",
    "numero_tva_fournisseur": None,
    "raw_text_resume": "AliExpress 3049058586603743 CDRTD Parts Clavier FR Gray Frame",
}
