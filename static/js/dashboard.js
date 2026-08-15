(function () {
  const chatLog = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("message-input");
  const fileInput = document.getElementById("file-input");
  const attachBtn = document.getElementById("attach-btn");
  const micBtn = document.getElementById("mic-btn");
  const fileChip = document.getElementById("file-chip");
  const csrfToken = document.getElementById("csrf-token-field").value;
  const conversationIdField = document.getElementById("conversation-id-field");
  const sidebarList = document.getElementById("chat-sidebar-list");

  let pendingFile = null;

  function scrollToBottom() {
    chatLog.scrollTop = chatLog.scrollHeight;
  }

  // Blue -> purple -> pink spectrum, matching the app's signature gradient.
  const CHART_COLORS = [
    "#4c7dff", "#7b6ef6", "#b267e8", "#e458c9",
    "#ff3d9a", "#8db2ff", "#ff8fc7", "#6690ff",
  ];
  const AXIS_TEXT = "#8f90b8";
  const GRID_LINE = "rgba(255,255,255,0.07)";

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function nowTimestamp() {
    const d = new Date();
    const month = d.toLocaleString("en-US", { month: "short" });
    const time = d.toLocaleString("en-US", { hour: "2-digit", minute: "2-digit", hour12: true });
    return `${month} ${d.getDate()}, ${time}`;
  }

  // --- Markdown rendering for assistant replies (Claude-style rich text) ---
  function renderMarkdown(text) {
    const div = document.createElement("div");
    div.className = "md-body";
    if (typeof marked !== "undefined" && typeof DOMPurify !== "undefined") {
      marked.setOptions({ breaks: true, gfm: true });
      const rawHtml = marked.parse(text || "");
      div.innerHTML = DOMPurify.sanitize(rawHtml, { ADD_ATTR: ["target"] });
    } else {
      const p = document.createElement("p");
      p.className = "chat-text";
      p.textContent = text || "";
      div.appendChild(p);
    }
    return div;
  }

  function renderCharts(container, charts) {
    charts.forEach((chart, idx) => {
      const panel = document.createElement("div");
      panel.className = "chart-panel";

      const head = document.createElement("div");
      head.className = "chart-panel-head";
      head.textContent = chart.title || "Chart";
      panel.appendChild(head);

      const canvasWrap = document.createElement("div");
      canvasWrap.className = "chart-canvas-wrap";
      panel.appendChild(canvasWrap);
      container.appendChild(panel);

      if (typeof Chart === "undefined") {
        canvasWrap.innerHTML = `<p class="dashboard-error">Chart library failed to load - check your internet connection.</p>`;
        return;
      }

      const canvas = document.createElement("canvas");
      canvas.className = "chart-canvas";
      canvas.id = `chart-${Date.now()}-${idx}`;
      canvasWrap.appendChild(canvas);

      new Chart(canvas.getContext("2d"), {
        type: chart.type,
        data: {
          labels: chart.labels,
          datasets: [
            {
              label: chart.label || "",
              data: chart.data,
              backgroundColor: chart.type === "pie" ? CHART_COLORS : CHART_COLORS[idx % CHART_COLORS.length],
              borderColor: chart.type === "line" ? "#ff3d9a" : "rgba(255,255,255,0.08)",
              borderWidth: chart.type === "line" ? 2.5 : 1,
              pointBackgroundColor: "#ff3d9a",
              pointRadius: chart.type === "line" ? 3 : 0,
              fill: chart.type === "line" ? false : true,
              tension: 0.35,
              borderRadius: chart.type === "bar" ? 6 : 0,
            },
          ],
        },
        options: {
          responsive: true,
          plugins: {
            title: { display: false },
            legend: {
              display: chart.type === "pie",
              labels: { color: AXIS_TEXT, font: { family: "Inter", size: 11 }, boxWidth: 10, padding: 10 },
            },
          },
          scales: chart.type === "pie" ? {} : {
            x: { ticks: { color: AXIS_TEXT, font: { size: 10 } }, grid: { color: GRID_LINE } },
            y: { beginAtZero: true, ticks: { color: AXIS_TEXT, font: { size: 10 } }, grid: { color: GRID_LINE } },
          },
        },
      });
    });
  }

  function renderDashboardBlock(dashboard, messageId) {
    const wrap = document.createElement("div");
    wrap.className = "dashboard-block";

    if (dashboard.error) {
      wrap.innerHTML = `<p class="dashboard-error">${escapeHtml(dashboard.error)}</p>`;
      return wrap;
    }

    const head = document.createElement("div");
    head.className = "dashboard-block-head";

    const titleSpan = document.createElement("span");
    titleSpan.className = "dbh-title";
    titleSpan.innerHTML = `<span class="dbh-dot"></span> Dashboard built by your agent`;
    head.appendChild(titleSpan);

    if (messageId) {
      const link = document.createElement("a");
      link.className = "dbh-export-link";
      link.href = `/api/dashboard/${messageId}/export.xlsx`;
      link.innerHTML = `&#8681; Download for Power BI`;
      link.title = "Download as an .xlsx workbook - open it in Power BI Desktop via Get Data > Excel Workbook";
      head.appendChild(link);
    }

    wrap.appendChild(head);

    const body = document.createElement("div");
    body.className = "dashboard-block-body";
    wrap.appendChild(body);

    if (dashboard.summary) {
      const s = dashboard.summary;
      const kpi = document.createElement("div");
      kpi.className = "kpi-strip";
      kpi.innerHTML = `
        <div class="kpi-tile"><span class="kpi-tile-value">${s.rows ?? "—"}</span><span class="kpi-tile-label">Rows</span></div>
        <div class="kpi-tile"><span class="kpi-tile-value">${s.columns ?? "—"}</span><span class="kpi-tile-label">Columns</span></div>
        <div class="kpi-tile"><span class="kpi-tile-value">${s.numeric_columns ?? "—"}</span><span class="kpi-tile-label">Numeric</span></div>
        <div class="kpi-tile"><span class="kpi-tile-value">${s.missing_values_pct ?? 0}%</span><span class="kpi-tile-label">Missing</span></div>
      `;
      body.appendChild(kpi);
    }

    if (dashboard.charts && dashboard.charts.length) {
      const chartsGrid = document.createElement("div");
      chartsGrid.className = "charts-grid";
      body.appendChild(chartsGrid);
      renderCharts(chartsGrid, dashboard.charts);
    } else if (dashboard.note) {
      const p = document.createElement("p");
      p.className = "dashboard-error";
      p.textContent = dashboard.note;
      body.appendChild(p);
    }

    return wrap;
  }

  function appendMessage({ id, role, content, dashboard, attachment_name, timestamp }) {
    const row = document.createElement("div");
    row.className = `chat-row role-${role}`;

    if (role === "user") {
      const bubble = document.createElement("div");
      bubble.className = "chat-user-bubble";
      if (attachment_name) {
        const chip = document.createElement("div");
        chip.className = "attachment-chip";
        chip.textContent = `\uD83D\uDCCE ${attachment_name}`;
        bubble.appendChild(chip);
      }
      if (content) {
        const p = document.createElement("p");
        p.className = "chat-text";
        p.style.margin = "0";
        p.textContent = content;
        bubble.appendChild(p);
      }
      row.appendChild(bubble);
      if (timestamp) {
        const ts = document.createElement("div");
        ts.className = "msg-timestamp";
        ts.textContent = timestamp;
        row.appendChild(ts);
      }
    } else {
      const block = document.createElement("div");
      block.className = "chat-assistant-block";

      const avatar = document.createElement("div");
      avatar.className = "chat-assistant-avatar";
      avatar.textContent = "D";
      block.appendChild(avatar);

      const contentWrap = document.createElement("div");
      contentWrap.className = "chat-assistant-content";

      const name = document.createElement("div");
      name.className = "chat-assistant-name";
      name.textContent = "DashGen BI Agent";
      contentWrap.appendChild(name);

      if (attachment_name) {
        const chip = document.createElement("div");
        chip.className = "attachment-chip";
        chip.textContent = `\uD83D\uDCCE ${attachment_name}`;
        contentWrap.appendChild(chip);
      }
      if (content) {
        contentWrap.appendChild(renderMarkdown(content));
      }
      if (timestamp) {
        const ts = document.createElement("div");
        ts.className = "msg-timestamp";
        ts.textContent = timestamp;
        contentWrap.appendChild(ts);
      }

      block.appendChild(contentWrap);
      row.appendChild(block);
    }

    // The auto-generated dashboard (if any) always renders as its own
    // full-width report panel, never squeezed inside a chat bubble - this
    // holds whichever role the backend happened to attach it to (today
    // that's the user's turn, when a file is attached to their message).
    if (dashboard) {
      row.appendChild(renderDashboardBlock(dashboard, id));
    }

    chatLog.appendChild(row);
    scrollToBottom();
  }

  function appendThinking() {
    const row = document.createElement("div");
    row.className = "chat-row role-assistant";
    row.id = "thinking-row";

    const wrap = document.createElement("div");
    wrap.className = "chat-thinking-row";
    wrap.innerHTML = `
      <div class="chat-assistant-avatar">D</div>
      <div class="chat-thinking"><span class="dot"></span><span class="dot"></span><span class="dot"></span></div>
    `;
    row.appendChild(wrap);
    chatLog.appendChild(row);
    scrollToBottom();
  }

  function removeThinking() {
    const el = document.getElementById("thinking-row");
    if (el) el.remove();
  }

  // --- Sidebar: prepend a newly-created conversation (lazy-created on the
  // first message of a "New chat"), mark it active, and wire up its delete
  // button - so the UI stays in sync without a full page reload. ---
  function prependSidebarItem(conversationId, title) {
    if (!sidebarList) return;

    const emptyNotice = sidebarList.querySelector(".chat-sidebar-empty");
    if (emptyNotice) emptyNotice.remove();

    sidebarList.querySelectorAll(".chat-sidebar-item.active").forEach((el) => {
      el.classList.remove("active");
    });

    const item = document.createElement("div");
    item.className = "chat-sidebar-item active";
    item.dataset.conversationId = String(conversationId);

    const link = document.createElement("a");
    link.className = "chat-sidebar-link";
    link.href = `/dashboard/${conversationId}`;

    const titleSpan = document.createElement("span");
    titleSpan.className = "chat-sidebar-title";
    titleSpan.textContent = title || "New chat";
    link.appendChild(titleSpan);

    const timeSpan = document.createElement("span");
    timeSpan.className = "chat-sidebar-time";
    timeSpan.textContent = "just now";
    link.appendChild(timeSpan);

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "chat-sidebar-delete";
    deleteBtn.title = "Delete chat";
    deleteBtn.dataset.conversationId = String(conversationId);
    deleteBtn.innerHTML = "&times;";
    wireDeleteButton(deleteBtn);

    item.appendChild(link);
    item.appendChild(deleteBtn);
    sidebarList.insertBefore(item, sidebarList.firstChild);
  }

  function wireDeleteButton(btn) {
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      e.stopPropagation();
      const id = btn.dataset.conversationId;
      if (!window.confirm("Delete this chat? This can't be undone.")) return;

      try {
        const res = await fetch(`/api/conversations/${id}/delete`, {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
        });
        const data = await res.json();
        if (!res.ok || !data.deleted) return;

        if (conversationIdField.value === id) {
          // We just deleted the conversation we're currently looking at.
          window.location.href = data.next_url;
          return;
        }
        const item = btn.closest(".chat-sidebar-item");
        if (item) item.remove();
      } catch (err) {
        // Network hiccup - leave the item in place rather than guess.
      }
    });
  }

  document.querySelectorAll(".chat-sidebar-delete").forEach(wireDeleteButton);

  // --- Sidebar: mobile drawer toggle ---
  const sidebarToggleBtn = document.getElementById("sidebar-toggle-btn");
  const sidebarEl = document.getElementById("chat-sidebar");
  const sidebarOverlay = document.getElementById("sidebar-overlay");
  if (sidebarToggleBtn && sidebarEl && sidebarOverlay) {
    const closeSidebar = () => {
      sidebarEl.classList.remove("open");
      sidebarOverlay.classList.add("hidden");
      sidebarToggleBtn.setAttribute("aria-expanded", "false");
    };
    sidebarToggleBtn.addEventListener("click", () => {
      const open = sidebarEl.classList.toggle("open");
      sidebarOverlay.classList.toggle("hidden", !open);
      sidebarToggleBtn.setAttribute("aria-expanded", String(open));
    });
    sidebarOverlay.addEventListener("click", closeSidebar);
  }

  // --- Load existing conversation history ---
  // The server already includes a "Welcome back" greeting (once per login)
  // and a first-time tip (when there's truly no history yet) as synthetic
  // entries in this same list - see routes_main.py's dashboard() view.
  const initialMessages = window.__INITIAL_MESSAGES__ || [];
  initialMessages.forEach(appendMessage);
  scrollToBottom();

  // --- File attach ---
  attachBtn.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    pendingFile = fileInput.files[0] || null;
    if (pendingFile) {
      fileChip.textContent = `\uD83D\uDCCE ${pendingFile.name}  \u2715`;
      fileChip.classList.remove("hidden");
    } else {
      fileChip.classList.add("hidden");
    }
  });
  fileChip.addEventListener("click", () => {
    pendingFile = null;
    fileInput.value = "";
    fileChip.classList.add("hidden");
  });

  // --- Voice input (Web Speech API - Chrome/Edge) ---
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognizer = null;
  let listening = false;

  if (SpeechRecognition) {
    recognizer = new SpeechRecognition();
    recognizer.continuous = false;
    recognizer.interimResults = false;
    recognizer.lang = "en-US";

    recognizer.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      input.value = (input.value ? input.value + " " : "") + transcript;
      input.dispatchEvent(new Event("input"));
    };
    recognizer.onend = () => {
      listening = false;
      micBtn.classList.remove("recording");
    };
    recognizer.onerror = () => {
      listening = false;
      micBtn.classList.remove("recording");
    };
  }

  micBtn.addEventListener("click", () => {
    if (!recognizer) {
      alert("Voice input isn't supported in this browser. Try Chrome or Edge.");
      return;
    }
    if (listening) {
      recognizer.stop();
      return;
    }
    listening = true;
    micBtn.classList.add("recording");
    recognizer.start();
  });

  // --- Textarea behavior ---
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 160) + "px";
  });

  // --- Submit ---
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const message = input.value.trim();
    if (!message && !pendingFile) return;

    appendMessage({
      role: "user",
      content: message,
      attachment_name: pendingFile ? pendingFile.name : null,
      timestamp: nowTimestamp(),
    });

    const formData = new FormData();
    formData.append("message", message);
    formData.append("csrf_token", csrfToken);
    formData.append("conversation_id", conversationIdField.value || "");
    if (pendingFile) formData.append("file", pendingFile);

    input.value = "";
    input.style.height = "auto";
    pendingFile = null;
    fileInput.value = "";
    fileChip.classList.add("hidden");

    appendThinking();

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        body: formData,
      });
      const data = await res.json();
      removeThinking();

      if (!res.ok) {
        appendMessage({
          role: "assistant",
          content: data.error || "Something went wrong. Please try again.",
        });
        return;
      }

      if (data.is_new_conversation && data.conversation_id) {
        conversationIdField.value = String(data.conversation_id);
        window.history.replaceState(null, "", `/dashboard/${data.conversation_id}`);
        prependSidebarItem(data.conversation_id, data.conversation_title);
      }

      appendMessage({
        id: data.id,
        role: "assistant",
        content: data.reply,
        dashboard: data.dashboard,
        timestamp: data.timestamp,
      });
    } catch (err) {
      removeThinking();
      appendMessage({
        role: "assistant",
        content: "Network error - please check your connection and try again.",
      });
    }
  });
})();
