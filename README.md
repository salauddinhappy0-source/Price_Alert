# Price Alert Bot

Telegram crypto price alert bot.

- BTC 500 barle ba komle alert
- ETH 25 barle ba komle alert
- Nije price set kore level alert (jemon ETH 1605)
- Jekono coin select kora jay

## Command

```
/watch BTC 500     BTC 500 barle/komle bar bar alert
/watch ETH 25      ETH 25 barle/komle bar bar alert
/watch SOL 5       jekono coin, jekono step
/alert ETH 1605    ETH 1605 gele ekbar alert
/price ETH         ekhonkar price
/alerts            sob alert list
/stop ETH          ETH-er alert bondho
/stopall           sob alert bondho
```

## Deploy (Railway)

1. Telegram-e **@BotFather** kholo, `/newbot` dao, bot-er name ar username dao.
   BotFather ekta **token** dibe. Token karo sathe share korba na, chat-e pathaba na.
2. Ei folder-er file gula GitHub-e ekta notun repo te upload koro
   (`bot.py`, `requirements.txt`, `Procfile`, `railway.json`, `README.md`).
   `.env` file upload korba na.
3. Railway-te **New Project → Deploy from GitHub repo** diye repo ta select koro.
4. Railway project-e **Variables** tab-e giye 2 ta variable bosao:
   - `TELEGRAM_BOT_TOKEN` = BotFather-er token
   - `OWNER_CHAT_ID` = tomar Telegram chat id
     (nijer id jante @userinfobot-e message dao)
5. Deploy shesh hole Telegram-e nijer bot khule `/start` dao.

`OWNER_CHAT_ID` bosale bot prothombar chalu holei tomar jonno
BTC 500 step, ETH 25 step ar ETH 1605 level alert set thakbe.

## Note

- Price ashe CoinGecko free API theke, proti 60 second-e check hoy.
- Alert gula `alerts.json` file-e save thake. Railway redeploy hole file
  muche jete pare, tokhon `/watch` ar `/alert` diye abar set korte hobe.
- Token shudhu Railway Variables-e thakbe, code-e na.
