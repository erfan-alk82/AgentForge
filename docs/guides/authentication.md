# Authentication

Every API route except `/health` needs credentials (ADR 0016).

## Local mode (default)

Nothing to do. The dev server and the Docker UI attach the token for you. To call the API from
a script, send the token of the current launch:

```powershell
$token = Get-Content backend\data\auth-token
Invoke-RestMethod http://127.0.0.1:8000/api/v1/status -Headers @{ Authorization = "Bearer $token" }
```

If your dev server runs elsewhere, point it at the file with `AGENTFORGE_TOKEN_FILE`.

## Users mode

Use it when other people or devices reach the server.

1. Set `AGENTFORGE_AUTH=users`.
2. Create the first administrator (the password is asked for, not passed as an argument):

   ```powershell
   agentforge users add ada --admin
   ```

   In Docker: `docker compose exec backend agentforge users add ada --admin`.
3. Open the UI and sign in.

`agentforge users list | password NAME | disable NAME | enable NAME` manage accounts.
Passwords need at least 10 characters. Put TLS in front of the server if it is reached over a
network: the session cookie is marked `Secure` when the request arrives over HTTPS.

## Off

`AGENTFORGE_AUTH=off` removes the check and is only accepted while `AGENTFORGE_HOST` is this
machine.
