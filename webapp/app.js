(function () {
  const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
  const inTelegram = Boolean(tg && (tg.initData || (tg.platform && tg.platform !== "unknown")));

  const els = {
    lead: document.getElementById("lead"),
    dot: document.getElementById("status-dot"),
    connection: document.getElementById("connection-text"),
    userName: document.getElementById("user-name"),
    platform: document.getElementById("platform"),
    version: document.getElementById("version"),
    theme: document.getElementById("theme"),
    serverStatus: document.getElementById("server-status"),
    checkedAt: document.getElementById("checked-at"),
    refreshBtn: document.getElementById("refresh-btn"),
    sendBtn: document.getElementById("send-btn"),
  };

  function formatUser(user) {
    if (!user) return "Гость Telegram";
    const name = [user.first_name, user.last_name].filter(Boolean).join(" ");
    if (user.username) return name ? name + " (@" + user.username + ")" : "@" + user.username;
    return name || "Пользователь Telegram";
  }

  function themeLabel(scheme) {
    if (scheme === "dark") return "Тёмная";
    if (scheme === "light") return "Светлая";
    return scheme || "Системная";
  }

  function setConnection(kind, text, lead) {
    els.dot.className = "dot " + kind;
    els.connection.textContent = text;
    els.lead.textContent = lead;
  }

  function hostedOnGitHubPages() {
    return /\.github\.io$/i.test(window.location.hostname);
  }

  async function loadServerStatus() {
    if (hostedOnGitHubPages()) {
      els.serverStatus.textContent = "Страница приложения открыта с GitHub";
      return { ok: true, bot_polling: false, hosted: "github-pages" };
    }
    try {
      const response = await fetch("api/status", { cache: "no-store" });
      if (!response.ok) throw new Error("bad status");
      const data = await response.json();
      if (data && data.ok) {
        els.serverStatus.textContent = data.bot_polling ? "Бот на связи" : "Сервер отвечает";
        return data;
      }
      throw new Error("not ok");
    } catch (err) {
      els.serverStatus.textContent = "Сервер бота недоступен с этой страницы";
      return null;
    }
  }

  async function render() {
    if (tg) {
      tg.ready();
      tg.expand();
    }

    const user = tg && tg.initDataUnsafe ? tg.initDataUnsafe.user : null;
    els.userName.textContent = inTelegram ? formatUser(user) : "Откройте из Telegram";
    els.platform.textContent =
      tg && tg.platform && tg.platform !== "unknown" ? tg.platform : "браузер";
    els.version.textContent = tg && tg.version ? tg.version : "—";
    els.theme.textContent = themeLabel(tg && tg.colorScheme);
    els.checkedAt.textContent = new Date().toLocaleString("ru-RU");

    const server = await loadServerStatus();

    if (inTelegram && server && server.hosted === "github-pages") {
      setConnection(
        "ok",
        "Бот подключён",
        "Приложение открыто внутри Telegram и работает с GitHub."
      );
    } else if (inTelegram && server && server.ok) {
      setConnection(
        "ok",
        "Бот подключён",
        "Приложение открыто внутри Telegram, сервер бота отвечает."
      );
    } else if (inTelegram) {
      setConnection(
        "pending",
        "Telegram на связи",
        "Приложение открыто в Telegram, но сервер бота сейчас не ответил."
      );
    } else if (server && server.ok) {
      setConnection(
        "pending",
        "Сервер работает",
        "Страница открыта вне Telegram. В боте она покажет данные вашего аккаунта."
      );
    } else {
      setConnection(
        "bad",
        "Нет подключения",
        "Не удалось связаться ни с Telegram, ни с сервером бота."
      );
    }

    const canSend = Boolean(tg && typeof tg.sendData === "function" && inTelegram && tg.initData);
    els.sendBtn.hidden = !canSend;
  }

  els.refreshBtn.addEventListener("click", function () {
    render();
  });

  els.sendBtn.addEventListener("click", function () {
    if (!tg) return;
    const payload = {
      source: "mini-app",
      status: els.connection.textContent,
      checked_at: new Date().toISOString(),
    };
    tg.sendData(JSON.stringify(payload));
  });

  render();
})();
