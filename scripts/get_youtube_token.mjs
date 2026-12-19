// One-time YouTube OAuth helper (Node 18+, no dependencies).
// Usage, from the repo folder in YOUR terminal:  node scripts/get_youtube_token.mjs path/to/client_secret.json
// It opens Google's consent page, then stores YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET and
// YOUTUBE_REFRESH_TOKEN as GitHub Actions secrets through the gh CLI. Nothing secret is printed.
import fs from "node:fs";
import http from "node:http";
import crypto from "node:crypto";
import { spawn, execFileSync } from "node:child_process";

const SCOPES = [
  "https://www.googleapis.com/auth/youtube.upload",
  "https://www.googleapis.com/auth/youtube.force-ssl",
];

const file = process.argv[2] || "client_secret.json";
const raw = JSON.parse(fs.readFileSync(file, "utf8"));
const client = raw.installed || raw.web;
if (!client?.client_id || !client?.client_secret) throw new Error(`${file} is not a Desktop OAuth client JSON`);

function setSecret(name, value) {
  execFileSync("gh", ["secret", "set", name], { input: value, stdio: ["pipe", "inherit", "inherit"] });
}

const state = crypto.randomBytes(16).toString("hex");
const verifier = crypto.randomBytes(48).toString("base64url");
const challenge = crypto.createHash("sha256").update(verifier).digest("base64url");

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://127.0.0.1");
  if (url.pathname !== "/callback") { res.writeHead(404).end(); return; }
  if (url.searchParams.get("state") !== state || !url.searchParams.get("code")) {
    res.writeHead(400).end("Invalid OAuth response."); server.close(); process.exitCode = 1; return;
  }
  try {
    const tokenRes = await fetch("https://oauth2.googleapis.com/token", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        code: url.searchParams.get("code"),
        client_id: client.client_id,
        client_secret: client.client_secret,
        redirect_uri: redirectUri,
        grant_type: "authorization_code",
        code_verifier: verifier,
      }),
    });
    const token = await tokenRes.json();
    if (!token.refresh_token) throw new Error(`No refresh token returned (${token.error || tokenRes.status})`);
    setSecret("YOUTUBE_CLIENT_ID", client.client_id);
    setSecret("YOUTUBE_CLIENT_SECRET", client.client_secret);
    setSecret("YOUTUBE_REFRESH_TOKEN", token.refresh_token);
    res.writeHead(200, { "content-type": "text/plain; charset=utf-8" }).end("Done. You can close this tab.");
    console.log("Saved YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET and YOUTUBE_REFRESH_TOKEN as GitHub secrets.");
    console.log("You can now delete the client_secret JSON file from your disk.");
  } catch (err) {
    res.writeHead(500).end("Failed, see the terminal.");
    console.error(err.message);
    process.exitCode = 1;
  } finally {
    server.close();
  }
});

let redirectUri;
server.listen(0, "127.0.0.1", () => {
  redirectUri = `http://127.0.0.1:${server.address().port}/callback`;
  const auth = new URL("https://accounts.google.com/o/oauth2/v2/auth");
  auth.search = new URLSearchParams({
    client_id: client.client_id,
    redirect_uri: redirectUri,
    response_type: "code",
    scope: SCOPES.join(" "),
    access_type: "offline",
    prompt: "consent",
    state,
    code_challenge: challenge,
    code_challenge_method: "S256",
  });
  console.log("Opening Google consent page. Sign in with the account that owns the new channel and pick that channel.");
  const opener = process.platform === "win32" ? ["rundll32", ["url.dll,FileProtocolHandler", auth.toString()]]
    : process.platform === "darwin" ? ["open", [auth.toString()]] : ["xdg-open", [auth.toString()]];
  console.log(`If no browser opens, visit:
${auth}`);
  spawn(opener[0], opener[1], { stdio: "ignore", detached: true }).unref();
});
