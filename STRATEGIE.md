# Strategie et limites

**Pourquoi un V3.** Les versions 1 et 2 n'achetaient que des cryptos deja en hausse sur 30 jours, sans vente a decouvert : dans un marche qui baisse, elles restent a plat. Le V3 suit les contrats USDT les plus liquides d'OKX (cryptos, or, actions tokenisees) et peut acheter ou vendre a decouvert.

**Regles**, une decision par jour a 00:00 UTC (code : `core.py`) :
- moitie tendance (10/20/40/80 jours), moitie force relative (acheter les 20 % les plus forts, vendre les 20 % les plus faibles) ;
- taille inverse a la volatilite, risque vise 15 % par an, exposition totale plafonnee a 1,5 fois le capital ;
- tout est ferme et le bot s'arrete si la perte atteint 25 % depuis le plus haut.

**Backtest** (perpetuels Binance 2021-2026, cryptos disparues incluses, 15 points de base par transaction, funding reel sauf decembre 2026, execution 4 h apres le signal) :

| Periode | Bot | Pire baisse | Bitcoin |
|---|---|---|---|
| 2021-2023 | +40 % | -20 % | -6 % |
| 2024 a mi-2025 | 0 % | -17 % | +120 % |
| mi-2025 a decembre 2026 | +17 % | -16 % | -57 % |
| dont 3 derniers mois | +6 % | -6 % | -42 % |

**A savoir**
- Sharpe 0,57, intervalle a 90 % de -0,09 a 1,22 : l'avantage est faible et pas prouve. Avec des frais doubles, il tombe presque a rien.
- La combinaison a ete choisie parmi une dizaine de familles apres avoir vu toutes les periodes : les chiffres sont donc optimistes. Seul le test en direct compte.
- Une semaine sur deux est perdante (de -3,5 % a +4,1 % dans 90 % des cas) : quelques jours ne prouvent rien, compter 2 a 3 mois.
- Jouer les petites fluctuations (retour a la moyenne sur 1 jour) a perdu 94 % en 2021-2023, a cause des frais ; les etudes intraday de QuantSys concluaient deja la meme chose.
- Teste sur Binance, execute en paper sur OKX : l'univers n'est pas identique.

Lancer a la main : `pip install -r requirements.txt` puis `python bot.py`. Tests : `python -m pytest tests -q`.

## Ameliorations testees le 31/12/2026

Memes donnees et memes frais (15 points de base) que plus haut. Sharpe 2021-2026 ; reference : 0,57.

| Piste | Sharpe | Decision |
|---|---|---|
| Tendance seule | 0,44 | non |
| Force relative seule | 0,28 | non |
| Canaux de Donchian (Zarattini et al., version adaptee) | 0,32 | non |
| Momentum corrige du marche | 0,06 | non |
| Tendance 70 % achat / 30 % vente | 0,50 | non |
| Ajout de 20 % de portage (funding) | 0,66 | a surveiller : ecart non significatif, +1 % au lieu de +6 % sur les 3 derniers mois |
| Risque 25 % au lieu de 15 % | 0,56 | non : pire baisse -33 % |
| Risque 35 % au lieu de 15 % | 0,53 | non : pire baisse -46 % |
| Tendance 4 h avec stop suiveur (inspiree d'AdaptiveTrend) | - | non : les 6 reglages perdent apres frais depuis 2024 |

Scripts : `research/s4.py`, `s5.py`, `s6.py`. Le modele n'est donc pas change. Corrections du bot : sortie des contrats dont le retrait est annonce, passages demandes toutes les 30 minutes au lieu de 2 h.
