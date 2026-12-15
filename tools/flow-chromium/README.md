# Temporary Google Flow Chromium session

This workflow starts a disposable Ubuntu desktop with Chromium, noVNC, and a temporary Cloudflare Quick Tunnel. The noVNC page and its WebSocket endpoint are protected by nginx HTTP Basic Authentication.

## One-time setup

1. Open the repository **Settings**.
2. Go to **Secrets and variables → Actions**.
3. Create a repository secret named `FLOW_ACCESS_PASSWORD`.
4. Use a unique random password with at least 24 characters. Do not reuse your Google password.

## Start a session

1. Open the **Actions** tab.
2. Select **Temporary Flow Chromium Session**.
3. Click **Run workflow**.
4. Choose a duration from 15 to 180 minutes.
5. When the run starts, open its **Summary** and select **Open the protected browser session**.
6. At the browser's authentication prompt, enter username `flow` and the value stored in `FLOW_ACCESS_PASSWORD`.
7. The noVNC page opens the remote desktop. Google Flow is opened automatically in Chromium.

## Security notes

- The VNC server listens only on loopback and has no VNC-level password. It is not directly exposed to the internet.
- nginx protects both the noVNC page and its WebSocket connection with HTTP Basic Authentication.
- The authentication password is stored as a GitHub Actions repository secret, not as a workflow input or repository file.
- The temporary tunnel URL is still visible in the workflow summary and logs. Anyone with the URL will reach the authentication prompt, but cannot access the desktop without the secret.
- Do not share the secret, tunnel URL, screenshots containing account information, or active workflow logs.
- The browser profile is disposable and is deleted when the job ends. No cookies or storage state are exported.
- Google may request additional verification or block sign-in from GitHub-hosted runner IP addresses.
- Stop the workflow from the Actions page when finished. It also stops automatically at the selected duration.

This is a temporary interactive desktop, not a persistent VPS. The workflow provides manual remote-desktop access; it does not by itself give ChatGPT a direct computer-control connection.
