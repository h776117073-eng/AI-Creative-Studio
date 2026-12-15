# Temporary Google Flow Chromium session

This repository workflow starts a disposable Ubuntu desktop with Chromium, noVNC and a temporary Cloudflare Quick Tunnel.

## Start

1. Open the **Actions** tab.
2. Select **Temporary Flow Chromium Session**.
3. Click **Run workflow**.
4. Enter an 8-character letters/digits VNC password and choose 15–180 minutes.
5. Open the `TEMPORARY_BROWSER_URL` shown in the run log.
6. Enter the same VNC password in noVNC. Google Flow will already be open.

## Security and limitations

- Use a unique temporary password. Do not reuse a Google password.
- The VNC service requires that password. The tunnel URL is temporary and anyone who knows it can reach the VNC login prompt.
- Do not share the Actions run log or tunnel URL publicly while the session is active.
- Sign in only in the browser window. Never paste passwords, cookies, or browser profile files into repository files, workflow inputs, or chat.
- The runner and browser profile are disposable. Google sign-in state is deleted when the job ends; this workflow does not export cookies or storage state.
- GitHub-hosted runner IPs may trigger additional Google verification or be blocked by Google.
- Stop the job from the Actions page when finished. It also stops automatically at the selected duration.

This is a temporary interactive desktop, not a persistent VPS.
