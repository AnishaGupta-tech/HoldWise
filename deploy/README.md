# Running the demo

One container serves the web app and the API on sample data.

```bash
docker build -f deploy/Dockerfile -t inventory-desk .
docker run --rm -p 8000:8000 -e DEMO_PASSWORD='choose-a-long-one' -e COOKIE_SECURE=0 inventory-desk
```

Open http://localhost:8000 and sign in as `viewer`, `buyer` or `approver` with that password.

| Variable | Meaning |
|---|---|
| `DEMO_PASSWORD` | If set, creates the three demo users at start. At least 10 characters |
| `COOKIE_SECURE` | `1` (default in the image) sends the session cookie over HTTPS only. Use `0` for plain local HTTP |
| `FORWARDED_ALLOW_IPS` | Set to `*` only behind a host's own proxy, so failed sign-ins are counted per caller |
| `USERS_PATH`, `LEDGER_PATH` | SQLite files |

## Limits of the demo

- SQLite files live inside the container. Without a mounted disk, users, sessions and the decision ledger reset on every restart or redeploy.
- Run a single instance.
- Anyone with the demo password can record decisions as `approver`.
- `render.yaml` describes the service for Render. Set `DEMO_PASSWORD` in the dashboard, never in the repository.
