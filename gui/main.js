const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');
const { execFileSync } = require('child_process');
const fs = require('fs');
const dns = require('dns');
const os = require('os');

// Linux transparency - must be before app.whenReady
if (process.platform === 'linux') {
  app.commandLine.appendSwitch('no-sandbox');
  app.commandLine.appendSwitch('enable-transparent-visuals');
  app.commandLine.appendSwitch('disable-gpu-compositing');
}

const DATA_DIR = path.join(os.homedir(), '.tokenguard');
const CLAUDE_PROJECTS = path.join(os.homedir(), '.claude', 'projects');
const CONFIG_PATH = path.join(DATA_DIR, 'config.json');

let mainWindow;

// Session parse cache: avoid re-reading 50MB files every 5s
const sessionCache = new Map(); // filepath -> { mtime, stats }

// ============================
// CONFIG
// ============================
function loadConfig() {
  try {
    const raw = fs.readFileSync(CONFIG_PATH, 'utf8');
    const parsed = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
      return getDefaultConfig();
    }
    // Merge defaults so partial configs (missing ai_endpoints, allowlist_patterns)
    // don't leave the GUI with undefined fields — mirrors Python's {**DEFAULT_CONFIG, **user_config}.
    return { ...getDefaultConfig(), ...parsed };
  } catch {
    return getDefaultConfig();
  }
}

function getDefaultConfig() {
  return {
    ai_endpoints: [
      'api.anthropic.com', 'api.openai.com', 'generativelanguage.googleapis.com',
      'api.x.ai', 'api.z.ai', 'api.moonshot.ai', 'api.minimaxi.chat',
      'grok.com', 'openrouter.ai', 'api.deepseek.com', 'api.together.xyz',
      'api.groq.com', 'api.mistral.ai', 'api.cohere.ai',
    ],
    allowlist_patterns: [
      { process: 'claude', note: 'Claude Code CLI' },
      { process: 'bun', cmdline: 'cli.js', note: 'Claude Code via bun' },
      { cmdline: 'anthropic-gateway', note: 'Local AI proxy' },
      { cmdline: 'nero', note: 'NERO agent pool' },
      { cmdline: 'workspace-mcp', note: 'Google Workspace MCP' },
      { cmdline: 'mcp-server', note: 'MCP server' },
      { cmdline: 'searxng', note: 'SearXNG search' },
      { process: 'electron', cmdline: 'list-forge', note: 'ListForge app' },
    ],
  };
}

// ============================
// DNS RESOLUTION
// ============================
const ipToHost = {};
async function resolveEndpoints(endpoints) {
  for (const host of endpoints) {
    try {
      const addrs = await dns.promises.resolve4(host);
      for (const ip of addrs) ipToHost[ip] = host;
    } catch {}
  }
}

function isAllowed(proc, cmdline, allowlist) {
  const p = (proc || '').toLowerCase();
  const c = (cmdline || '').toLowerCase();
  for (const rule of allowlist) {
    const pm = (rule.process || '').toLowerCase();
    const cm = (rule.cmdline || '').toLowerCase();
    if (pm && p.includes(pm)) {
      if (cm) { if (c.includes(cm)) return { allowed: true, note: rule.note || '' }; }
      else return { allowed: true, note: rule.note || '' };
    } else if (cm && c.includes(cm)) {
      return { allowed: true, note: rule.note || '' };
    }
  }
  return { allowed: false, note: '' };
}

// ============================
// CONNECTIONS (ss -tnpi) + ALERT LOGGING
// ============================
// Key: "pid:processName" — PID alone is insufficient because PIDs are reused.
// Using pid+processName ensures a new process that recycles a PID triggers a
// fresh alert rather than being silently suppressed.
const seenAlertKeys = new Set();

// Hostname validation: only allow safe characters (letters, digits, dots, hyphens).
const SAFE_HOSTNAME_RE = /^[a-zA-Z0-9][a-zA-Z0-9.\-]{0,253}[a-zA-Z0-9]$/;

function refreshDns() {
  // Re-resolve on every scan to catch IP changes.
  // SECURITY: uses execFileSync (no shell) to prevent command injection
  // from user-editable config values.
  const config = loadConfig();
  const endpoints = Array.isArray(config.ai_endpoints) ? config.ai_endpoints : [];
  const safeHosts = endpoints.filter(h => typeof h === 'string' && SAFE_HOSTNAME_RE.test(h));
  if (safeHosts.length === 0) return;

  try {
    const out = execFileSync('getent', ['ahostsv4', ...safeHosts], {
      encoding: 'utf8',
      timeout: 5000,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    for (const line of out.split('\n')) {
      const parts = line.trim().split(/\s+/);
      if (parts.length >= 3 && parts[1] === 'STREAM') {
        const ip = parts[0];
        const host = parts[2];
        if (host && ip) ipToHost[ip] = host;
      }
    }
  } catch { /* getent may fail on unknown hosts - non-fatal */ }
}

function logAlert(conn) {
  const logPath = path.join(DATA_DIR, 'connections.jsonl');
  const entry = {
    ts: new Date().toISOString(),
    alert: true,
    remote_host: conn.host,
    remote_ip: conn.ip,
    remote_port: conn.port,
    local_port: conn.localPort,
    pid: conn.pid,
    process: conn.process,
    cmdline: conn.cmdline,
    user: os.userInfo().username,
  };
  try { fs.mkdirSync(DATA_DIR, { recursive: true }); } catch {}
  try { fs.appendFileSync(logPath, JSON.stringify(entry) + '\n'); } catch {}
}

function getConnections() {
  const config = loadConfig();
  const connections = [];

  // Refresh DNS every scan
  refreshDns();

  try {
    const out = execFileSync('ss', ['-tnpi', 'state', 'established'], { encoding: 'utf8', timeout: 5000 });
    const lines = out.split('\n');

    // Parse into connection+info pairs
    let i = 1; // skip header
    while (i < lines.length) {
      const connLine = lines[i];
      if (!connLine.trim()) { i++; continue; }

      // Skip info lines (tab or space indented)
      if (connLine[0] === '\t' || connLine[0] === ' ') { i++; continue; }

      const parts = connLine.trim().split(/\s+/);
      if (parts.length < 4) { i++; continue; }

      const remote = parts[3];
      if (!remote || !remote.includes(':')) { i++; continue; }

      const lastColon = remote.lastIndexOf(':');
      const remoteIp = remote.slice(0, lastColon).replace(/[\[\]]/g, '');
      const remotePort = parseInt(remote.slice(lastColon + 1));

      const local = parts[2];
      const localLastColon = local.lastIndexOf(':');
      const localPort = parseInt(local.slice(localLastColon + 1));

      // Read the next line for TCP info (always tab-indented)
      let bytesSent = 0, bytesRecv = 0, rtt = 0, deliveryRate = 0;
      if (i + 1 < lines.length && (lines[i + 1][0] === '\t' || lines[i + 1][0] === ' ')) {
        const infoLine = lines[i + 1];
        const bsMatch = infoLine.match(/bytes_sent:(\d+)/);
        const brMatch = infoLine.match(/bytes_received:(\d+)/);
        const rttMatch = infoLine.match(/rtt:([\d.]+)/);
        const drMatch = infoLine.match(/delivery_rate\s+(\d+)/);
        if (bsMatch) bytesSent = parseInt(bsMatch[1]);
        if (brMatch) bytesRecv = parseInt(brMatch[1]);
        if (rttMatch) rtt = parseFloat(rttMatch[1]);
        if (drMatch) deliveryRate = parseInt(drMatch[1]);
        i++; // consumed info line
      }

      i++; // advance to next connection line

      // Only care about AI endpoints
      if (!ipToHost[remoteIp]) continue;

      // Get process info
      let pid = 0, procName = '', cmdline = '';
      const procInfo = parts.slice(4).join(' ');
      const pidMatch = procInfo.match(/pid=(\d+)/);
      if (pidMatch) {
        pid = parseInt(pidMatch[1]);
        // SECURITY: validate PID is a positive integer before /proc access
        if (Number.isInteger(pid) && pid > 0) {
          try { procName = fs.readFileSync(`/proc/${pid}/comm`, 'utf8').trim(); } catch {}
          try { cmdline = fs.readFileSync(`/proc/${pid}/cmdline`, 'utf8').replace(/\0/g, ' ').trim().slice(0, 200); } catch {}
        }
      }

      const { allowed, note } = isAllowed(procName, cmdline, config.allowlist_patterns);

      const conn = {
        host: ipToHost[remoteIp], ip: remoteIp, port: remotePort,
        localPort, pid, process: procName, cmdline,
        allowed, note, bytesSent, bytesRecv, rtt, deliveryRate,
      };

      connections.push(conn);

      // LOG ALERTS to disk so they persist.
      // Key on pid+processName: PIDs are recycled, so a bare pid key would
      // suppress alerts from a new process that reused an old PID.
      const alertKey = `${pid}:${procName}`;
      if (!allowed && !seenAlertKeys.has(alertKey)) {
        seenAlertKeys.add(alertKey);
        logAlert(conn);
      }
    }
  } catch (_e) {
    // ss command failure is non-fatal (may lack permissions or not be installed)
    console.error('TokenGuard: failed to read connections via ss:', _e?.message || _e);
  }

  return connections;
}

// ============================
// PROCESSES (ps aux)
// ============================
const AI_PATTERNS = [
  { match: /\bclaude\b/i, type: 'claude' },
  { match: /\bbun\b.*cli\.js/i, type: 'claude' },
  { match: /workspace-mcp|zai-mcp|mcp-server|searxng.*mcp|playwright.*mcp/i, type: 'mcp' },
  { match: /\bnero\b.*index\.ts/i, type: 'infrastructure' },
  { match: /claude-proxy|anthropic-gateway/i, type: 'infrastructure' },
  { match: /voice-daemon|claude-talk/i, type: 'infrastructure' },
  { match: /tokenguard/i, type: 'infrastructure' },
];

/** Shared helper: run `ps aux --no-headers` without a shell. */
function _psAux() {
  return execFileSync('ps', ['aux', '--no-headers'], { encoding: 'utf8', timeout: 5000 });
}

function getProcesses() {
  const processes = [];
  try {
    const out = _psAux();
    for (const line of out.split('\n')) {
      if (!line.trim()) continue;
      const parts = line.trim().split(/\s+/);
      if (parts.length < 11) continue;

      const cmd = parts.slice(10).join(' ');
      let type = null;
      for (const pat of AI_PATTERNS) {
        if (pat.match.test(cmd) || pat.match.test(parts[10])) {
          type = pat.type;
          break;
        }
      }
      if (!type) continue;

      processes.push({
        pid: parseInt(parts[1]),
        name: path.basename(parts[10]).slice(0, 20),
        cmdline: cmd.slice(0, 150),
        cpu: parseFloat(parts[2]),
        mem: parseFloat(parts[3]),
        rss: parseInt(parts[5]),
        tty: parts[6],
        state: parts[7],
        started: parts[8],
        type,
        active: parseFloat(parts[2]) > 0.5,
      });
    }
  } catch (_e) {
    console.error('TokenGuard: process listing error:', _e?.message || _e);
  }

  // Dedupe by PID
  const seen = new Set();
  return processes.filter(p => {
    if (seen.has(p.pid)) return false;
    seen.add(p.pid);
    return true;
  });
}

// ============================
// MODEL → PROVIDER MAPPING
// ============================
function modelToProvider(model) {
  if (!model) return 'Unknown';
  const m = model.toLowerCase();
  if (m.startsWith('claude-') || m === '<synthetic>') return 'Anthropic';
  if (m.startsWith('gpt-') || m.startsWith('o1-') || m.startsWith('o3-') || m.startsWith('o4-') || m.startsWith('chatgpt-')) return 'OpenAI';
  if (m.startsWith('gemini-')) return 'Google';
  if (m.startsWith('glm-')) return 'Z.AI';
  if (m.startsWith('grok-')) return 'xAI';
  if (m.startsWith('deepseek-')) return 'DeepSeek';
  if (m.startsWith('moonshot-') || m.startsWith('kimi-')) return 'Moonshot';
  if (m.startsWith('mistral-') || m.startsWith('devstral-')) return 'Mistral';
  if (m.startsWith('llama-')) return 'Meta';
  return 'Other';
}

// ============================
// COST CALCULATION
// ============================
const PRICING = {
  'claude-opus-4-6': { input: 15, output: 75, cacheRead: 1.5 },
  'claude-opus-4-0': { input: 15, output: 75, cacheRead: 1.5 },
  'claude-sonnet-4-6': { input: 3, output: 15, cacheRead: 0.3 },
  'claude-sonnet-4-5': { input: 3, output: 15, cacheRead: 0.3 },
  'claude-sonnet-4-0': { input: 3, output: 15, cacheRead: 0.3 },
  'claude-haiku-4-5': { input: 0.25, output: 1.25, cacheRead: 0.025 },
};
const DEFAULT_PRICE = { input: 3, output: 15, cacheRead: 0.3 };

function calcCost(model, inp, out, cc, cr) {
  const r = PRICING[model] || DEFAULT_PRICE;
  return ((inp + cc) * r.input + out * r.output + cr * r.cacheRead) / 1_000_000;
}

// ============================
// SESSION ANALYSIS
// ============================
function getSessionStats() {
  const stats = {
    totalSessions: 0, totalTokens: 0, totalCost: 0,
    recentSessions: [], byProvider: {},
  };

  try {
    const projectDirs = fs.readdirSync(CLAUDE_PROJECTS);
    const allFiles = [];
    for (const dir of projectDirs) {
      const full = path.join(CLAUDE_PROJECTS, dir);
      try { if (!fs.statSync(full).isDirectory()) continue; } catch { continue; }
      try {
        const files = fs.readdirSync(full).filter(f => f.endsWith('.jsonl'));
        for (const f of files) allFiles.push(path.join(full, f));
      } catch { continue; }
    }
    // Pre-stat each file once so the sort comparator is pure and deterministic.
    // Stat failures are treated as mtime=0 (sorts to end).
    const mtimeMap = new Map();
    for (const f of allFiles) {
      try { mtimeMap.set(f, fs.statSync(f).mtimeMs); } catch { mtimeMap.set(f, 0); }
    }
    allFiles.sort((a, b) => (mtimeMap.get(b) || 0) - (mtimeMap.get(a) || 0));
    stats.totalSessions = allFiles.length;

    const now = Date.now();

    for (const file of allFiles.slice(0, 30)) {
      // Reuse the mtime already fetched during pre-sort to avoid a redundant stat syscall.
      const fileMtime = mtimeMap.get(file);
      if (fileMtime === undefined || fileMtime === 0) continue;
      // Construct a minimal stat-like object for cache comparison.
      const fileStat = { mtimeMs: fileMtime };

      // Cache check
      const cached = sessionCache.get(file);
      if (cached && cached.mtime === fileStat.mtimeMs) {
        const s = cached.stats;
        stats.totalTokens += s.tokens;
        stats.totalCost += s.cost;
        stats.recentSessions.push({ ...s, active: (now - fileStat.mtimeMs) < 30000 });
        // Merge provider data
        for (const [prov, data] of Object.entries(s.providerData || {})) {
          if (!stats.byProvider[prov]) stats.byProvider[prov] = { input: 0, output: 0, cacheCreate: 0, cacheRead: 0 };
          stats.byProvider[prov].input += data.input;
          stats.byProvider[prov].output += data.output;
          stats.byProvider[prov].cacheCreate += data.cacheCreate;
          stats.byProvider[prov].cacheRead += data.cacheRead;
        }
        continue;
      }

      // Parse fresh
      let inp = 0, out = 0, cc = 0, cr = 0, turns = 0, cost = 0;
      const models = {};
      const providerData = {};
      let firstTs = '', lastTs = '';

      try {
        const content = fs.readFileSync(file, 'utf8');
        for (const line of content.split('\n')) {
          if (!line.trim()) continue;
          try {
            const obj = JSON.parse(line);
            if (obj.type !== 'assistant') continue;
            const usage = obj.message?.usage;
            if (!usage) continue;

            const mi = usage.input_tokens || 0;
            const mo = usage.output_tokens || 0;
            const mcc = usage.cache_creation_input_tokens || 0;
            const mcr = usage.cache_read_input_tokens || 0;
            const model = obj.message?.model || 'unknown';
            const ts = obj.timestamp || '';

            inp += mi; out += mo; cc += mcc; cr += mcr;
            turns++;
            models[model] = (models[model] || 0) + mi + mo + mcc;
            cost += calcCost(model, mi, mo, mcc, mcr);

            if (!firstTs || ts < firstTs) firstTs = ts;
            if (ts > lastTs) lastTs = ts;

            const prov = modelToProvider(model);
            if (!providerData[prov]) providerData[prov] = { input: 0, output: 0, cacheCreate: 0, cacheRead: 0 };
            providerData[prov].input += mi;
            providerData[prov].output += mo;
            providerData[prov].cacheCreate += mcc;
            providerData[prov].cacheRead += mcr;
          } catch {}
        }
      } catch { continue; }

      const tokens = inp + out + cc;
      if (tokens === 0) continue;

      let duration = 0;
      if (firstTs && lastTs) {
        try { duration = new Date(lastTs).getTime() - new Date(firstTs).getTime(); } catch {}
      }

      const topModel = Object.entries(models).sort((a, b) => b[1] - a[1])[0]?.[0] || 'unknown';
      const sessionData = {
        id: path.basename(file, '.jsonl'),
        tokens, inputTokens: inp, outputTokens: out,
        cacheCreate: cc, cacheRead: cr,
        turns, model: topModel, mtime: fileStat.mtimeMs,
        duration, cost, providerData,
      };

      // Cache it
      sessionCache.set(file, { mtime: fileStat.mtimeMs, stats: sessionData });

      stats.totalTokens += tokens;
      stats.totalCost += cost;
      stats.recentSessions.push({ ...sessionData, active: (now - fileStat.mtimeMs) < 30000 });

      for (const [prov, data] of Object.entries(providerData)) {
        if (!stats.byProvider[prov]) stats.byProvider[prov] = { input: 0, output: 0, cacheCreate: 0, cacheRead: 0 };
        stats.byProvider[prov].input += data.input;
        stats.byProvider[prov].output += data.output;
        stats.byProvider[prov].cacheCreate += data.cacheCreate;
        stats.byProvider[prov].cacheRead += data.cacheRead;
      }
    }
  } catch (_e) {
    console.error('TokenGuard: session stats error:', _e?.message || _e);
  }

  return stats;
}

// ============================
// ALERTS & KILLS
// ============================
function loadJsonlTail(filePath, max = 50, filterFn = null) {
  const entries = [];
  try {
    const content = fs.readFileSync(filePath, 'utf8');
    const lines = content.trim().split('\n').slice(-500);
    for (const line of lines) {
      try {
        const entry = JSON.parse(line);
        if (!filterFn || filterFn(entry)) entries.push(entry);
      } catch {}
    }
  } catch {}
  return entries.slice(-max);
}

function getAlertLog() {
  return loadJsonlTail(path.join(DATA_DIR, 'connections.jsonl'), 50, e => e.alert);
}

function getKillLog() {
  return loadJsonlTail(path.join(DATA_DIR, 'kills.jsonl'), 20);
}

// ============================
// PROXY STATUS
// ============================
function getProxyStatus() {
  try {
    const out = _psAux();
    for (const line of out.split('\n')) {
      if (line.includes('anthropic-gateway')) {
        const parts = line.trim().split(/\s+/);
        return {
          running: true,
          pid: parseInt(parts[1]),
          cpu: parseFloat(parts[2]),
          rss: parseInt(parts[5]),
          started: parts[8],
          uptime: parts[9],
          port: 17870,
        };
      }
    }
  } catch (_e) {
    // ps aux failure is non-fatal
  }
  return { running: false, pid: 0, port: 17870 };
}

// ============================
// WINDOW
// ============================
function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440, height: 920,
    minWidth: 1000, minHeight: 600,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    hasShadow: false,
    resizable: true,
    roundedCorners: true,
    show: false,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js'),
      sandbox: false,
    },
  });
  mainWindow.loadFile(path.join(__dirname, 'index.html'));

  // Electron v35+ regression: transparent+frameless windows can show a grey
  // DWM title-bar remnant and compositing artifacts.  Re-asserting the fully-
  // transparent background on blur/focus/show forces the compositor to clear.
  const reassertTransparency = () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setBackgroundColor('#00000000');
    }
  };
  mainWindow.on('blur', reassertTransparency);
  mainWindow.on('focus', reassertTransparency);
  mainWindow.on('maximize', reassertTransparency);
  mainWindow.on('unmaximize', reassertTransparency);

  mainWindow.once('ready-to-show', () => {
    reassertTransparency();
    mainWindow.show();
    // One more tick after show to catch late compositor paints
    setTimeout(reassertTransparency, 50);
  });
  mainWindow.on('closed', () => { mainWindow = null; });
}

app.on('ready', async () => {
  const config = loadConfig();
  await resolveEndpoints(Array.isArray(config.ai_endpoints) ? config.ai_endpoints : []);
  setTimeout(createWindow, 300);
});
app.on('window-all-closed', () => app.quit());

// ============================
// IPC
// ============================
ipcMain.handle('get-data', () => ({
  connections: getConnections(),
  processes: getProcesses(),
  sessions: getSessionStats(),
  alerts: getAlertLog(),
  kills: getKillLog(),
  proxy: getProxyStatus(),
  timestamp: new Date().toISOString(),
}));

ipcMain.handle('window-minimize', () => mainWindow?.minimize());
ipcMain.handle('window-maximize', () => {
  if (mainWindow?.isMaximized()) mainWindow.unmaximize();
  else mainWindow?.maximize();
});
ipcMain.handle('window-close', () => mainWindow?.close());
