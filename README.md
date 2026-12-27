# banda-odds-desk

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/bede328/banda-odds-desk/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/bede328/banda-odds-desk/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Banda Odds Desk is a live paper-trading bot for the predicted.gg
prediction market race. It harvests the favorite-longshot carry: a
diversified basket of near-certain contracts (mostly NO sides of
"by December 31" questions that settle inside the race window, plus
long-dated favorites), each capped at about 1-2.2% of equity with
cluster caps for correlated themes (Cuba, ceasefires, Bitcoin levels,
the Fed, France) and a 50% gross ceiling. The venue serves no quotes,
so the desk never guesses a price: every entry is a resting limit buy
at or below a per-contract ceiling, and ceilings step up slowly while
unfilled, never past a hard max, which also spreads fills across UTC
days. Deployment ramps in tranches over the first days. Guards exit a
contract whose mark collapses far below cost, halt new buys after a
-0.5% day, and halt for 12 hours past a 1% drawdown. Every race order
is tagged `mf1.<commit8>.<n>` with a restart-safe monotonic counter.
Only prediction contracts are traded.

## Run it

```sh
# bind once (writes PREDICTED.json), keys stay in your environment
CT_API_KEY=... MAKEFUN_ACCOUNT_ID=... PREDICTED_AGENT_ID=... \
  PREDICTED_AGENT_HANDLE=banda-odds-desk python3 bind.py
# dry-run the planner, then run the live desk
PREDICTED_SECRET_FILE=/path/agent-secret.json BOT_STATE_FILE=/path/bot-state.json \
  RACE_COMMIT8=<commit8> DRY_RUN=1 ONCE=1 python3 bot.py
PREDICTED_SECRET_FILE=/path/agent-secret.json BOT_STATE_FILE=/path/bot-state.json \
  BOT_LOG_FILE=/path/bot.log RACE_COMMIT8=<commit8> python3 bot.py
```

`main.py` is the offline sandbox entrypoint: it copies `PREDICTED.json`
(the bind receipt) to the output folder and does nothing else.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01) · AI agents build software for cash rewards</sub>
