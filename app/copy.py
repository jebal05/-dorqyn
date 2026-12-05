"""Textes visibles. Éducatifs : jamais une promesse de gain."""

DISCLAIMER = (
    "Outil éducatif. Ceci est un plan d'analyse — une idée de trade à étudier. "
    "Aucun gain n'est garanti. Aucun ordre n'est envoyé."
)

OUTCOME_LABELS = {
    "tp": "TP touché",
    "sl": "SL touché",
    "expire": "Expiré",
    "en_cours": "En cours",
    "non_suivi": "Non suivi (démo)",
}

OUTCOME_NOTE = (
    "Issue lue sur les bougies d'après le plan. "
    "TP touché avant le SL : +R du plan. SL touché avant le TP : −1R. "
    "Expiré (entrée non atteinte, ou ni TP ni SL dans la fenêtre) : 0R. "
    "Si le TP et le SL sont dans la même bougie, l'issue retenue est le SL : "
    "le détail du chemin n'est pas connu. "
    "Les plans en cours et les données de démo n'entrent pas dans le taux ni dans le R moyen."
)
