# Deploy checklist

- [ ] Bot created in @BotFather; token stored only in Vercel environment variables.
- [ ] Mini App created; HTTPS URL points to `https://YOUR-DOMAIN/miniapp/`.
- [ ] `BOT_USERNAME` and `MINI_APP_SHORT_NAME` match BotFather settings.
- [ ] Neon PostgreSQL created and `DATABASE_URL` configured.
- [ ] `admins.json` contains Telegram numeric user IDs, or `ADMIN_IDS` is configured.
- [ ] `WEBHOOK_SECRET` and `CRON_SECRET` are long random values.
- [ ] Project deployed to Vercel.
- [ ] `/api/health` returns `{"ok":true}`.
- [ ] Telegram webhook set to `https://YOUR-DOMAIN/api/webhook`.
- [ ] `getWebhookInfo` reports the correct URL and no persistent errors.
- [ ] Vercel Cron is enabled for the deployment and its schedule is supported by the selected plan.
- [ ] Mini App opened from a real group message on Android, iOS and Telegram Desktop.
- [ ] Test simultaneous joins, duplicate join, leave, first-three deadline promotion, `/shuffle`, and next-queue closure in a test group.
