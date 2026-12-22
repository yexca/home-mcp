// One file on purpose: there is no build step, and tests/webui.test.cjs evaluates only this script.

const PAGES = ["dashboard", "settings", "llm", "image", "localimage", "tts", "matrix", "printer"];

const MODULE_SWITCHES = {
  image: "IMAGE_MODULE_ENABLED",
  localimage: "LOCAL_IMAGE_MODULE_ENABLED",
  tts: "TTS_MODULE_ENABLED",
  matrix: "MATRIX_MODULE_ENABLED",
  printer: "PRINTER_MODULE_ENABLED",
};

const LAN_ACCESS_FIELD = "POLICY_LAN_OPEN_ACCESS";
const OPEN_CALLER_FIELD = "POLICY_UNAUTHENTICATED_CALLER";
const DEFAULT_OPEN_CALLER = "host_assistant";
const RESERVED_AGENT_NAMES = ["host_assistant", "role_default", "anonymous"];
const HIGH_RISK_TOOLS = ["matrix_send_text", "matrix_send_image", "matrix_send_audio", "printer_print_file"];

const WORKFLOWS = {
  sdxl: {
    label: "SDXL",
    path: "./config/comfyui/sdxl_text_to_image.example.json",
    defaults: {
      LOCAL_IMAGE_COMFYUI_CHECKPOINT: "your-checkpoint.safetensors",
      LOCAL_IMAGE_COMFYUI_UNET_NAME: "",
      LOCAL_IMAGE_COMFYUI_CLIP_NAME: "",
      LOCAL_IMAGE_COMFYUI_VAE_NAME: "",
    },
    fields: ["LOCAL_IMAGE_COMFYUI_CHECKPOINT"],
  },
  anima: {
    label: "Anima",
    path: "./config/comfyui/anima_text_to_image.example.json",
    defaults: {
      LOCAL_IMAGE_COMFYUI_CHECKPOINT: "",
      LOCAL_IMAGE_COMFYUI_UNET_NAME: "miaomiaoRealskin_anima10.safetensors",
      LOCAL_IMAGE_COMFYUI_CLIP_NAME: "miaomiaoRealskin_anima10_txt.safetensors",
      LOCAL_IMAGE_COMFYUI_VAE_NAME: "qwen_image_vae.safetensors",
    },
    fields: ["LOCAL_IMAGE_COMFYUI_UNET_NAME", "LOCAL_IMAGE_COMFYUI_CLIP_NAME", "LOCAL_IMAGE_COMFYUI_VAE_NAME"],
  },
  custom: {
    label: "Custom",
    path: "",
    defaults: {},
    fields: [
      "LOCAL_IMAGE_COMFYUI_CHECKPOINT",
      "LOCAL_IMAGE_COMFYUI_UNET_NAME",
      "LOCAL_IMAGE_COMFYUI_CLIP_NAME",
      "LOCAL_IMAGE_COMFYUI_VAE_NAME",
    ],
  },
};

// Fields without a settings_schema entry. `path` is the config path the backend uses in error messages.
const FIELD_META = {
  IMAGE_MODEL_ID: { label: "field.model", kind: "model", path: "modules.image.model_id" },
  IMAGE_TOTAL_TIMEOUT_SECONDS: { label: "field.totalTimeout", kind: "integer", path: "modules.image.total_timeout_seconds" },
  IMAGE_PROVIDER_TIMEOUT_SECONDS: { label: "field.providerTimeout", kind: "integer", path: "modules.image.openai_compatible.timeout_seconds" },
  IMAGE_MAX_DOWNLOAD_BYTES: { label: "field.maxDownloadBytes", kind: "integer", path: "modules.image.max_download_bytes" },

  LOCAL_IMAGE_COMFYUI_BASE_URL: { label: "field.comfyBaseUrl", kind: "url", placeholder: "http://127.0.0.1:8188", path: "modules.localimage.comfyui.base_url" },
  LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH: { label: "field.workflowPath", path: "modules.localimage.comfyui.workflow_path" },
  LOCAL_IMAGE_DEFAULT_SIZE: { label: "field.defaultSize", path: "modules.localimage.default_size" },
  LOCAL_IMAGE_DEFAULT_QUALITY: { label: "field.defaultQuality", path: "modules.localimage.default_quality" },
  LOCAL_IMAGE_DEFAULT_STYLE: { label: "field.defaultStyle", path: "modules.localimage.default_style" },
  LOCAL_IMAGE_DEFAULT_OUTPUT_FORMAT: { label: "field.defaultFormat", path: "modules.localimage.default_output_format" },
  LOCAL_IMAGE_COMFYUI_CHECKPOINT: { label: "Checkpoint", workflowModel: true },
  LOCAL_IMAGE_COMFYUI_UNET_NAME: { label: "UNet Name", workflowModel: true },
  LOCAL_IMAGE_COMFYUI_CLIP_NAME: { label: "CLIP Name", workflowModel: true },
  LOCAL_IMAGE_COMFYUI_VAE_NAME: { label: "VAE Name", workflowModel: true },
  LOCAL_IMAGE_COMFYUI_TIMEOUT_SECONDS: { label: "field.requestTimeout", kind: "integer", path: "modules.localimage.comfyui.timeout_seconds" },
  LOCAL_IMAGE_COMFYUI_POLL_INTERVAL_SECONDS: { label: "field.pollInterval", kind: "number", path: "modules.localimage.comfyui.poll_interval_seconds" },
  LOCAL_IMAGE_COMFYUI_MAX_WAIT_SECONDS: { label: "field.maxWait", kind: "integer", path: "modules.localimage.comfyui.max_wait_seconds" },

  TTS_LOCAL_HTTP_URL: { label: "field.localHttpUrl", kind: "url", path: "modules.tts.local_http.url" },
  TTS_API_KEY: { label: "field.apiKey", kind: "secret", path: "modules.tts.local_http.api_key" },
  TTS_TOTAL_TIMEOUT_SECONDS: { label: "field.totalTimeout", kind: "integer", path: "modules.tts.total_timeout_seconds" },
  TTS_PROVIDER_TIMEOUT_SECONDS: { label: "field.providerTimeout", kind: "integer", path: "modules.tts.local_http.timeout_seconds" },

  MATRIX_HOMESERVER: { label: "Homeserver", kind: "url", placeholder: "http://127.0.0.1:8008", path: "modules.matrix.homeserver" },
  MATRIX_TIMEOUT_SECONDS: { label: "field.timeout", kind: "integer", path: "modules.matrix.timeout_seconds" },
  MATRIX_MAX_TEXT_CHARS: { label: "field.maxTextChars", kind: "integer", path: "modules.matrix.max_text_chars" },

  PRINTER_BRIDGE_URL: { label: "field.bridgeUrl", kind: "url", path: "modules.printer.bridge_http.url" },
  PRINTER_BRIDGE_API_KEY: { label: "field.apiKey", kind: "secret", path: "modules.printer.bridge_http.api_key" },
  PRINTER_ALLOWED_PRINTERS: { label: "field.allowedPrinters", kind: "list", path: "modules.printer.allowed_printers" },
  PRINTER_MAX_COPIES: { label: "field.maxCopies", kind: "integer", path: "modules.printer.max_copies" },
  PRINTER_MAX_FILE_BYTES: { label: "field.maxFileBytes", kind: "integer", path: "modules.printer.max_file_bytes" },
  PRINTER_BRIDGE_TIMEOUT_SECONDS: { label: "field.bridgeTimeout", kind: "integer", path: "modules.printer.bridge_http.timeout_seconds" },
};

const MODULE_FIELDS = {
  image: ["IMAGE_MODEL_ID", "IMAGE_TOTAL_TIMEOUT_SECONDS", "IMAGE_PROVIDER_TIMEOUT_SECONDS", "IMAGE_MAX_DOWNLOAD_BYTES"],
  localimage: [
    "LOCAL_IMAGE_COMFYUI_BASE_URL",
    "LOCAL_IMAGE_COMFYUI_ALLOWED_HOSTS",
    "LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH",
    "LOCAL_IMAGE_DEFAULT_SIZE",
    "LOCAL_IMAGE_DEFAULT_QUALITY",
    "LOCAL_IMAGE_DEFAULT_STYLE",
    "LOCAL_IMAGE_DEFAULT_OUTPUT_FORMAT",
  ],
  tts: ["TTS_LOCAL_HTTP_URL", "TTS_API_KEY", "TTS_TOTAL_TIMEOUT_SECONDS", "TTS_PROVIDER_TIMEOUT_SECONDS"],
  matrix: ["MATRIX_HOMESERVER", "MATRIX_TIMEOUT_SECONDS", "MATRIX_MAX_TEXT_CHARS"],
  printer: [
    "PRINTER_BRIDGE_URL",
    "PRINTER_BRIDGE_API_KEY",
    "PRINTER_ALLOWED_PRINTERS",
    "PRINTER_MAX_COPIES",
    "PRINTER_MAX_FILE_BYTES",
    "PRINTER_BRIDGE_TIMEOUT_SECONDS",
  ],
};

const LOCAL_IMAGE_TIMEOUT_FIELDS = [
  "LOCAL_IMAGE_COMFYUI_TIMEOUT_SECONDS",
  "LOCAL_IMAGE_COMFYUI_POLL_INTERVAL_SECONDS",
  "LOCAL_IMAGE_COMFYUI_MAX_WAIT_SECONDS",
];

const MODULE_REQUIRED_FIELDS = {
  image: ["IMAGE_MODEL_ID"],
  localimage: MODULE_FIELDS.localimage,
  tts: ["TTS_LOCAL_HTTP_URL"],
  matrix: ["MATRIX_HOMESERVER"],
  printer: ["PRINTER_BRIDGE_URL", "PRINTER_ALLOWED_PRINTERS"],
};

// Backend messages that describe a field without naming it or its config path.
const ERROR_HINTS = [
  [/\bLOCAL_IMAGE_COMFYUI_ALLOWED_HOST\b/, "LOCAL_IMAGE_COMFYUI_ALLOWED_HOSTS"],
  [/image model for Remote Image|added model tagged image/i, "IMAGE_MODEL_ID"],
  [/^MATRIX access token/i, "MATRIX_ACCESS_TOKEN"],
  [/^allowed_printers\b/, "PRINTER_ALLOWED_PRINTERS"],
  [/unauthenticated caller/i, OPEN_CALLER_FIELD],
  [/^Image default size/, "IMAGE_DEFAULT_SIZE"],
  [/^Image edit total size/, "IMAGE_MAX_EDIT_TOTAL_IMAGE_BYTES"],
  [/^TTS speed/, "TTS_DEFAULT_SPEED"],
  [/^(Local image quality presets|Quality preset)/, "LOCAL_IMAGE_QUALITY_PRESETS"],
  [/^Style preset/, "LOCAL_IMAGE_STYLE_PRESETS"],
  [/^ComfyUI node mappings/, "LOCAL_IMAGE_COMFYUI_NODE_MAPPINGS"],
];

const STRINGS = {
  "zh-CN": {
    brandSubtitle: "gateway console",
    connected: "已连接",
    disconnected: "未连接",
    connect: "连接",
    adminToken: "登录密钥",
    adminTokenPlaceholder: "HOME_MCP_LOGIN_KEY 环境变量配置的密钥",
    themeSystem: "跟随系统",
    themeLight: "日间",
    themeDark: "夜间",
    reload: "重新载入",
    configuredReplace: "已配置，输入新值可覆盖",
    statusLoaded: "状态已载入。",
    loadFailed: "无法载入状态：{message}",
    sharedArtifactRead: "共享 artifact 读取",
    agentEnabled: "启用 agent",
    highRiskTools: "High-risk tools",
    remove: "删除",
    addAgentTitle: "添加 agent",
    existingConfig: "已有配置片段",
    newConfig: "新建配置",
    noAgentTitle: "还没有 agent",
    noAgentBody: "点击上方 + 输入名称后创建 Matrix agent 配置。",
    modules: {
      dashboard: { label: "Dashboard", title: "控制台", kicker: "Overview" },
      settings: { label: "全局设置", title: "额度与全局设置", kicker: "Limits & Settings" },
      llm: { label: "LLM 管理", title: "模型管理", kicker: "Providers & Models" },
      image: { label: "远程生图", title: "远程生图配置", kicker: "OpenAI-compatible" },
      localimage: { label: "本地生图", title: "本地生图配置", kicker: "ComfyUI" },
      tts: { label: "TTS", title: "TTS 配置", kicker: "Audio" },
      matrix: { label: "Matrix", title: "Matrix Agent 配置", kicker: "Messaging" },
      printer: { label: "打印机", title: "打印机配置", kicker: "Bridge" },
    },
    dashboard: {
      identityTitle: "身份与运行状态",
      identityDesc: "Dashboard 用来确认 WebUI 权限、服务状态和模块总开关。",
      service: "服务",
      address: "地址",
      webui: "WebUI",
      webuiOwned: "已接管部分字段",
      localConfig: "本地配置",
      agent: "Agent",
      agentCount: "{count} 个",
      moduleSwitches: "模块开关",
      moduleSwitchesDesc: "这里控制模块是否在重启后注册为 MCP 工具。",
      envTitle: "环境检测",
      envDesc: "已移除 Docker 检测，只保留本项目运行所需项目。",
    },
    module: {
      enabledDesc: "模块已开启，必填项会参与配置完整度检查。",
      disabledDesc: "模块关闭时会保留配置，但不会注册对应工具。",
      enabledReady: "配置可用",
      disabled: "未启用",
      missing: "{count} 项必填缺失",
    },
    localimage: {
      desc: "先选工作流，下面需要填写的模型字段会随选择变化。",
      modelFields: "{workflow} 模型字段",
      advanced: "高级超时设置",
    },
    matrix: {
      desc: "点击加号创建 agent。创建后再填写该 agent 的 Gateway Token 和 Matrix Token。",
    },
    field: {
      model: "模型",
      apiKey: "API Key",
      totalTimeout: "总超时秒数",
      providerTimeout: "Provider 超时秒数",
      maxDownloadBytes: "最大下载字节",
      comfyBaseUrl: "ComfyUI Base URL",
      workflowPath: "Workflow Path",
      defaultSize: "默认尺寸",
      defaultQuality: "默认质量",
      defaultStyle: "默认风格",
      defaultFormat: "默认格式",
      requestTimeout: "请求超时秒数",
      pollInterval: "轮询间隔秒数",
      maxWait: "最大等待秒数",
      localHttpUrl: "Local HTTP URL",
      timeout: "超时秒数",
      maxTextChars: "最大文本字符数",
      bridgeUrl: "Bridge URL",
      maxCopies: "最大份数",
      maxFileBytes: "最大文件字节",
      bridgeTimeout: "Bridge 超时秒数",
      allowedPrinters: "允许打印机",
    },
    empty: {
      title: "连接后显示配置",
      body: "输入环境变量配置的登录密钥后进入管理界面。",
    },
  },
  en: {
    brandSubtitle: "gateway console",
    connected: "Connected",
    disconnected: "Disconnected",
    connect: "Connect",
    adminToken: "Login key",
    adminTokenPlaceholder: "Key configured in HOME_MCP_LOGIN_KEY",
    themeSystem: "System",
    themeLight: "Light",
    themeDark: "Dark",
    reload: "Reload",
    configuredReplace: "Configured; type a new value to replace",
    statusLoaded: "Status loaded.",
    loadFailed: "Could not load status: {message}",
    sharedArtifactRead: "Shared artifact read",
    agentEnabled: "Enable agent",
    highRiskTools: "High-risk tools",
    remove: "Delete",
    addAgentTitle: "Add agent",
    existingConfig: "Existing config fragment",
    newConfig: "New config",
    noAgentTitle: "No agents yet",
    noAgentBody: "Click + above, enter a name, then create a Matrix agent config.",
    modules: {
      dashboard: { label: "Dashboard", title: "Dashboard", kicker: "Overview" },
      settings: { label: "Settings", title: "Limits & Global Settings", kicker: "Limits & Settings" },
      llm: { label: "LLM Management", title: "Model Management", kicker: "Providers & Models" },
      image: { label: "Remote Image", title: "Remote Image Config", kicker: "OpenAI-compatible" },
      localimage: { label: "Local Image", title: "Local Image Config", kicker: "ComfyUI" },
      tts: { label: "TTS", title: "TTS Config", kicker: "Audio" },
      matrix: { label: "Matrix", title: "Matrix Agent Config", kicker: "Messaging" },
      printer: { label: "Printer", title: "Printer Config", kicker: "Bridge" },
    },
    dashboard: {
      identityTitle: "Identity And Runtime",
      identityDesc: "Dashboard verifies WebUI access, service status, and module switches.",
      service: "Service",
      address: "Address",
      webui: "WebUI",
      webuiOwned: "Owns some fields",
      localConfig: "Local config",
      agent: "Agent",
      agentCount: "{count}",
      moduleSwitches: "Module Switches",
      moduleSwitchesDesc: "Controls whether modules register MCP tools after restart.",
      envTitle: "Environment Checks",
      envDesc: "Docker checks were removed; only project runtime checks remain.",
    },
    module: {
      enabledDesc: "The module is enabled; required fields count toward config completeness.",
      disabledDesc: "The module is disabled; config is kept but tools are not registered.",
      enabledReady: "Configured",
      disabled: "Disabled",
      missing: "{count} required missing",
    },
    localimage: {
      desc: "Choose a workflow first; model fields below change with the selection.",
      modelFields: "{workflow} model fields",
      advanced: "Advanced timeout settings",
    },
    matrix: {
      desc: "Click plus to create an agent. Fill Gateway Token and Matrix Token after creation.",
    },
    field: {
      model: "Model",
      apiKey: "API Key",
      totalTimeout: "Total timeout seconds",
      providerTimeout: "Provider timeout seconds",
      maxDownloadBytes: "Max download bytes",
      comfyBaseUrl: "ComfyUI Base URL",
      workflowPath: "Workflow Path",
      defaultSize: "Default size",
      defaultQuality: "Default quality",
      defaultStyle: "Default style",
      defaultFormat: "Default format",
      requestTimeout: "Request timeout seconds",
      pollInterval: "Poll interval seconds",
      maxWait: "Max wait seconds",
      localHttpUrl: "Local HTTP URL",
      timeout: "Timeout seconds",
      maxTextChars: "Max text chars",
      bridgeUrl: "Bridge URL",
      maxCopies: "Max copies",
      maxFileBytes: "Max file bytes",
      bridgeTimeout: "Bridge timeout seconds",
      allowedPrinters: "Allowed printers",
    },
    empty: {
      title: "Connect To Show Config",
      body: "Enter the login key configured in the environment to open management.",
    },
  },
};

// ---------------------------------------------------------------- state

let lastStatus = null; // last /status payload
let devMode = false;
let savedFields = {}; // values the gateway has stored; secrets are masked
let savedAgents = [];

// The one draft shared by every page. It holds only what differs from the saved values.
const draft = { fields: {}, agents: null };

const PROVIDER_FIELDS = { providerName: "name", providerUrl: "base_url", providerKey: "api_key" };

// LLM drafts are saved through their own endpoints. Provider "" is the not yet created one.
const llm = { providers: new Map(), models: new Map(), discovered: new Map(), query: "", manual: "" };

let currentPage = "dashboard";
let activeAgent = null;
let activeProvider = null;
let customWorkflow = false; // show the custom workflow fields while a preset path is still set
let busy = null; // "load" | "config" | "llm"
let heldFocus = null;
let problems = [];
let checking = false; // re-check while editing, once a save has been blocked
let serverProblem = null;
let llmProblems = [];
let dialogState = null;
const openSections = new Set();

const $ = (selector) => document.querySelector(selector);

// ---------------------------------------------------------------- text

function language() {
  const saved = localStorage.getItem("webui.language");
  if (saved && STRINGS[saved]) return saved;
  return navigator.language.toLowerCase().startsWith("zh") ? "zh-CN" : "en";
}

function tr(zh, en) {
  return language() === "zh-CN" ? zh : en;
}

function t(key, vars = {}) {
  const parts = key.split(".");
  let value = STRINGS[language()];
  for (const part of parts) value = value?.[part];
  if (value == null) {
    value = STRINGS.en;
    for (const part of parts) value = value?.[part];
  }
  const text = String(value ?? key);
  return Object.entries(vars).reduce((result, [name, item]) => result.replaceAll(`{${name}}`, String(item)), text);
}

function pageLabel(page) {
  return t(`modules.${page}.label`);
}

// ---------------------------------------------------------------- fields

function schemaOf(name) {
  return lastStatus?.settings_schema?.[name] || null;
}

function moduleIdForSwitch(name) {
  return Object.keys(MODULE_SWITCHES).find((id) => MODULE_SWITCHES[id] === name) || null;
}

function fieldSpec(name) {
  const moduleId = moduleIdForSwitch(name);
  if (moduleId) return { kind: "boolean", label: tr(`启用${pageLabel(moduleId)}`, `Enable ${pageLabel(moduleId)}`), help: "" };
  const schema = schemaOf(name);
  if (schema) {
    return {
      kind: schema.type || "string",
      label: tr(schema.zh, schema.en) || name,
      help: tr(schema.help_zh, schema.help_en) || (schema.type === "list" ? tr("每行一个值。", "One value per line.") : ""),
      minimum: schema.minimum,
      choices: schema.choices,
      allowEmpty: !!schema.allow_empty,
      path: Array.isArray(schema.path) ? schema.path.join(".") : schema.path,
    };
  }
  const meta = FIELD_META[name] || {};
  return {
    kind: meta.kind || "string",
    label: meta.label?.startsWith("field.") ? t(meta.label) : meta.label || name,
    help: meta.workflowModel ? tr(`${name} · 留空则使用工作流文件里的值`, `${name} · blank uses the value in the workflow file`) : name,
    // The backend wants these above zero; only a "number" may be fractional.
    minimum: meta.kind === "integer" ? 1 : undefined,
    placeholder: meta.placeholder,
    allowEmpty: true,
    path: meta.path,
  };
}

function pageOf(name) {
  if (name === LAN_ACCESS_FIELD) return "dashboard";
  const moduleId = moduleIdForSwitch(name);
  if (moduleId) return moduleId;
  const group = schemaOf(name)?.group;
  if (group) return PAGES.includes(group) ? group : "settings";
  if (name.startsWith("LOCAL_IMAGE_")) return "localimage";
  return ["image", "tts", "matrix", "printer"].find((id) => name.startsWith(`${id.toUpperCase()}_`)) || "settings";
}

function savedValue(name) {
  return String(savedFields[name] ?? "");
}

function getValue(name) {
  return name in draft.fields ? draft.fields[name] : savedValue(name);
}

function splitList(value) {
  return value.split(/[\n,;]/).map((item) => item.trim()).filter(Boolean);
}

function sameValue(kind, a, b) {
  const [left, right] = [a.trim(), b.trim()];
  if (left === right) return true;
  if (kind === "boolean") return normalizeBool(left) === normalizeBool(right);
  if (kind === "integer" || kind === "number") return !!left && !!right && Number(left) === Number(right);
  if (kind === "list") return splitList(left).join("\n") === splitList(right).join("\n");
  if (kind === "json") {
    try {
      return JSON.stringify(JSON.parse(left)) === JSON.stringify(JSON.parse(right));
    } catch {
      return false;
    }
  }
  return false;
}

/** Update the draft; a value equal to the saved one is not a change. Returns whether anything moved. */
function setField(name, value) {
  const { kind } = fieldSpec(name);
  const before = draft.fields[name];
  // A stored secret is never sent to the browser, so a blank box means "keep it".
  const unchanged = kind === "secret" ? !value.trim() : sameValue(kind, value, savedValue(name));
  if (unchanged) delete draft.fields[name];
  else draft.fields[name] = value;
  return draft.fields[name] !== before;
}

function moduleEnabled(moduleId) {
  return MODULE_SWITCHES[moduleId] ? normalizeBool(getValue(MODULE_SWITCHES[moduleId])) : false;
}

// ---------------------------------------------------------------- agents

/**
 * The gateway reports the module homeserver for agents that have none of their own. Show those as
 * blank; submitting the reported address would pin it and ignore later changes to the module.
 */
function normalizeAgents(agents, moduleHomeserver) {
  return agents.map((agent) => ({
    name: agent.name,
    enabled: agent.enabled !== false,
    has_config: !!agent.has_config,
    caller: {
      role: agent.caller?.role || "role_play",
      shared_artifact_read: !!agent.caller?.shared_artifact_read,
      gateway_token_configured: !!agent.caller?.gateway_token_configured,
      gateway_token: "",
    },
    matrix: {
      enabled: agent.matrix?.enabled !== false,
      account: agent.matrix?.account || agent.name,
      homeserver: agent.matrix?.homeserver === moduleHomeserver ? "" : agent.matrix?.homeserver || "",
      access_token_configured: !!agent.matrix?.access_token_configured,
      access_token: "",
    },
    high_risk_tools: [...(agent.high_risk_tools || [])],
  }));
}

function currentAgents() {
  return draft.agents || savedAgents;
}

function selectedAgent() {
  return currentAgents().find((agent) => agent.name === activeAgent) || currentAgents()[0] || null;
}

function editableAgents() {
  draft.agents ||= JSON.parse(JSON.stringify(savedAgents));
  return draft.agents;
}

function trimmedAgent(agent) {
  const copy = JSON.parse(JSON.stringify(agent));
  for (const [section, key] of [["caller", "gateway_token"], ["matrix", "account"], ["matrix", "homeserver"], ["matrix", "access_token"]]) {
    copy[section][key] = copy[section][key].trim();
  }
  return copy;
}

function sameAgent(a, b) {
  const print = (agent) => {
    const { caller, matrix, enabled, high_risk_tools: tools } = trimmedAgent(agent);
    return JSON.stringify([
      enabled, caller.role, caller.shared_artifact_read, caller.gateway_token,
      matrix.enabled, matrix.account, matrix.homeserver, matrix.access_token, [...tools].sort(),
    ]);
  };
  return print(a) === print(b);
}

/** Names of agents that were added, removed or edited. */
function changedAgents() {
  if (!draft.agents) return [];
  const saved = new Map(savedAgents.map((agent) => [agent.name, agent]));
  const current = new Map(draft.agents.map((agent) => [agent.name, agent]));
  return [...new Set([...saved.keys(), ...current.keys()])].filter((name) => (
    !saved.has(name) || !current.has(name) || !sameAgent(saved.get(name), current.get(name))
  ));
}

function dropUnchangedAgents() {
  if (draft.agents && !changedAgents().length) draft.agents = null;
}

function editAgent(change) {
  const name = selectedAgent()?.name;
  const agent = editableAgents().find((item) => item.name === name);
  if (!agent) return;
  change(agent);
  dropUnchangedAgents();
}

function getDeep(target, path) {
  return path.split(".").reduce((value, key) => value?.[key], target);
}

function setDeep(target, path, value) {
  const keys = path.split(".");
  const last = keys.pop();
  keys.reduce((node, key) => (node[key] ||= {}), target)[last] = value;
}

// ---------------------------------------------------------------- LLM drafts

function llmProviders() {
  return lastStatus?.llm?.providers || [];
}

function savedProvider(id) {
  return llmProviders().find((item) => item.id === id) || null;
}

function providerValues(id) {
  const saved = savedProvider(id);
  return llm.providers.get(id) || { name: saved?.name || "", base_url: saved?.base_url || "", api_key: "" };
}

function setProviderValue(id, key, value) {
  const next = { ...providerValues(id), [key]: value };
  const saved = savedProvider(id);
  const clean = !next.api_key.trim() && next.name.trim() === (saved?.name || "") && next.base_url.trim() === (saved?.base_url || "");
  if (clean) llm.providers.delete(id);
  else llm.providers.set(id, next);
}

function sameTags(a, b) {
  return [...a].sort().join() === [...b].sort().join();
}

/** Saved models first, then the ones only discovered or typed in, with the draft choices applied. */
function modelRows(id) {
  const saved = new Map((savedProvider(id)?.models || []).map((model) => [model.model_id, { model_id: model.model_id, added: true, tags: [...model.tags] }]));
  const drafts = llm.models.get(id) || new Map();
  const extra = [...new Set([...(llm.discovered.get(id) || []), ...drafts.keys()])].filter((name) => !saved.has(name));
  return [...saved.keys(), ...extra.sort((a, b) => a.localeCompare(b))]
    .map((name) => drafts.get(name) || saved.get(name) || { model_id: name, added: false, tags: ["text"] });
}

function setModel(id, row) {
  const drafts = llm.models.get(id) || new Map();
  const saved = savedProvider(id)?.models.find((model) => model.model_id === row.model_id);
  if (saved && row.added && sameTags(row.tags, saved.tags)) drafts.delete(row.model_id);
  else drafts.set(row.model_id, row);
  if (drafts.size) llm.models.set(id, drafts);
  else llm.models.delete(id);
}

function modelsChanged(id) {
  const saved = new Set((savedProvider(id)?.models || []).map((model) => model.model_id));
  return [...(llm.models.get(id)?.values() || [])].some((row) => saved.has(row.model_id) || row.added);
}

function providerChanged(id) {
  return llm.providers.has(id) || modelsChanged(id);
}

function llmChanged() {
  return ["", ...llmProviders().map((item) => item.id)].some(providerChanged);
}

/** Take a new catalog from the gateway without losing drafts that still differ from it. */
function applyCatalog(providers) {
  lastStatus.llm = { providers };
  const known = new Set(["", ...providers.map((item) => item.id)]);
  for (const map of [llm.providers, llm.models, llm.discovered]) {
    for (const id of [...map.keys()]) if (!known.has(id)) map.delete(id);
  }
  for (const [id, drafts] of [...llm.models]) for (const row of [...drafts.values()]) setModel(id, row);
  for (const [id, values] of [...llm.providers]) setProviderValue(id, "name", values.name);
  if (activeProvider && !known.has(activeProvider)) activeProvider = null;
}

function resetLLMDrafts() {
  llm.providers.clear();
  llm.models.clear();
  llm.discovered.clear();
  llm.query = "";
  llm.manual = "";
  llmProblems = [];
}

// ---------------------------------------------------------------- pending changes and validation

function pendingChanges() {
  return [
    ...Object.keys(draft.fields).map((name) => ({ page: pageOf(name), name })),
    ...changedAgents().map((agent) => ({ page: "matrix", agent })),
  ];
}

function resetDraft() {
  draft.fields = {};
  draft.agents = null;
  customWorkflow = false;
  clearProblems();
}

function isHttpUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !!url.hostname;
  } catch {
    return false;
  }
}

function imageModels() {
  return llmProviders().flatMap((provider) => provider.models
    .filter((model) => model.tags.includes("image"))
    .map((model) => ({ id: model.id, label: `${provider.name} / ${model.model_id}` })));
}

/** What the gateway would reject in this value, or "". Blank required fields are handled per module. */
function valueError(name) {
  const spec = fieldSpec(name);
  const value = getValue(name).trim();
  if (spec.kind === "integer" || spec.kind === "number") {
    const number = Number(value);
    if (!value || !Number.isFinite(number)) return tr("请填写数字。", "Enter a number.");
    if (spec.kind === "integer" && !Number.isInteger(number)) return tr("请填写整数。", "Enter a whole number.");
    if (spec.minimum === undefined ? number <= 0 : number < spec.minimum) {
      return spec.minimum === undefined ? tr("需要大于 0。", "Must be greater than 0.") : tr(`不能小于 ${spec.minimum}。`, `Must be at least ${spec.minimum}.`);
    }
  }
  if (spec.kind === "url" && value && !isHttpUrl(value)) return tr("请填写 http:// 或 https:// 开头的地址。", "Enter an address that starts with http:// or https://.");
  if (spec.kind === "json") {
    let parsed = null;
    try {
      parsed = JSON.parse(value);
    } catch {
      return tr("JSON 格式有误。", "This is not valid JSON.");
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return tr("需要是 JSON 对象，例如 {}。", "Must be a JSON object, such as {}.");
  }
  if (spec.kind === "list") {
    const items = splitList(value);
    if (!items.length && !spec.allowEmpty) return tr("至少填写一个值。", "Enter at least one value.");
    const unknown = spec.choices ? items.filter((item) => !spec.choices.includes(item)) : [];
    if (unknown.length) return tr(`不支持 ${unknown.join("、")}。可用值：${spec.choices.join("、")}。`, `Not supported: ${unknown.join(", ")}. Allowed: ${spec.choices.join(", ")}.`);
  }
  if (spec.kind === "model" && value && !imageModels().some((model) => model.id === value)) {
    return tr("这个模型已被删除或没有 image 标签，请重新选择。", "This model was removed or has no image tag. Choose another one.");
  }
  return "";
}

function fieldProblem(name, message) {
  return { page: pageOf(name), name, label: fieldSpec(name).label, message, selector: `[name="${name}"]` };
}

function agentProblem(agent, path, label, message) {
  return { page: "matrix", agent: agent.name, label: `${agent.name} · ${label}`, message, selector: `[data-agent-field="${path}"]` };
}

function requiredMessage() {
  return tr("必填。", "Required.");
}

function matrixHasToken() {
  return !!getValue("MATRIX_ACCESS_TOKEN").trim() || currentAgents().some((agent) => (
    agent.enabled && agent.matrix.enabled && (agent.matrix.access_token_configured || agent.matrix.access_token.trim())
  ));
}

/** Problems that stop a module from working, whether or not it is switched on. */
function moduleProblems(moduleId) {
  const switched = MODULE_SWITCHES[moduleId] in draft.fields;
  const found = [];
  for (const name of MODULE_REQUIRED_FIELDS[moduleId]) {
    if (!getValue(name).trim()) found.push(fieldProblem(name, requiredMessage()));
    // Values that are already in use stay the gateway's business until the module is switched on again.
    else if (switched || name in draft.fields) {
      const message = valueError(name);
      if (message) found.push(fieldProblem(name, message));
    }
  }
  // Accounts from config files are not listed here, so only judge the token when this draft affects it.
  const affectsToken = switched || !moduleEnabled("matrix") || draft.agents || "MATRIX_ACCESS_TOKEN" in draft.fields;
  if (moduleId === "matrix" && affectsToken && !matrixHasToken()) {
    found.push(fieldProblem("MATRIX_ACCESS_TOKEN", tr("需要填写默认密钥，或启用一个带 Matrix 密钥的 agent。", "Enter a default token, or enable an agent that has a Matrix token.")));
  }
  return found;
}

function agentProblems(agent) {
  const found = [];
  if (!agent.caller.gateway_token_configured && !agent.caller.gateway_token.trim()) {
    found.push(agentProblem(agent, "caller.gateway_token", "Gateway Token", requiredMessage()));
  }
  if (agent.matrix.enabled) {
    if (!agent.matrix.access_token_configured && !agent.matrix.access_token.trim()) {
      found.push(agentProblem(agent, "matrix.access_token", "Matrix Access Token", requiredMessage()));
    }
    if (!agent.matrix.account.trim()) found.push(agentProblem(agent, "matrix.account", "Matrix Account", requiredMessage()));
    const homeserver = agent.matrix.homeserver.trim();
    const savedHomeserver = savedAgents.find((item) => item.name === agent.name)?.matrix.homeserver;
    if (homeserver && homeserver !== savedHomeserver && !isHttpUrl(homeserver)) {
      found.push(agentProblem(agent, "matrix.homeserver", "Homeserver", tr("请填写 http:// 或 https:// 开头的地址。", "Enter an address that starts with http:// or https://.")));
    }
  }
  return found;
}

function collectProblems() {
  const found = Object.keys(MODULE_SWITCHES).filter(moduleEnabled).flatMap(moduleProblems);
  const named = new Set(found.map((item) => item.name));
  for (const name of Object.keys(draft.fields)) {
    const message = named.has(name) ? "" : valueError(name);
    if (message) found.push(fieldProblem(name, message));
  }
  // The gateway checks agents only when the list is submitted, and so does this.
  if (draft.agents) found.push(...draft.agents.filter((agent) => agent.enabled).flatMap(agentProblems));
  return found.sort((a, b) => PAGES.indexOf(a.page) - PAGES.indexOf(b.page));
}

function clearProblems() {
  checking = false;
  serverProblem = null;
  problems = [];
}

function refreshProblems() {
  problems = [...(serverProblem ? [serverProblem] : []), ...(checking ? collectProblems() : [])];
}

/** Find the field a backend message talks about: by name, by config path, or by agent. */
function locateError(text) {
  const agentMatch = text.match(/^(Gateway Token|Matrix Access Token|Matrix Account) is required .*: (\S+)$/);
  const agent = agentMatch && currentAgents().find((item) => item.name === agentMatch[2]);
  if (agent) {
    const path = { "Gateway Token": "caller.gateway_token", "Matrix Access Token": "matrix.access_token", "Matrix Account": "matrix.account" }[agentMatch[1]];
    return agentProblem(agent, path, agentMatch[1], requiredMessage());
  }
  const shared = text.match(/^(\S+) and (\S+) have the same token/);
  if (shared) {
    const message = tr(`${shared[1]} 和 ${shared[2]} 的密钥相同，每个调用者需要各自的密钥。`, `${shared[1]} and ${shared[2]} have the same token. Every caller needs its own.`);
    const pair = currentAgents().filter((item) => shared.includes(item.name));
    const edited = pair.find((item) => item.caller.gateway_token.trim()) || pair[0];
    if (edited) return agentProblem(edited, "caller.gateway_token", "Gateway Token", message);
    const builtIn = shared.slice(1).map((name) => `CALLER_${name.toUpperCase()}_TOKEN`).find((name) => name in draft.fields);
    if (builtIn) return fieldProblem(builtIn, message);
  }
  const names = [...new Set([...Object.keys(FIELD_META), ...Object.values(MODULE_SWITCHES), ...Object.keys(lastStatus?.settings_schema || {})])];
  const byName = names.find((name) => new RegExp(`\\b${name}\\b`).test(text));
  if (byName) return fieldProblem(byName, text);
  const byPath = names.filter((name) => {
    const path = fieldSpec(name).path?.replace(/^modules\./, "").replace(/\./g, "\\.");
    return path && new RegExp(`(^|[^\\w.])(modules\\.)?${path}(?![\\w.]*\\w)`).test(text);
  })[0];
  if (byPath) return fieldProblem(byPath, text);
  const hint = ERROR_HINTS.find(([pattern, name]) => pattern.test(text) && (schemaOf(name) || FIELD_META[name]));
  if (hint) return fieldProblem(hint[1], text);
  const named = /\bagent\b/i.test(text) && currentAgents().find((item) => text.split(/[\s:,;'"]+/).includes(item.name));
  return named ? { page: "matrix", agent: named.name, label: named.name, message: text, selector: `[data-agent="${named.name}"]` } : null;
}

// ---------------------------------------------------------------- shell: header, navigation, save bar

function buildNav() {
  const nav = $("#sidebarNav");
  nav.setAttribute("aria-label", tr("页面", "Pages"));
  nav.innerHTML = PAGES.map((id) => `
    <a class="nav-item" href="#${id}" data-nav="${id}">
      <span class="mini-dot" aria-hidden="true"></span><span>${pageLabel(id)}</span><span class="nav-count" hidden></span>
    </a>`).join("");
  updateNav();
}

function updateNav() {
  const changes = pendingChanges();
  document.querySelectorAll("[data-nav]").forEach((link) => {
    const id = link.dataset.nav;
    const current = id === currentPage;
    link.classList.toggle("active", current);
    if (current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
    link.querySelector(".mini-dot").classList.toggle("on", !!lastStatus && moduleEnabled(id));
    const count = changes.filter((item) => item.page === id).length;
    const badge = link.querySelector(".nav-count");
    badge.hidden = !(count || (id === "llm" && lastStatus && llmChanged()));
    badge.textContent = count || "•";
    badge.title = tr("有未保存的修改", "Has unsaved changes");
  });
}

function updateHeader() {
  $("#pageTitle").textContent = t(`modules.${currentPage}.title`);
  $("#pageKicker").textContent = t(`modules.${currentPage}.kicker`);
  const badge = $("#runtimeBadge");
  const restart = lastStatus?.restart_required;
  badge.textContent = restart ? tr("需重启服务", "Restart required") : lastStatus ? t("connected") : t("disconnected");
  badge.className = `status-pill ${restart ? "warning" : lastStatus ? "success" : "muted"}`;
  $("#refreshStatus").hidden = !lastStatus;
  $("#disconnect").hidden = !lastStatus || devMode;
}

function updateSaveBar() {
  const changes = pendingChanges();
  const pages = PAGES.filter((page) => changes.some((item) => item.page === page));
  const parts = [];
  if (!changes.length) parts.push(`<span>${tr("没有未保存的修改", "No unsaved changes")}</span>`);
  else {
    parts.push(`<strong>${tr(`${changes.length} 项未保存`, `${changes.length} unsaved`)}</strong>`);
    parts.push(...pages.map((page) => `<button type="button" class="link-button" data-page="${page}">${pageLabel(page)} ${changes.filter((item) => item.page === page).length}</button>`));
  }
  if (problems.length) parts.push(`<button type="button" class="link-button danger" data-problem="0">${tr(`${problems.length} 处需要处理`, `${problems.length} to fix`)}</button>`);
  if (lastStatus && llmChanged()) {
    parts.push(`<button type="button" class="link-button" data-page="llm">${tr("LLM 管理有修改，需在该页保存", "LLM changes are saved on their own page")}</button>`);
  }
  const html = parts.join("");
  const info = $("#dirtyInfo");
  // Rewriting identical content would make screen readers repeat it.
  if (info.dataset.html !== html) {
    info.dataset.html = html;
    info.innerHTML = html;
  }
  $("#saveBar").hidden = !lastStatus;
  $("#saveConfig").disabled = !!busy || !changes.length;
  $("#saveConfig").textContent = busy === "config" ? tr("保存中…", "Saving…") : tr("保存修改", "Save changes");
  $("#discardDraft").disabled = !!busy || !changes.length;
  $("#snapshotInfo").textContent = `Config: ${lastStatus?.webui?.active_snapshot || "-"}`;
}

function showMessage(text, tone = "neutral") {
  const node = $("#messageText");
  node.setAttribute("role", tone === "danger" ? "alert" : "status");
  node.setAttribute("aria-live", tone === "danger" ? "assertive" : "polite");
  $("#message").className = `message ${tone}`;
  $("#message").hidden = false;
  node.textContent = text;
}

function hideMessage(tone = "") {
  if (tone && !$("#message").classList.contains(tone)) return;
  $("#message").hidden = true;
  $("#messageText").textContent = "";
}

function applyStaticI18n() {
  document.documentElement.lang = language();
  $("#brandSubtitle").textContent = t("brandSubtitle");
  $("#adminTokenLabel").innerHTML = `${t("adminToken")} <b aria-hidden="true">*</b>`;
  $("#adminToken").placeholder = t("adminTokenPlaceholder");
  $("#loadStatus").textContent = t("connect");
  $("#refreshStatus").textContent = t("reload");
  $("#disconnect").textContent = tr("退出登录", "Log out");
  $("#discardDraft").textContent = tr("放弃修改", "Discard");
  $("#messageClose").setAttribute("aria-label", tr("关闭提示", "Dismiss message"));
  $("#languageSelect").value = language();
  const theme = $("#themeSelect");
  theme.setAttribute("aria-label", tr("主题", "Theme"));
  theme.value = localStorage.getItem("webui.theme") || "system";
  ["themeSystem", "themeLight", "themeDark"].forEach((key, index) => { theme.options[index].textContent = t(key); });
}

function applyTheme() {
  const theme = localStorage.getItem("webui.theme") || "system";
  const dark = theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
}

// ---------------------------------------------------------------- shell: focus, routing

function focusSelector(node) {
  if (!node || node === document.body) return null;
  if (node.id) return `#${node.id}`;
  const attribute = ["data-agent", "data-tool", "data-workflow", "data-goto", "data-page", "data-problem", "data-add-agent", "data-remove-agent"].find((name) => node.hasAttribute(name));
  return attribute ? `[${attribute}="${node.getAttribute(attribute).replace(/["\\]/g, "\\$&")}"]` : null;
}

/** Remember the focused control, including the caret, by something that survives a re-render. */
function focusState() {
  const node = document.activeElement;
  const selector = focusSelector(node);
  return selector && { selector, start: node.selectionStart ?? null, end: node.selectionEnd ?? null };
}

function restoreFocus(state) {
  const node = state && $(state.selector);
  if (!node || node.disabled) return false;
  node.focus({ preventScroll: true });
  if (state.start !== null && node.setSelectionRange) node.setSelectionRange(state.start, state.end);
  return document.activeElement === node;
}

function setBusy(kind) {
  if (kind) heldFocus = focusState();
  busy = kind;
  for (const id of ["#configFields", "#loadStatus", "#refreshStatus", "#disconnect"]) $(id).disabled = !!kind;
  updateSaveBar();
  if (kind) return;
  // Disabling a control drops its focus. Put it back, or somewhere close when the control is gone.
  if (heldFocus && (!document.activeElement || document.activeElement === document.body) && !restoreFocus(heldFocus)) {
    if ($("#message").hidden) $("#pageTitle").focus({ preventScroll: true });
    else $("#messageClose").focus({ preventScroll: true });
  }
  heldFocus = null;
}

function routeTo(page, fromHash = false) {
  const next = PAGES.includes(page) ? page : "dashboard";
  const moved = next !== currentPage;
  const focused = $("#pageMount").contains(document.activeElement) || $("#validation").contains(document.activeElement);
  currentPage = next;
  if ((location.hash.slice(1) || "dashboard") !== next) {
    history[fromHash ? "replaceState" : "pushState"](null, "", `#${next}`);
  }
  if (moved) {
    hideMessage();
    $(".workspace").scrollIntoView(); // on narrow screens this skips the navigation above it
  }
  updateHeader();
  updateNav();
  renderPage();
  if (moved && focused) $("#pageTitle").focus({ preventScroll: true });
}

function renderAll() {
  buildNav();
  updateHeader();
  renderPage();
}

/** Re-render the page from the draft, keeping focus, scroll positions and opened sections. */
function renderPage() {
  const mount = $("#pageMount");
  mount.querySelectorAll("details[data-section]").forEach((node) => openSections[node.open ? "add" : "delete"](node.dataset.section));
  const focus = mount.contains(document.activeElement) ? focusState() : null;
  const scrolled = [".agent-bar", ".model-list"].map((selector) => [selector, $(selector)?.scrollLeft || 0, $(selector)?.scrollTop || 0]);
  if (!lastStatus) mount.innerHTML = emptyState(t("empty.title"), t("empty.body"));
  else if (currentPage === "dashboard") mount.innerHTML = dashboardPage();
  else if (currentPage === "settings") mount.innerHTML = settingsPage();
  else if (currentPage === "llm") mount.innerHTML = llmPage();
  else if (currentPage === "localimage") mount.innerHTML = localImagePage();
  else if (currentPage === "matrix") mount.innerHTML = matrixPage();
  else mount.innerHTML = modulePage(currentPage);
  for (const [selector, left, top] of scrolled) {
    const node = $(selector);
    if (node) [node.scrollLeft, node.scrollTop] = [left, top];
  }
  if (currentPage === "llm" && lastStatus) filterModels();
  updateState();
  restoreFocus(focus);
}

/** Everything that follows the draft but needs no re-render, so typing never loses focus. */
function updateState() {
  refreshProblems();
  renderProblems();
  markFields();
  updateSaveBar();
  updateNav();
}

function openProblem(problem) {
  if (!problem) return;
  if (problem.agent) activeAgent = problem.agent;
  if (problem.page !== currentPage || problem.agent) routeTo(problem.page);
  focusControl(problem.selector);
}

function focusControl(selector) {
  const control = $("#pageMount").querySelector(selector);
  if (!control) return;
  for (let node = control.closest("details"); node; node = node.parentElement.closest("details")) node.open = true;
  control.focus({ preventScroll: true });
  control.scrollIntoView({ block: "center" });
}

function renderProblems() {
  const html = problems.length ? `
    <section class="validation-summary" role="alert">
      <strong>${tr(`还没有保存，有 ${problems.length} 处需要处理`, `Not saved yet: ${problems.length} to fix`)}</strong>
      <ul>${problems.map((item, index) => `<li><button type="button" class="link-button" data-problem="${index}">${escapeHtml(`${pageLabel(item.page)} · ${item.label}`)}</button> ${escapeHtml(item.message)}</li>`).join("")}</ul>
    </section>` : "";
  const node = $("#validation");
  if (node.dataset.html === html) return;
  node.dataset.html = html;
  node.innerHTML = html;
}

/** Show which fields differ from the saved values and which ones have a problem. */
function markFields() {
  const mount = $("#pageMount");
  const agent = currentPage === "matrix" ? selectedAgent() : null;
  const savedAgent = agent && savedAgents.find((item) => item.name === agent.name);
  mount.querySelectorAll(".field[data-for]").forEach((wrapper) => {
    const control = wrapper.querySelector("input, textarea, select");
    const { name } = control;
    const path = control.dataset.agentField;
    let changed = false;
    if (name) changed = name in draft.fields;
    else if (path && savedAgent) changed = getDeep(agent, path) !== getDeep(savedAgent, path);
    else if (PROVIDER_FIELDS[control.id]) changed = providerValues(activeProvider)[PROVIDER_FIELDS[control.id]] !== (savedProvider(activeProvider)?.[PROVIDER_FIELDS[control.id]] || "");
    wrapper.classList.toggle("changed", changed);
    const problem = [...problems, ...llmProblems].find((item) => item.page === currentPage && (!item.agent || item.agent === agent?.name) && control.matches(item.selector));
    if (problem) control.setAttribute("aria-invalid", "true");
    else control.removeAttribute("aria-invalid");
    wrapper.querySelector(".field-error").textContent = problem?.message || "";
  });
  const changedNames = new Set(changedAgents());
  mount.querySelectorAll("[data-agent]").forEach((tab) => {
    tab.classList.toggle("changed", changedNames.has(tab.dataset.agent));
    tab.classList.toggle("has-problem", problems.some((item) => item.agent === tab.dataset.agent));
  });
  if (currentPage !== "llm" || !lastStatus) return;
  const id = activeProvider || "";
  $("#saveProvider").disabled = !llm.providers.has(id);
  $("#fetchModels").disabled = !id && !llm.providers.has(id);
  $("#fetchModels").textContent = llm.providers.has(id) ? tr("保存并获取模型", "Save & fetch models") : tr("获取模型列表", "Fetch models");
  if ($("#saveModels")) $("#saveModels").disabled = !modelsChanged(id);
  $("#discardProvider").disabled = !providerChanged(id);
}

// ---------------------------------------------------------------- dialog

/** Ask inside the page. Resolves to true, to the entered text, or to null when cancelled. */
function askDialog({ title, body, confirm, danger = false, input = null }) {
  return new Promise((resolve) => {
    dialogState = { resolve, input };
    $("#dialogTitle").textContent = title;
    $("#dialogBody").textContent = body;
    $("#dialogField").hidden = !input;
    $("#dialogLabel").textContent = input?.label || "";
    $("#dialogInput").value = "";
    $("#dialogInput").removeAttribute("aria-invalid");
    $("#dialogError").textContent = "";
    $("#dialogCancel").textContent = tr("取消", "Cancel");
    $("#dialogConfirm").textContent = confirm;
    $("#dialogConfirm").classList.toggle("danger-solid", danger);
    $("#appDialog").showModal();
    $(input ? "#dialogInput" : "#dialogCancel").focus();
  });
}

function closeDialog(result) {
  const state = dialogState;
  dialogState = null;
  if ($("#appDialog").open) $("#appDialog").close();
  state?.resolve(result);
}

function submitDialog(event) {
  event.preventDefault();
  if (!dialogState?.input) return closeDialog(true);
  const value = $("#dialogInput").value.trim();
  const error = dialogState.input.validate(value);
  if (!error) return closeDialog(value);
  $("#dialogError").textContent = error;
  $("#dialogInput").setAttribute("aria-invalid", "true");
  $("#dialogInput").focus();
}

/** Confirm losing drafts. `everything` includes the LLM page, which the save bar does not cover. */
function confirmDiscard(title, confirm, everything) {
  const changes = pendingChanges();
  const pages = PAGES.filter((page) => changes.some((item) => item.page === page) || (everything && page === "llm" && llmChanged()));
  if (!pages.length) return Promise.resolve(true);
  const names = pages.map(pageLabel);
  return askDialog({
    title, confirm, danger: true,
    body: tr(`这些页面有未保存的修改，将会丢失：${names.join("、")}。`, `Unsaved changes on these pages will be lost: ${names.join(", ")}.`),
  });
}

// ---------------------------------------------------------------- controls

/** A labelled control with help and error text. `key` ties the wrapper to its control for markFields(). */
function shell({ id, label, control, help = "", required = false, inline = false, wide = false }) {
  const star = required ? ' <b aria-hidden="true">*</b>' : "";
  const labelHtml = `<label for="${id}">${escapeHtml(label)}${star}</label>`;
  return `
    <div class="field ${inline ? "inline-check" : ""} ${wide ? "json-field" : ""}" data-for="${id}">
      ${inline ? `<div class="check-line">${control}${labelHtml}</div>` : labelHtml + control}
      <small id="${id}-help">${help}</small>
      <p class="field-error" id="${id}-error"></p>
    </div>`;
}

function described(id) {
  return `id="${id}" aria-describedby="${id}-help ${id}-error"`;
}

function switchControl({ id, name, checked, label, describedBy = "" }) {
  return `
    <label class="switch">
      <input type="checkbox" role="switch" id="${id}" name="${name}" aria-label="${escapeAttr(label)}" ${describedBy ? `aria-describedby="${describedBy}"` : ""} ${checked ? "checked" : ""} />
      <span></span>
    </label>`;
}

function moduleToggle(moduleId) {
  const name = MODULE_SWITCHES[moduleId];
  return switchControl({ id: `toggle-${moduleId}`, name, checked: moduleEnabled(moduleId), label: fieldSpec(name).label });
}

function field(name) {
  const spec = fieldSpec(name);
  const id = `field-${name}`;
  const moduleId = Object.keys(MODULE_REQUIRED_FIELDS).find((key) => MODULE_REQUIRED_FIELDS[key].includes(name));
  const required = !!moduleId;
  const attributes = `${described(id)} name="${name}" ${required && moduleEnabled(moduleId) ? 'aria-required="true"' : ""}`;
  const value = getValue(name);
  if (spec.kind === "model") return modelField(name, id, attributes, value);
  let control;
  if (spec.kind === "boolean") {
    control = `<input ${attributes} type="checkbox" ${normalizeBool(value) ? "checked" : ""} />`;
  } else if (spec.kind === "list" || spec.kind === "json") {
    control = `<textarea ${attributes} spellcheck="false" placeholder="${escapeAttr(spec.placeholder || "")}">\n${escapeHtml(value)}</textarea>`;
  } else if (spec.kind === "secret") {
    // new-password keeps password managers from filling these boxes and creating a draft on their own.
    control = `<input ${attributes} type="password" autocomplete="new-password" value="${escapeAttr(draft.fields[name] || "")}" placeholder="${savedValue(name) ? t("configuredReplace") : ""}" />`;
  } else {
    const number = spec.kind === "integer" || spec.kind === "number";
    const bounds = number ? `min="${spec.minimum ?? 0}" step="${spec.kind === "integer" ? "1" : "any"}"` : 'autocomplete="off"';
    control = `<input ${attributes} type="${number ? "number" : "text"}" ${bounds} value="${escapeAttr(value)}" placeholder="${escapeAttr(spec.placeholder || "")}" />`;
  }
  return shell({ id, label: spec.label, control, required, help: escapeHtml(spec.help), inline: spec.kind === "boolean", wide: spec.kind === "json" });
}

function modelField(name, id, attributes, selected) {
  const models = imageModels();
  const missing = selected && !models.some((model) => model.id === selected);
  const control = `
    <select ${attributes}>
      <option value="">${tr("请选择 image 模型", "Select an image model")}</option>
      ${missing ? `<option value="${escapeAttr(selected)}" selected>${tr("原来的模型已不可用", "The previous model is no longer available")}</option>` : ""}
      ${models.map((model) => `<option value="${escapeAttr(model.id)}" ${model.id === selected ? "selected" : ""}>${escapeHtml(model.label)}</option>`).join("")}
    </select>`;
  return shell({ id, label: fieldSpec(name).label, control, required: true, help: `<a href="#llm">${tr("前往 LLM 管理添加或标记 image 模型", "Add or tag image models in LLM Management")}</a>` });
}

function panelHeading(title, description, action = "") {
  return `<div class="panel-heading"><div><h2>${escapeHtml(title)}</h2><p>${escapeHtml(description)}</p></div>${action}</div>`;
}

/** Schema fields of one group, minus the ones the page already shows elsewhere. */
function settingsGroup(group, title, description, { collapsed = false, exclude = [] } = {}) {
  const names = Object.keys(lastStatus.settings_schema || {}).filter((name) => schemaOf(name).group === group && !exclude.includes(name));
  if (!names.length) return "";
  const content = `<div class="form-grid">${names.map(field).join("")}</div>`;
  if (!collapsed) return `<section class="panel settings-panel">${panelHeading(title, description)}${content}</section>`;
  return `
    <details class="panel settings-panel" data-section="${group}" ${openSections.has(group) ? "open" : ""}>
      <summary>${escapeHtml(title)}</summary>
      <p class="settings-description">${escapeHtml(description)}</p>${content}
    </details>`;
}

function operationalFields(moduleId) {
  return `
    <p class="settings-notice"><a href="#settings">${tr("调用额度、计数周期与并发上限 → 全局设置", "Quotas, counting windows & concurrency → Settings")}</a></p>
    ${settingsGroup(moduleId, tr("参数与限制", "Parameters & limits"),
    tr("保存后立即生效，工具参数列表同步更新。列表每行一个值；JSON 用于配置工作流预设。", "Saving immediately updates controls and tool schemas. Lists accept one value per line; JSON configures workflow presets."),
    { collapsed: true, exclude: MODULE_FIELDS[moduleId] })}`;
}

// ---------------------------------------------------------------- pages

function dashboardPage() {
  return `
    <section class="dashboard-grid">
      ${lanAccessCard()}
      <article class="panel span-2">
        ${panelHeading(t("dashboard.moduleSwitches"), t("dashboard.moduleSwitchesDesc"))}
        <div class="module-switch-grid">${Object.keys(MODULE_SWITCHES).map(moduleSwitchCard).join("")}</div>
      </article>
      <article class="panel span-2">
        ${panelHeading(t("dashboard.identityTitle"), t("dashboard.identityDesc"), '<span class="status-pill success">admin</span>')}
        <div class="status-grid">
          ${statusFact(t("dashboard.service"), `${lastStatus.server.name} ${lastStatus.server.version}`)}
          ${statusFact(t("dashboard.address"), `${lastStatus.server.host}:${lastStatus.server.port}`)}
          ${statusFact(t("dashboard.webui"), lastStatus.webui.enabled ? t("dashboard.webuiOwned") : t("dashboard.localConfig"))}
          ${statusFact(t("dashboard.agent"), t("dashboard.agentCount", { count: currentAgents().length }))}
        </div>
      </article>
      <article class="panel span-2">
        ${panelHeading(t("dashboard.envTitle"), t("dashboard.envDesc"))}
        <div class="check-list">${environmentRows()}</div>
      </article>
    </section>`;
}

function callerIsAdmin(name) {
  return name === DEFAULT_OPEN_CALLER || currentAgents().some((agent) => agent.name === name && agent.caller.role === "admin");
}

/** Older gateways have no such field; the card is then left out. */
function lanAccessCard() {
  if (!schemaOf(LAN_ACCESS_FIELD)) return "";
  const open = normalizeBool(getValue(LAN_ACCESS_FIELD));
  const caller = getValue(OPEN_CALLER_FIELD).trim() || DEFAULT_OPEN_CALLER;
  const admin = callerIsAdmin(caller);
  const pending = LAN_ACCESS_FIELD in draft.fields || OPEN_CALLER_FIELD in draft.fields;
  const who = `<strong>${escapeHtml(caller)}</strong>${admin ? tr("（管理员）", " (administrator)") : tr(" ", "")}`;
  let state;
  if (!open) state = tr(`打开后，这些请求以 ${who}身份执行。`, `When on, those requests run as ${who}.`);
  else if (pending) state = tr(`保存后，这些请求以 ${who}身份执行。`, `After saving, those requests run as ${who}.`);
  else state = tr(`当前这些请求以 ${who}身份执行。`, `Those requests currently run as ${who}.`);
  if (open && admin) state += tr("局域网内任何设备都有管理员权限。", " Any device on the local network has administrator access.");
  return `
    <article class="panel span-2 lan-card ${open ? "enabled" : ""}">
      <div class="lan-main">
        <div id="lan-access-text">
          <h2>${tr("局域网免认证", "Open access on the local network")}</h2>
          <p>${tr("局域网内的设备不带密钥也能调用 MCP 工具。", "Devices on the local network can call MCP tools without a token.")}</p>
          <p class="lan-state">${state}</p>
        </div>
        ${switchControl({ id: "toggle-lan-access", name: LAN_ACCESS_FIELD, checked: open, label: tr("局域网免认证", "Open access on the local network"), describedBy: "lan-access-text" })}
      </div>
      ${schemaOf(OPEN_CALLER_FIELD) ? `<button type="button" class="link-button" data-goto="${OPEN_CALLER_FIELD}">${tr("更换执行身份", "Change this identity")}</button>` : ""}
    </article>`;
}

function moduleSwitchCard(moduleId) {
  const enabled = moduleEnabled(moduleId);
  const missing = moduleProblems(moduleId).length;
  const state = [enabled ? "" : t("module.disabled"), missing ? t("module.missing", { count: missing }) : enabled ? t("module.enabledReady") : ""].filter(Boolean).join(" · ");
  return `
    <div class="module-card ${enabled ? "enabled" : ""} ${enabled && missing ? "incomplete" : ""}">
      <div><strong>${pageLabel(moduleId)}</strong><span>${state}</span></div>
      ${moduleToggle(moduleId)}
    </div>`;
}

function statusFact(label, value) {
  return `<div class="status-fact"><span>${label}</span><strong>${escapeHtml(value)}</strong></div>`;
}

function environmentRows() {
  const env = lastStatus.environment || {};
  return [
    ["Python", env.python?.available, env.python?.output],
    ["Config main", env.config_main?.exists, env.config_main?.path],
    ["Config user", env.config_user?.exists, env.config_user?.path],
    ["Agent config", env.agent_config_dir?.exists, env.agent_config_dir?.path],
    ["Artifacts", env.artifact_root?.exists, env.artifact_root?.path],
    ["Database", env.database_path?.exists, env.database_path?.path],
  ].map(([label, ok, detail]) => `
    <div class="check-row">
      <span class="status-dot ${ok ? "ok" : "warn"}"></span>
      <strong>${label}</strong>
      <span>${escapeHtml(detail || "-")}</span>
    </div>`).join("");
}

function settingsPage() {
  return `
    <p class="settings-notice">${tr("保存到 SQLite 后立即生效，正在执行的任务继续使用原配置。额度填写 0 表示不限次数。", "Saved to SQLite and applied immediately. Running jobs keep their original settings. A quota of 0 means unlimited.")}</p>
    ${settingsGroup("quotas", tr("调用额度与并发", "Quotas & concurrency"), tr("分别设置每位调用者的额度、计数周期与同时执行的任务数量。", "Configure per-caller quotas, counting windows and concurrent jobs."))}
    ${settingsGroup("storage", tr("文件与审计", "Artifacts & audit"), tr("管理文件访问链接、大小和新文件的有效期。", "Manage download links, size limits and expiry for new artifacts."), { collapsed: true })}
    ${settingsGroup("policy", tr("MCP 权限与调用者", "MCP permissions & callers"), tr("MCP 认证独立于 WebUI 登录。登录密钥与开发模式仍通过环境变量配置。", "MCP authentication is separate from WebUI login. The login key and development mode are configured through environment variables."), { collapsed: true })}`;
}

function moduleHeading(moduleId, title = pageLabel(moduleId), description = moduleEnabled(moduleId) ? t("module.enabledDesc") : t("module.disabledDesc")) {
  return panelHeading(title, description, moduleToggle(moduleId));
}

function modulePage(moduleId) {
  return `
    <section class="panel">
      ${moduleHeading(moduleId)}
      <div class="form-grid">${MODULE_FIELDS[moduleId].map(field).join("")}</div>
    </section>
    ${operationalFields(moduleId)}`;
}

function currentWorkflow() {
  if (customWorkflow) return "custom";
  const path = getValue("LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH").trim();
  return Object.keys(WORKFLOWS).find((id) => WORKFLOWS[id].path && WORKFLOWS[id].path === path) || "custom";
}

function workflowLabel(id) {
  return id === "custom" ? tr("自定义", "Custom") : WORKFLOWS[id].label;
}

function workflowFields() {
  const id = currentWorkflow();
  return `
    <h3>${t("localimage.modelFields", { workflow: workflowLabel(id) })}</h3>
    <div class="form-grid">${WORKFLOWS[id].fields.map(field).join("")}</div>`;
}

function localImagePage() {
  const selected = currentWorkflow();
  return `
    <section class="panel">
      ${moduleHeading("localimage", "ComfyUI", t("localimage.desc"))}
      <div class="segmented" id="workflowSelect" role="group" aria-label="${tr("工作流", "Workflow")}">
        ${Object.keys(WORKFLOWS).map((id) => `<button type="button" data-workflow="${id}" aria-pressed="${id === selected}">${workflowLabel(id)}</button>`).join("")}
      </div>
      <div class="form-grid">${MODULE_FIELDS.localimage.map(field).join("")}</div>
      <div class="subsection" id="workflowFields">${workflowFields()}</div>
      <details class="advanced" data-section="localimage-timeouts" ${openSections.has("localimage-timeouts") ? "open" : ""}>
        <summary>${t("localimage.advanced")}</summary>
        <div class="form-grid">${LOCAL_IMAGE_TIMEOUT_FIELDS.map(field).join("")}</div>
      </details>
    </section>
    ${operationalFields("localimage")}`;
}

function matrixPage() {
  const active = selectedAgent();
  activeAgent = active?.name || null;
  return `
    <section class="matrix-layout">
      <article class="panel">
        ${moduleHeading("matrix", "Matrix")}
        <div class="form-grid single">${MODULE_FIELDS.matrix.map(field).join("")}</div>
      </article>
      <article class="panel">
        ${panelHeading("Agent", t("matrix.desc"), `<button type="button" class="agent-add" data-add-agent title="${t("addAgentTitle")}" aria-label="${t("addAgentTitle")}">+</button>`)}
        ${active ? `<div class="agent-bar" role="group" aria-label="Agent">
          ${currentAgents().map((agent) => `<button type="button" class="agent-tab ${agent.enabled ? "enabled" : ""}" data-agent="${escapeAttr(agent.name)}" aria-pressed="${agent === active}">${escapeHtml(agent.name)}</button>`).join("")}
        </div>` : ""}
        ${active ? agentPanel(active) : emptyState(t("noAgentTitle"), t("noAgentBody"))}
      </article>
    </section>
    ${operationalFields("matrix")}`;
}

function agentPanel(agent) {
  const matrixOn = agent.enabled && agent.matrix.enabled;
  return `
    <div class="agent-panel">
      <div class="agent-panel-head">
        <div><h3>${escapeHtml(agent.name)}</h3><p>${agent.has_config ? t("existingConfig") : t("newConfig")}</p></div>
        <button type="button" class="secondary danger" data-remove-agent>${t("remove")}</button>
      </div>
      <div class="form-grid">
        ${agentCheck("enabled", t("agentEnabled"), agent.enabled)}
        ${shell({
    id: "agent-caller-role", label: tr("调用者角色", "Caller role"),
    control: `<select ${described("agent-caller-role")} data-agent-field="caller.role">${["role_play", "admin"].map((role) => `<option value="${role}" ${agent.caller.role === role ? "selected" : ""}>${role}</option>`).join("")}</select>`,
  })}
        ${agentSecret("caller.gateway_token", "Gateway Token", agent.caller.gateway_token, agent.caller.gateway_token_configured, agent.enabled)}
        ${agentCheck("matrix.enabled", tr("使用 Matrix 发送账号", "Use Matrix sender account"), agent.matrix.enabled)}
        ${agentSecret("matrix.access_token", "Matrix Access Token", agent.matrix.access_token, agent.matrix.access_token_configured, matrixOn, agent.matrix.enabled)}
        ${agentText("matrix.account", "Matrix Account", agent.matrix.account, matrixOn, agent.matrix.enabled)}
        ${agentText("matrix.homeserver", tr("账号专用 Homeserver（留空使用模块地址）", "Account homeserver (blank uses module URL)"), agent.matrix.homeserver)}
        ${agentCheck("caller.shared_artifact_read", t("sharedArtifactRead"), agent.caller.shared_artifact_read)}
      </div>
      <div class="tool-checks" role="group" aria-labelledby="agent-tools-title">
        <strong id="agent-tools-title">${t("highRiskTools")}</strong>
        ${HIGH_RISK_TOOLS.map((tool) => `<label><input type="checkbox" data-tool="${tool}" ${agent.high_risk_tools.includes(tool) ? "checked" : ""} /><span>${tool}</span></label>`).join("")}
      </div>
    </div>`;
}

function agentControlId(path) {
  return `agent-${path.replace(/\W/g, "-")}`;
}

function agentCheck(path, label, checked) {
  const id = agentControlId(path);
  return shell({ id, label, inline: true, control: `<input ${described(id)} type="checkbox" data-agent-field="${path}" ${checked ? "checked" : ""} />` });
}

function agentSecret(path, label, value, configured, enforced, required = true) {
  const id = agentControlId(path);
  const control = `<input ${described(id)} type="password" autocomplete="new-password" data-agent-field="${path}" value="${escapeAttr(value)}" placeholder="${configured ? t("configuredReplace") : ""}" ${enforced && !configured ? 'aria-required="true"' : ""} />`;
  return shell({ id, label, required, control, help: configured ? "" : tr("未配置", "Not configured") });
}

function agentText(path, label, value, enforced = false, required = false) {
  const id = agentControlId(path);
  return shell({ id, label, required, control: `<input ${described(id)} type="text" autocomplete="off" spellcheck="false" data-agent-field="${path}" value="${escapeAttr(value)}" ${enforced ? 'aria-required="true"' : ""} />` });
}

function llmPage() {
  const providers = llmProviders();
  if (activeProvider === null) activeProvider = providers[0]?.id || "";
  const provider = savedProvider(activeProvider);
  const values = providerValues(activeProvider);
  const mark = (id) => (providerChanged(id) ? tr("（未保存）", " (unsaved)") : "");
  const input = (id, label, value, extra) => shell({ id, label, required: true, control: `<input ${described(id)} ${extra} value="${escapeAttr(value)}" />` });
  return `
    <section class="panel llm-panel">
      ${panelHeading(tr("服务商", "Providers"), tr("配置 OpenAI 兼容地址和密钥，然后获取模型列表。这一页的修改用页内按钮保存。", "Configure an OpenAI-compatible address and API key, then fetch models. Changes here are saved with the buttons on this page."),
    `<button type="button" class="secondary" id="newProvider">+ ${tr("新增", "New")}</button>`)}
      <div class="form-grid">
        <div class="field">
          <label for="providerSelect">${tr("选择服务商", "Select provider")}</label>
          <select id="providerSelect">
            <option value="">${tr("新增服务商", "New provider")}${mark("")}</option>
            ${providers.map((item) => `<option value="${escapeAttr(item.id)}" ${item.id === activeProvider ? "selected" : ""}>${escapeHtml(item.name)}${mark(item.id)}</option>`).join("")}
          </select>
        </div>
        ${input("providerName", tr("名称", "Name"), values.name, 'autocomplete="off"')}
        ${input("providerUrl", "API Base URL", values.base_url, 'autocomplete="off" spellcheck="false" placeholder="https://api.example.com/v1"')}
        ${input("providerKey", "API Key", values.api_key, `type="password" autocomplete="new-password" placeholder="${provider?.key_configured ? t("configuredReplace") : "sk-..."}"`)}
      </div>
      <div class="panel-actions">
        ${provider ? `<button type="button" class="secondary danger" id="deleteProvider">${t("remove")}</button>` : ""}
        <button type="button" class="secondary" id="discardProvider">${tr("放弃修改", "Discard")}</button>
        <button type="button" class="secondary" id="fetchModels">${tr("获取模型列表", "Fetch models")}</button>
        <button type="button" id="saveProvider">${tr("保存服务商", "Save provider")}</button>
      </div>
    </section>
    ${provider ? modelPanel() : ""}`;
}

function modelPanel() {
  const rows = modelRows(activeProvider);
  return `
    <section class="panel llm-panel">
      ${panelHeading(`${tr("模型", "Models")} (${rows.length})`, tr("勾选添加使用，并设置 text / image 标签。image 表示可用于远程生图。", "Check models to add and set text / image tags. Use image for remote image generation."))}
      <div class="model-toolbar">
        <input id="modelSearch" type="search" value="${escapeAttr(llm.query)}" placeholder="${tr("搜索模型", "Search models")}" aria-label="${tr("搜索模型", "Search models")}" />
        <input id="manualModel" value="${escapeAttr(llm.manual)}" autocomplete="off" spellcheck="false" placeholder="${tr("手动输入模型 ID", "Enter a model ID manually")}" aria-label="${tr("模型 ID", "Model ID")}" />
        <button type="button" class="secondary" id="addManualModel">${tr("添加模型", "Add model")}</button>
      </div>
      <div class="model-list">
        ${rows.map((row, index) => `
          <div class="model-row" data-model-index="${index}">
            <label><input type="checkbox" id="model-add-${index}" data-model-add="${index}" ${row.added ? "checked" : ""} /> ${escapeHtml(row.model_id)}</label>
            <div class="model-tags">${["text", "image"].map((tag) => `<label><input type="checkbox" id="model-${tag}-${index}" data-model-tag="${tag}" data-model="${index}" aria-label="${escapeAttr(`${row.model_id}: ${tag}`)}" ${row.tags.includes(tag) ? "checked" : ""} /> <span class="model-tag">${tag}</span></label>`).join("")}</div>
          </div>`).join("")}
        <p id="noModels" class="model-empty" hidden></p>
      </div>
      <div class="panel-actions"><button type="button" id="saveModels">${tr("保存模型选择和标签", "Save model selection & tags")}</button></div>
    </section>`;
}

function filterModels() {
  const rows = [...document.querySelectorAll("[data-model-index]")];
  if (!$("#noModels")) return;
  const query = llm.query.trim().toLowerCase();
  const models = modelRows(activeProvider);
  rows.forEach((row) => { row.hidden = !models[Number(row.dataset.modelIndex)].model_id.toLowerCase().includes(query); });
  $("#noModels").hidden = rows.some((row) => !row.hidden);
  $("#noModels").textContent = rows.length ? tr("没有匹配的模型。", "No matching models.") : tr("获取模型列表，或手动添加模型。", "Fetch the model list or add a model manually.");
}

function emptyState(title, body) {
  return `<div class="empty-state"><strong>${title}</strong><p>${body}</p></div>`;
}

// ---------------------------------------------------------------- requests

function authHeaders() {
  const token = $("#adminToken").value.trim() || sessionStorage.getItem("webui.loginKey") || "";
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function api(path, body) {
  const response = await fetch(`/admin/api/${path}`, body === undefined
    ? { headers: authHeaders() }
    : { method: "POST", headers: { "Content-Type": "application/json", ...authHeaders() }, body: JSON.stringify(body) });
  const payload = await response.json().catch(() => ({}));
  if (response.ok && payload.ok) return payload;
  // Let the key be entered again without leaving the page, so the draft stays.
  if ([401, 403].includes(response.status) && !devMode) $("#authPanel").hidden = false;
  throw new Error(payload.error || response.statusText || tr(`服务返回 ${response.status}`, `The server returned ${response.status}`));
}

/** After a rejected key, go to the box that asks for it again. */
function focusLogin() {
  if (!$("#authPanel").hidden) $("#adminToken").focus();
}

/** Take a new status as the saved values. Drafts stay unless they now equal what is saved. */
function applyStatus(payload) {
  const previous = activeAgent;
  lastStatus = payload;
  devMode ||= !!payload.dev_mode;
  savedFields = { ...(payload.local_env || {}), ...(payload.webui?.owned_fields || {}) };
  savedAgents = normalizeAgents(payload.agents || [], savedFields.MATRIX_HOMESERVER);
  for (const [name, value] of Object.entries(draft.fields)) setField(name, value);
  dropUnchangedAgents();
  activeAgent = currentAgents().some((agent) => agent.name === previous) ? previous : currentAgents()[0]?.name || null;
  applyCatalog(payload.llm?.providers || []);
}

async function loadStatus({ announce = true, discard = false } = {}) {
  if (busy) return;
  setBusy("load");
  try {
    const payload = await api("status");
    if (discard) {
      resetDraft();
      resetLLMDrafts();
    }
    applyStatus(payload);
    if (!devMode) sessionStorage.setItem("webui.loginKey", $("#adminToken").value.trim());
    $("#authPanel").hidden = true;
    renderAll();
    if (announce) showMessage(t("statusLoaded"), "success");
  } catch (error) {
    showMessage(t("loadFailed", { message: error.message }), "danger");
  } finally {
    setBusy(null);
  }
}

function configPayload() {
  const owned = Object.fromEntries(Object.entries(draft.fields).map(([name, value]) => [name, value.trim()]));
  if (!draft.agents) return { owned_fields: owned };
  // Submitting an agent with a Matrix account makes the gateway switch the Matrix module on,
  // unless the request says otherwise. Send the current switch so nothing turns on by itself.
  owned[MODULE_SWITCHES.matrix] ??= String(moduleEnabled("matrix"));
  return { owned_fields: owned, agents: draft.agents.map(trimmedAgent) };
}

/** The gateway has accepted `body`: it is the saved state now, even if the refresh that follows fails. */
function commitDraft(body, result) {
  for (const [name, value] of Object.entries(body.owned_fields)) savedFields[name] = fieldSpec(name).kind === "secret" ? "********" : value;
  Object.assign(savedFields, result.webui?.owned_fields);
  if (body.agents) {
    savedAgents = body.agents.map((agent) => ({
      ...agent,
      has_config: true,
      caller: { ...agent.caller, gateway_token: "", gateway_token_configured: agent.caller.gateway_token_configured || !!agent.caller.gateway_token },
      matrix: { ...agent.matrix, access_token: "", access_token_configured: agent.matrix.access_token_configured || !!agent.matrix.access_token },
    }));
  }
  lastStatus.restart_required ||= Object.keys(body.owned_fields).some((name) => {
    const running = lastStatus.modules?.[moduleIdForSwitch(name)];
    return running && !!running.enabled !== normalizeBool(savedFields[name]);
  });
  resetDraft();
}

async function saveConfig(event) {
  event?.preventDefault();
  if (busy || !lastStatus || !pendingChanges().length) return;
  hideMessage();
  serverProblem = null;
  checking = true;
  updateState();
  if (problems.length) {
    openProblem(problems.find((item) => item.page === currentPage) || problems[0]);
    return;
  }
  const body = configPayload();
  const restart = Object.keys(draft.fields).some(moduleIdForSwitch);
  setBusy("config");
  try {
    const result = await api("config", body);
    commitDraft(body, result);
  } catch (error) {
    serverProblem = locateError(error.message);
    setBusy(null);
    updateState();
    openProblem(serverProblem);
    showMessage(tr(`保存失败，修改仍保留：${error.message}`, `Could not save. Your changes are kept: ${error.message}`), "danger");
    focusLogin();
    return;
  }
  const saved = restart
    ? tr("已保存。模块开关的变化在重启服务后生效。", "Saved. Module switch changes take effect after a restart.")
    : tr("已保存，立即生效。", "Saved and applied.");
  try {
    applyStatus(await api("status"));
    showMessage(saved, "success");
  } catch (error) {
    showMessage(tr(`${saved}但刷新状态失败：${error.message}。可以稍后重新载入。`, `${saved} The status could not be refreshed: ${error.message}. You can reload later.`), "warning");
  }
  renderAll();
  setBusy(null);
}

/** Run one LLM action. These save immediately and never touch the shared draft. */
async function runLLM(action, done) {
  if (busy) return;
  hideMessage();
  setBusy("llm");
  try {
    await action();
    showMessage(done, "success");
  } catch (error) {
    if (/API address|API base address/i.test(error.message)) llmProblems = [llmProblem("providerUrl", error.message)];
    showMessage(error.message, "danger");
  }
  renderAll();
  setBusy(null);
  focusLogin();
}

function llmProblem(id, message) {
  return { page: "llm", message, selector: `#${id}` };
}

function checkProvider() {
  const values = providerValues(activeProvider);
  llmProblems = [
    !values.name.trim() && llmProblem("providerName", requiredMessage()),
    !isHttpUrl(values.base_url.trim()) && llmProblem("providerUrl", tr("请填写 http:// 或 https:// 开头的地址。", "Enter an address that starts with http:// or https://.")),
    !values.api_key.trim() && !savedProvider(activeProvider)?.key_configured && llmProblem("providerKey", requiredMessage()),
  ].filter(Boolean);
  updateState();
  if (llmProblems.length) focusControl(llmProblems[0].selector);
  return !llmProblems.length;
}

async function saveProvider() {
  const id = activeProvider;
  const values = providerValues(id);
  const payload = await api("llm/providers/save", { id: id || undefined, name: values.name.trim(), base_url: values.base_url.trim(), api_key: values.api_key.trim() });
  llm.providers.delete(id);
  activeProvider = payload.provider_id;
  applyCatalog(payload.providers);
}

function saveProviderNow() {
  if (llm.providers.has(activeProvider) && checkProvider()) runLLM(saveProvider, tr("服务商已保存。", "Provider saved."));
}

function fetchModels() {
  const unsaved = llm.providers.has(activeProvider);
  if (unsaved && !checkProvider()) return;
  runLLM(async () => {
    if (unsaved) await saveProvider();
    const payload = await api("llm/discover", { provider_id: activeProvider });
    llm.discovered.set(activeProvider, payload.models);
  }, tr("模型列表已更新，勾选要使用的模型后保存。", "Model list updated. Check the models to use, then save."));
}

function saveModels() {
  const rows = modelRows(activeProvider).filter((row) => row.added);
  const untagged = rows.find((row) => !row.tags.length);
  if (untagged) {
    showMessage(tr(`${untagged.model_id} 至少需要一个标签：text 或 image。`, `${untagged.model_id} needs at least one tag: text or image.`), "danger");
    return;
  }
  runLLM(async () => {
    const payload = await api("llm/models/save", { provider_id: activeProvider, models: rows.map(({ model_id, tags }) => ({ model_id, tags })) });
    applyCatalog(payload.providers);
  }, tr("模型选择已保存。", "Model selection saved."));
}

async function deleteProvider() {
  const provider = savedProvider(activeProvider);
  const count = provider.models.length;
  const confirmed = await askDialog({
    title: tr(`删除服务商 ${provider.name}？`, `Delete provider ${provider.name}?`),
    body: tr(`它的密钥和 ${count} 个模型会一起删除，立即生效，无法撤销。`, `Its API key and ${count} model${count === 1 ? "" : "s"} are deleted with it. This happens immediately and cannot be undone.`),
    confirm: t("remove"), danger: true,
  });
  if (!confirmed) return;
  runLLM(async () => {
    const payload = await api("llm/providers/delete", { provider_id: provider.id });
    activeProvider = null;
    applyCatalog(payload.providers);
  }, tr("服务商已删除。", "Provider deleted."));
}

async function discardProvider() {
  const id = activeProvider;
  const name = savedProvider(id)?.name || tr("新增服务商", "New provider");
  const confirmed = await askDialog({
    title: tr("放弃这个服务商的修改？", "Discard changes to this provider?"),
    body: tr(`${name} 未保存的信息和模型选择会恢复为已保存的内容。`, `Unsaved details and model choices for ${name} go back to what is saved.`),
    confirm: tr("放弃修改", "Discard"), danger: true,
  });
  if (!confirmed) return;
  llm.providers.delete(id);
  llm.models.delete(id);
  llmProblems = [];
  renderPage();
}

function addManualModel() {
  const name = llm.manual.trim();
  if (!name) return $("#manualModel").focus();
  const row = modelRows(activeProvider).find((item) => item.model_id === name) || { model_id: name, tags: ["text"] };
  setModel(activeProvider, { ...row, added: true });
  llm.manual = "";
  llm.query = "";
  renderPage();
  const index = modelRows(activeProvider).findIndex((item) => item.model_id === name);
  $(`[data-model-index="${index}"]`).scrollIntoView({ block: "nearest" });
  $("#manualModel").focus({ preventScroll: true });
}

// ---------------------------------------------------------------- actions

function agentNameError(name) {
  if (!name) return tr("请输入名称。", "Enter a name.");
  if (!/^[A-Za-z0-9_-]+$/.test(name)) return tr("只能包含字母、数字、下划线和连字符。", "Use only letters, numbers, underscores and hyphens.");
  if (RESERVED_AGENT_NAMES.includes(name)) return tr(`${name} 是系统保留的名称，请换一个。`, `${name} is reserved by the gateway. Choose another name.`);
  if (currentAgents().some((agent) => agent.name === name)) return tr(`已经有名为 ${name} 的 agent。`, `An agent named ${name} already exists.`);
  return "";
}

async function addAgent() {
  const name = await askDialog({
    title: t("addAgentTitle"),
    body: tr("名称可用字母、数字、下划线和连字符。新 agent 默认不启用，保存后才会写入配置。", "Use letters, numbers, underscores and hyphens. A new agent starts disabled and is stored when you save."),
    confirm: tr("添加", "Add"),
    input: { label: tr("Agent 名称", "Agent name"), validate: agentNameError },
  });
  if (!name) return;
  // Until the removal is saved, the gateway still holds the credentials of a removed agent with this name.
  const stored = savedAgents.find((agent) => agent.name === name);
  editableAgents().push({
    name,
    enabled: false,
    has_config: !!stored,
    caller: { role: "role_play", shared_artifact_read: false, gateway_token_configured: !!stored?.caller.gateway_token_configured, gateway_token: "" },
    matrix: { enabled: true, account: name, homeserver: "", access_token_configured: !!stored?.matrix.access_token_configured, access_token: "" },
    high_risk_tools: ["matrix_send_text", "matrix_send_image", "matrix_send_audio"],
  });
  dropUnchangedAgents();
  activeAgent = name;
  draftEdited();
  renderPage();
}

async function removeAgent() {
  const agent = selectedAgent();
  if (!agent) return;
  const confirmed = await askDialog({
    title: tr(`删除 agent ${agent.name}？`, `Delete agent ${agent.name}?`),
    body: tr("保存后，它的密钥和授权会一起删除。保存前可以用“放弃修改”恢复。", "Its tokens and permissions are deleted when you save. Until then, Discard brings it back."),
    confirm: t("remove"), danger: true,
  });
  if (!confirmed) return;
  const agents = editableAgents();
  agents.splice(agents.findIndex((item) => item.name === agent.name), 1);
  dropUnchangedAgents();
  activeAgent = currentAgents()[0]?.name || null;
  draftEdited();
  renderPage();
}

async function chooseWorkflow(id) {
  if (id === currentWorkflow()) return;
  if (id === "custom") {
    customWorkflow = true;
    renderPage();
    focusControl('[name="LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH"]');
    return;
  }
  const workflow = WORKFLOWS[id];
  const confirmed = await askDialog({
    title: tr(`改用 ${workflow.label} 工作流？`, `Switch to the ${workflow.label} workflow?`),
    body: tr("工作流路径和模型文件名会换成该工作流的默认值，其他设置不变。保存后生效。", "The workflow path and model file names change to this workflow's defaults. Other settings stay as they are. Applied when you save."),
    confirm: tr("改用", "Switch"),
  });
  if (!confirmed) return;
  customWorkflow = false;
  setField("LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH", workflow.path);
  Object.entries(workflow.defaults).forEach(([name, value]) => setField(name, value));
  draftEdited();
  renderPage();
}

async function reload() {
  if (busy) return;
  if (await confirmDiscard(tr("重新载入并放弃修改？", "Reload and discard changes?"), tr("放弃并重新载入", "Discard and reload"), true)) await loadStatus({ discard: true });
}

async function discard() {
  if (busy || !pendingChanges().length) return;
  if (!await confirmDiscard(tr("放弃所有未保存的修改？", "Discard all unsaved changes?"), tr("放弃修改", "Discard"), false)) return;
  resetDraft();
  hideMessage();
  renderPage();
}

async function disconnect() {
  if (busy) return;
  if (!await confirmDiscard(tr("退出并放弃修改？", "Log out and discard changes?"), tr("放弃并退出", "Discard and log out"), true)) return;
  sessionStorage.removeItem("webui.loginKey");
  $("#adminToken").value = "";
  lastStatus = null;
  savedFields = {};
  savedAgents = [];
  resetDraft();
  resetLLMDrafts();
  activeProvider = null;
  hideMessage();
  $("#authPanel").hidden = false;
  renderAll();
  $("#adminToken").focus();
}

// ---------------------------------------------------------------- events

/** A real edit makes the last server answer and success note outdated. */
function draftEdited() {
  serverProblem = null;
  hideMessage("success");
}

function onEdit(event) {
  const node = event.target;
  const choice = node.type === "checkbox" || node.tagName === "SELECT";
  // Text is handled while typing; the "change" that follows on blur finds nothing new.
  if (busy || (event.type === "input" && choice)) return;
  const value = node.type === "checkbox" ? node.checked : node.value;
  const { agentField, tool, modelAdd, modelTag, model } = node.dataset;

  if (node.name) {
    if (!setField(node.name, String(value))) return;
    draftEdited();
    if (choice) renderPage();
    else {
      if (node.name === "LOCAL_IMAGE_COMFYUI_WORKFLOW_PATH") updateWorkflow();
      updateState();
    }
  } else if (agentField || tool) {
    if (agentField && getDeep(selectedAgent(), agentField) === value) return;
    editAgent((agent) => {
      if (agentField) setDeep(agent, agentField, value);
      else agent.high_risk_tools = [...agent.high_risk_tools.filter((name) => name !== tool), ...(value ? [tool] : [])];
    });
    draftEdited();
    if (agentField && choice) renderPage();
    else updateState();
  } else if (PROVIDER_FIELDS[node.id]) {
    if (providerValues(activeProvider)[PROVIDER_FIELDS[node.id]] === value) return;
    setProviderValue(activeProvider, PROVIDER_FIELDS[node.id], value);
    llmProblems = llmProblems.filter((item) => item.selector !== `#${node.id}`);
    hideMessage("success");
    updateState();
  } else if (modelAdd || modelTag) {
    const row = modelRows(activeProvider)[Number(modelAdd ?? model)];
    if (modelAdd) row.added = value;
    else row.tags = [...row.tags.filter((tag) => tag !== modelTag), ...(value ? [modelTag] : [])];
    setModel(activeProvider, row);
    hideMessage("success");
    updateState();
  } else if (node.id === "providerSelect") {
    activeProvider = value;
    llm.query = "";
    llm.manual = "";
    llmProblems = [];
    renderPage();
  } else if (node.id === "modelSearch") {
    llm.query = value;
    filterModels();
  } else if (node.id === "manualModel") {
    llm.manual = value;
  }
}

/** Follow a typed workflow path in place; re-rendering would interrupt the typing. */
function updateWorkflow() {
  const selected = currentWorkflow();
  document.querySelectorAll("[data-workflow]").forEach((button) => button.setAttribute("aria-pressed", String(button.dataset.workflow === selected)));
  $("#workflowFields").innerHTML = workflowFields();
}

function onClick(event) {
  const button = event.target.closest("button");
  if (!button || button.disabled) return;
  const { agent, workflow, goto, page, problem } = button.dataset;
  if (page) routeTo(page);
  else if (problem) openProblem(problems[Number(problem)]);
  else if (goto) {
    routeTo(pageOf(goto));
    focusControl(`[name="${goto}"]`);
  } else if (workflow) chooseWorkflow(workflow);
  else if (agent) {
    activeAgent = agent;
    renderPage();
  } else if ("addAgent" in button.dataset) addAgent();
  else if ("removeAgent" in button.dataset) removeAgent();
  else if (button.id === "newProvider") {
    activeProvider = "";
    llmProblems = [];
    renderPage();
    $("#providerName").focus();
  } else if (button.id === "saveProvider") saveProviderNow();
  else if (button.id === "fetchModels") fetchModels();
  else if (button.id === "deleteProvider") deleteProvider();
  else if (button.id === "discardProvider") discardProvider();
  else if (button.id === "addManualModel") addManualModel();
  else if (button.id === "saveModels") saveModels();
}

function onKeydown(event) {
  // The LLM page shares the form element, but Enter there must not submit the shared draft.
  if (event.key !== "Enter" || currentPage !== "llm" || event.target.tagName !== "INPUT") return;
  event.preventDefault();
  if (event.target.id === "manualModel" && !event.isComposing) addManualModel();
}

function init() {
  localStorage.removeItem("webui.adminToken");
  $("#adminToken").value = sessionStorage.getItem("webui.loginKey") || "";
  $("#loadStatus").addEventListener("click", () => loadStatus());
  $("#adminToken").addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.isComposing) loadStatus(); });
  $("#refreshStatus").addEventListener("click", reload);
  $("#disconnect").addEventListener("click", disconnect);
  $("#discardDraft").addEventListener("click", discard);
  $("#messageClose").addEventListener("click", () => hideMessage());
  $("#configForm").addEventListener("submit", saveConfig);

  const mount = $("#pageMount");
  mount.addEventListener("input", onEdit);
  mount.addEventListener("change", onEdit);
  mount.addEventListener("keydown", onKeydown);
  for (const region of [mount, $("#validation"), $("#dirtyInfo")]) region.addEventListener("click", onClick);

  $("#dialogForm").addEventListener("submit", submitDialog);
  $("#dialogCancel").addEventListener("click", () => closeDialog(null));
  $("#appDialog").addEventListener("cancel", (event) => {
    event.preventDefault();
    closeDialog(null);
  });
  // "close" arrives late: by then another dialog may already be open, and it must stay.
  $("#appDialog").addEventListener("close", () => { if (!$("#appDialog").open) closeDialog(null); });
  $("#dialogInput").addEventListener("input", () => {
    $("#dialogError").textContent = "";
    $("#dialogInput").removeAttribute("aria-invalid");
  });

  $("#themeSelect").addEventListener("change", (event) => {
    localStorage.setItem("webui.theme", event.target.value);
    applyTheme();
  });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);
  $("#languageSelect").addEventListener("change", (event) => {
    localStorage.setItem("webui.language", event.target.value);
    hideMessage("success");
    applyStaticI18n();
    renderAll();
  });
  window.addEventListener("hashchange", () => routeTo(location.hash.slice(1), true));
  window.addEventListener("beforeunload", (event) => {
    if (!pendingChanges().length && !llmChanged()) return;
    event.preventDefault();
    event.returnValue = "";
  });

  applyTheme();
  applyStaticI18n();
  buildNav();
  routeTo(location.hash.slice(1), true);
  initializeAuth();
}

async function initializeAuth() {
  try {
    const auth = await (await fetch("/admin/api/auth")).json();
    devMode = !!auth.dev_mode;
    if (devMode || $("#adminToken").value) await loadStatus({ announce: false });
    if (!devMode && !auth.login_configured) showMessage(tr("请设置 HOME_MCP_LOGIN_KEY，或通过 HOME_MCP_DEV_MODE=true 启用开发模式。", "Set HOME_MCP_LOGIN_KEY, or enable development mode with HOME_MCP_DEV_MODE=true."), "warning");
  } catch (error) {
    showMessage(error.message, "danger");
  }
}

// ---------------------------------------------------------------- helpers

function normalizeBool(value) {
  return ["1", "true", "yes", "on"].includes(String(value || "").toLowerCase());
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/`/g, "&#96;");
}

init();
