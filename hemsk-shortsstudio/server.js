const express = require("express");
const multer = require("multer");
const cron = require("node-cron");
const { spawn, execFile } = require("child_process");
const fs = require("fs");
const path = require("path");

const app = express();
const PORT = process.env.PORT || 20135;
const DATA_DIR = process.env.DATA_DIR || "/app/data";
const HOME_DIR = process.env.HOME || path.join(DATA_DIR, "home");
const OPENCODE_CONFIG_DIR = path.join(HOME_DIR, ".config", "opencode");

for (const sub of ["topics", "audio", "output", "projects"]) {
  fs.mkdirSync(path.join(DATA_DIR, sub), { recursive: true });
}
fs.mkdirSync(OPENCODE_CONFIG_DIR, { recursive: true });

app.use(express.json({ limit: "2mb" }));
app.use(express.static(path.join(__dirname, "public")));
app.use("/downloads", express.static(path.join(DATA_DIR, "output")));

const upload = multer({ dest: path.join(DATA_DIR, "audio") });

app.get("/api/health", (req, res) => {
  res.json({ ok: true, service: "hemsk-shortsstudio" });
});

function runTopicScraper() {
  return new Promise((resolve, reject) => {
    execFile("python3", [path.join(__dirname, "scripts", "fetch_topics.py")], { env: process.env }, (err, stdout) => {
      if (err) return reject(err);
      console.log(stdout.trim());
      resolve();
    });
  });
}

cron.schedule("0 6 * * *", () => {
  runTopicScraper().catch(() => {});
});

const topicsFile = path.join(DATA_DIR, "topics", "today.json");
if (!fs.existsSync(topicsFile)) {
  runTopicScraper().catch(() => {});
}

app.get("/api/topics", async (req, res) => {
  try {
    if (!fs.existsSync(topicsFile)) await runTopicScraper();
    res.json(JSON.parse(fs.readFileSync(topicsFile, "utf-8")));
  } catch (err) {
    res.status(500).json({ error: err.message, topics: [] });
  }
});

app.post("/api/topics/refresh", async (req, res) => {
  try {
    await runTopicScraper();
    res.json(JSON.parse(fs.readFileSync(topicsFile, "utf-8")));
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

async function fetchReadme(repoUrl) {
  try {
    if (!repoUrl.includes("github.com/")) return "";
    const slug = repoUrl.split("github.com/")[1].replace(/\/$/, "");
    for (const branch of ["main", "master"]) {
      const resp = await fetch(`https://raw.githubusercontent.com/${slug}/${branch}/README.md`);
      if (resp.ok) return (await resp.text()).slice(0, 6000);
    }
  } catch (_) {}
  return "";
}

app.post("/api/script", async (req, res) => {
  const { id, title, url, description } = req.body;
  if (!id || !title) return res.status(400).json({ error: "Missing topic id or title" });

  const slug = id.replace(/[^a-zA-Z0-9_-]/g, "-");
  const projectDir = path.join(DATA_DIR, "projects", slug);
  fs.mkdirSync(projectDir, { recursive: true });

  const readme = await fetchReadme(url || "");
  const prompt = [
    `Create a 30-second YouTube Shorts / Instagram Reels script in natural Tanglish (Romanized Tamil + English tech terms) for Tamil developers.`,
    `Topic: ${title}`,
    `URL: ${url || "N/A"}`,
    `Summary: ${description || ""}`,
    readme ? `README excerpt:\n${readme}` : "",
    `Return ONLY valid JSON with this exact schema (no markdown fences):`,
    `{ "title": "Catchy Short Title", "caption": "Caption + 5 hashtags", "beats": [ { "time": "0:00-0:04", "tanglish_line": "...", "on_screen_visual": "..." } ] }`,
  ].join("\n\n");

  execFile("opencode", ["run", prompt], { timeout: 120000, maxBuffer: 1024 * 1024 * 5, env: process.env }, (err, stdout, stderr) => {
    if (err) return res.status(500).json({ error: `OpenCode error: ${stderr || err.message}` });
    try {
      const jsonMatch = stdout.match(/\{[\s\S]*\}/);
      const parsed = JSON.parse(jsonMatch ? jsonMatch[0] : stdout);
      parsed.slug = slug;
      parsed.source_url = url;
      fs.writeFileSync(path.join(projectDir, "script.json"), JSON.stringify(parsed, null, 2));
      fs.writeFileSync(path.join(projectDir, "status.json"), JSON.stringify({ status: "script_ready", detail: "Waiting for your voiceover" }));
      res.json(parsed);
    } catch (parseErr) {
      res.status(500).json({ error: "Failed to parse OpenCode JSON output", raw: stdout });
    }
  });
});

app.post("/api/upload-audio/:slug", upload.single("audio"), (req, res) => {
  const slug = req.params.slug.replace(/[^a-zA-Z0-9_-]/g, "-");
  if (!req.file) return res.status(400).json({ error: "No audio file uploaded" });

  const projectDir = path.join(DATA_DIR, "projects", slug);
  fs.mkdirSync(projectDir, { recursive: true });
  const ext = path.extname(req.file.originalname) || ".m4a";
  const destAudio = path.join(projectDir, `voice${ext}`);
  fs.renameSync(req.file.path, destAudio);

  fs.writeFileSync(path.join(projectDir, "status.json"), JSON.stringify({ status: "queued", detail: "Starting rust-motion render..." }));

  const logStream = fs.openSync(path.join(projectDir, "render.log"), "a");
  const child = spawn("python3", [path.join(__dirname, "scripts", "render_pipeline.py"), slug, destAudio], {
    detached: true,
    stdio: ["ignore", logStream, logStream],
    env: process.env,
  });
  child.unref();

  res.json({ ok: true, slug, message: "Audio uploaded. Rendering with rust-motion in background." });
});

app.get("/api/projects", (req, res) => {
  const projectsDir = path.join(DATA_DIR, "projects");
  const list = [];
  for (const slug of fs.readdirSync(projectsDir)) {
    const pDir = path.join(projectsDir, slug);
    if (!fs.statSync(pDir).isDirectory()) continue;
    const statusPath = path.join(pDir, "status.json");
    const scriptPath = path.join(pDir, "script.json");
    const status = fs.existsSync(statusPath) ? JSON.parse(fs.readFileSync(statusPath, "utf-8")) : { status: "unknown" };
    const script = fs.existsSync(scriptPath) ? JSON.parse(fs.readFileSync(scriptPath, "utf-8")) : {};
    list.push({ slug, title: script.title || slug, caption: script.caption || "", ...status });
  }
  res.json({ projects: list.reverse() });
});

app.get("/api/opencode/status", (req, res) => {
  const hasConfig = fs.existsSync(path.join(OPENCODE_CONFIG_DIR, "opencode.json"));
  execFile("opencode", ["--version"], { env: process.env }, (err, stdout) => {
    res.json({ installed: !err, version: err ? null : stdout.trim(), hasConfig });
  });
});

app.post("/api/opencode/config", (req, res) => {
  const { model, providerApiKey, providerBaseUrl } = req.body;
  const cfg = { model: model || "opencode/deepseek-v4.1-flash-free" };
  if (providerApiKey || providerBaseUrl) {
    cfg.provider = {
      custom: {
        ...(providerApiKey ? { apiKey: providerApiKey } : {}),
        ...(providerBaseUrl ? { baseURL: providerBaseUrl } : {}),
      },
    };
  }
  fs.writeFileSync(path.join(OPENCODE_CONFIG_DIR, "opencode.json"), JSON.stringify(cfg, null, 2));
  res.json({ ok: true, saved: cfg });
});

app.listen(PORT, () => console.log(`hemsk-shortsstudio running on port ${PORT}`));
