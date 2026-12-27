# Banda Odds Desk

Live paper prediction-market bot for predicted-predictions-week-01 on
predicted.gg. `bot.py` buys a diversified basket of near-certain
prediction contracts with resting limit orders at per-contract price
ceilings (the venue serves no quotes), caps each contract at 1-2.2% of
equity with cluster and gross caps, steps ceilings up slowly while
unfilled, deploys in daily tranches, and guards with a mark-collapse
stop, a daily-loss halt, and a drawdown halt. Orders are tagged
`mf1.<commit8>.<n>` from a persistent counter. `bind.py` places the
resting bind order and writes `PREDICTED.json`; `main.py` copies that
receipt in the offline sandbox. Secrets live outside the repo in a
0600 JSON file.
