(() => {
  // Navigation & Global DOM
  const navTabs = document.querySelectorAll(".nav-tab");
  const views = {
    chat: document.getElementById("view-chat"),
    builder: document.getElementById("view-builder"),
    evals: document.getElementById("view-evals"),
    tools: document.getElementById("view-tools"),
  };

  const agentListEl = document.getElementById("agent-list");
  const agentCountBadge = document.getElementById("agent-count-badge");
  const langflowSidebarListEl = document.getElementById("langflow-sidebar-list");
  const refreshLfSidebarBtn = document.getElementById("refresh-lf-sidebar-btn");
  const toolListEl = document.getElementById("tool-list");
  const toolCountBadge = document.getElementById("tool-count-badge");
  const panesGridEl = document.getElementById("panes-grid");
  const stageEmptyEl = document.getElementById("stage-empty");
  const paneCountLabel = document.getElementById("pane-count-label");
  const modelBadge = document.getElementById("model-badge");
  const statusDot = document.getElementById("status-dot");

  const broadcastForm = document.getElementById("broadcast-form");
  const broadcastInput = document.getElementById("broadcast-input");
  const broadcastBtn = document.getElementById("broadcast-btn");
  const quickNewAgentBtn = document.getElementById("quick-new-agent-btn");
  const emptyNewAgentBtn = document.getElementById("empty-new-agent-btn");

  // Builder DOM
  const builderTitle = document.getElementById("builder-title");
  const agentForm = document.getElementById("agent-form");
  const editingAgentIdInput = document.getElementById("editing-agent-id");
  const agentNameInput = document.getElementById("agent-name-input");
  const agentDescInput = document.getElementById("agent-desc-input");
  const agentBackendSelect = document.getElementById("agent-backend-select");
  const agentModelSelect = document.getElementById("agent-model-select");
  const agentInstructionInput = document.getElementById("agent-instruction-input");
  const simpleToolCheckboxesEl = document.getElementById("simple-tool-checkboxes");
  const modeSimpleBtn = document.getElementById("mode-simple-btn");
  const modeWorkflowBtn = document.getElementById("mode-workflow-btn");
  const simpleSection = document.getElementById("simple-builder-section");
  const workflowSection = document.getElementById("workflow-builder-section");
  const langflowSection = document.getElementById("langflow-builder-section");
  const refreshLfBuilderBtn = document.getElementById("refresh-lf-builder-btn");
  const lfFlowSelect = document.getElementById("lf-flow-select");
  const lfFlowIdInput = document.getElementById("lf-flow-id-input");
  const lfUrlInput = document.getElementById("lf-url-input");
  const wfEntrySelect = document.getElementById("wf-entry-select");
  const wfMaxHopsInput = document.getElementById("wf-max-hops");
  const wfAutoLayoutBtn = document.getElementById("wf-auto-layout-btn");
  const wfAddNodeBtn = document.getElementById("wf-add-node-btn");
  const wfAddEdgeBtn = document.getElementById("wf-add-edge-btn");
  const wfValidationBanner = document.getElementById("wf-validation-banner");
  const wfCanvasEl = document.getElementById("wf-canvas");
  const wfEdgesSvg = document.getElementById("wf-edges-svg");
  const wfNodesLayer = document.getElementById("wf-nodes-layer");
  const connectHint = document.getElementById("connect-hint");
  const cancelConnectBtn = document.getElementById("cancel-connect-btn");
  const selectedNodeBadge = document.getElementById("selected-node-badge");
  const wfNodeEditorEl = document.getElementById("wf-node-editor");
  const wfEdgesListEl = document.getElementById("wf-edges-list");
  const agentModalError = document.getElementById("agent-modal-error");
  const saveAgentBtn = document.getElementById("save-agent-btn");
  const resetBuilderBtn = document.getElementById("reset-builder-btn");

  // Evals DOM
  const evalAgentSelect = document.getElementById("eval-agent-select");
  const evalBackendSelect = document.getElementById("eval-backend-select");
  const runEvalsBtn = document.getElementById("run-evals-btn");
  const evalSummaryBar = document.getElementById("eval-summary-bar");
  const toggleNewEvalBtn = document.getElementById("toggle-new-eval-btn");
  const newEvalForm = document.getElementById("new-eval-form");
  const evalNameInput = document.getElementById("eval-name-input");
  const evalRouteInput = document.getElementById("eval-route-input");
  const evalPromptInput = document.getElementById("eval-prompt-input");
  const evalToolsInput = document.getElementById("eval-tools-input");
  const evalContainsInput = document.getElementById("eval-contains-input");
  const evalForbiddenInput = document.getElementById("eval-forbidden-input");
  const evalCasesListEl = document.getElementById("eval-cases-list");
  const evalResultsListEl = document.getElementById("eval-results-list");
  const evalRunStatus = document.getElementById("eval-run-status");

  // API Tools DOM
  const toolForm = document.getElementById("tool-form");
  const toolNameInput = document.getElementById("tool-name-input");
  const toolMethodSelect = document.getElementById("tool-method-select");
  const toolTimeoutInput = document.getElementById("tool-timeout-input");
  const toolUrlInput = document.getElementById("tool-url-input");
  const toolDescInput = document.getElementById("tool-desc-input");
  const toolHeadersInput = document.getElementById("tool-headers-input");
  const addParamBtn = document.getElementById("add-param-btn");
  const toolParamsListEl = document.getElementById("tool-params-list");
  const toolModalError = document.getElementById("tool-modal-error");
  const toolTestOutput = document.getElementById("tool-test-output");
  const saveToolBtn = document.getElementById("save-tool-btn");

  const STARTER_PROMPTS = [
    { label: "Unread emails", prompt: "What unread emails do I have right now?" },
    {
      label: "CloudScale invoice",
      prompt:
        "How much is the CloudScale invoice, when is it due, and is there any discount available?",
    },
    { label: "Saved drafts", prompt: "Show me all saved drafts." },
  ];

  const SIMPLE_PRESETS = {
    invoice: {
      name: "Invoice Auditor",
      description: "Checks billing emails, due dates, line items, and discounts.",
      backend: "langgraph",
      instruction:
        "You are a financial and invoice auditor. Search the inbox for invoices and billing messages, read full threads, extract exact amounts, due dates, and discount terms, and cite sender and subject.",
      tools: ["search_emails", "read_thread"],
    },
    scheduler: {
      name: "Meeting Scheduler",
      description: "Tracks meeting reschedule requests and drafts calendar replies.",
      backend: "adk",
      instruction:
        "You are a scheduling assistant. Search emails for meeting invites or reschedule requests, read the full thread to verify proposed time slots, and draft polite confirmation replies using create_draft when asked.",
      tools: ["search_emails", "read_thread", "create_draft", "list_drafts"],
    },
    blank: {
      name: "",
      description: "",
      backend: "langgraph",
      instruction: "",
      tools: ["search_emails", "read_thread", "create_draft", "list_drafts", "update_draft"],
    },
  };

  let agents = [];
  let availableTools = [];
  let availableModels = [];
  let defaultModel = "gemini-3.5-flash-lite";
  let evalCases = [];
  let evalRuns = [];
  const openPanes = new Map();

  let builderMode = "workflow";
  let wfDraft = createDefaultWorkflow("router");
  let selectedNodeId = wfDraft.nodes[0].id;
  let connectingFromNodeId = null;
  let validateTimer = null;
  let toolParamsDraft = [];

  function makeId() {
    return crypto.randomUUID ? crypto.randomUUID() : String(Date.now() + Math.random());
  }

  function switchView(viewName) {
    navTabs.forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.view === viewName)
    );
    Object.entries(views).forEach(([k, el]) => {
      el.classList.toggle("hidden", k !== viewName);
    });
    if (viewName === "builder" && builderMode === "workflow") {
      renderWorkflowBuilder();
    } else if (viewName === "evals") {
      loadEvalsData();
    }
  }

  navTabs.forEach((btn) =>
    btn.addEventListener("click", () => switchView(btn.dataset.view))
  );

  function createDefaultWorkflow(kind = "router") {
    if (kind === "sequential") {
      return {
        mode: "workflow",
        entry_node: "researcher",
        max_hops: 6,
        nodes: [
          {
            id: "researcher",
            name: "Inbox Researcher",
            kind: "llm",
            model: defaultModel,
            instruction:
              "Search the inbox and read relevant threads to gather exact facts, senders, dates, and numbers.",
            tools: ["search_emails", "read_thread"],
            x: 50,
            y: 145,
          },
          {
            id: "writer",
            name: "Action & Draft Writer",
            kind: "llm",
            model: defaultModel,
            instruction:
              "Using the gathered facts, produce a clear executive summary and create a draft locally if requested.",
            tools: ["create_draft", "list_drafts"],
            x: 360,
            y: 145,
          },
        ],
        edges: [
          {
            id: "e_seq_1",
            source: "researcher",
            target: "writer",
            condition_type: "always",
            condition_value: "",
            label: "Next step",
          },
          {
            id: "e_seq_2",
            source: "writer",
            target: "__end__",
            condition_type: "always",
            condition_value: "",
            label: "Finish",
          },
        ],
      };
    }

    if (kind === "api_enrich") {
      const apiTools = availableTools.filter((t) => !t.builtin).map((t) => t.name);
      const firstApi = apiTools[0] ? [apiTools[0]] : ["search_emails"];
      return {
        mode: "workflow",
        entry_node: "fetcher",
        max_hops: 6,
        nodes: [
          {
            id: "fetcher",
            name: "API Data Fetcher",
            kind: "llm",
            model: defaultModel,
            instruction: "Use the available API/mailbox tools to fetch relevant data.",
            tools: firstApi,
            x: 50,
            y: 145,
          },
          {
            id: "summarizer",
            name: "Email & Summary Drafter",
            kind: "llm",
            model: defaultModel,
            instruction: "Combine fetched data with email context and summarize clearly.",
            tools: ["search_emails", "create_draft"],
            x: 360,
            y: 145,
          },
        ],
        edges: [
          {
            id: "e_api_1",
            source: "fetcher",
            target: "summarizer",
            condition_type: "always",
            condition_value: "",
            label: "Enrich",
          },
          {
            id: "e_api_2",
            source: "summarizer",
            target: "__end__",
            condition_type: "always",
            condition_value: "",
            label: "Finish",
          },
        ],
      };
    }

    return {
      mode: "workflow",
      entry_node: "classifier",
      max_hops: 6,
      nodes: [
        {
          id: "classifier",
          name: "Intent Router",
          kind: "router",
          model: defaultModel,
          instruction:
            "Classify the request. Include 'ROUTE:BILLING' for invoices/payments/costs, or 'ROUTE:GENERAL' otherwise.",
          tools: [],
          x: 45,
          y: 150,
        },
        {
          id: "billing_node",
          name: "Billing Expert",
          kind: "llm",
          model: defaultModel,
          instruction:
            "Search and read invoice emails and report exact amounts, due dates, and discounts.",
          tools: ["search_emails", "read_thread"],
          x: 355,
          y: 45,
        },
        {
          id: "general_node",
          name: "General Assistant",
          kind: "llm",
          model: defaultModel,
          instruction:
            "Search emails, read threads, or create local drafts to fulfill the user's request.",
          tools: ["search_emails", "read_thread", "create_draft"],
          x: 355,
          y: 255,
        },
      ],
      edges: [
        {
          id: "e_r_1",
          source: "classifier",
          target: "billing_node",
          condition_type: "contains",
          condition_value: "ROUTE:BILLING",
          label: "Billing",
        },
        {
          id: "e_r_2",
          source: "classifier",
          target: "general_node",
          condition_type: "default",
          condition_value: "",
          label: "General",
        },
        {
          id: "e_r_3",
          source: "billing_node",
          target: "__end__",
          condition_type: "always",
          condition_value: "",
          label: "Done",
        },
        {
          id: "e_r_4",
          source: "general_node",
          target: "__end__",
          condition_type: "always",
          condition_value: "",
          label: "Done",
        },
      ],
    };
  }

  function updatePaneCount() {
    const count = openPanes.size;
    paneCountLabel.textContent = `${count} ${count === 1 ? "pane" : "panes"}`;
    stageEmptyEl.classList.toggle("hidden", count > 0);
    panesGridEl.classList.toggle("hidden", count === 0);
    broadcastBtn.disabled = count === 0;
  }

  async function loadHealth() {
    try {
      const res = await fetch("/api/health");
      const data = await res.json();
      modelBadge.textContent = data.model || "unknown";
      statusDot.classList.toggle("ok", Boolean(data.configured));
      statusDot.classList.toggle("err", !data.configured);
      statusDot.title = data.configured
        ? "API key configured"
        : "Missing GOOGLE_API_KEY in .env";
    } catch {
      modelBadge.textContent = "offline";
      statusDot.classList.add("err");
    }
  }

  async function loadCatalog() {
    const res = await fetch("/api/agents");
    const data = await res.json();
    agents = data.agents || [];
    availableTools = data.tools || [];
    availableModels = data.models || [];
    defaultModel = data.default_model || defaultModel;

    agentCountBadge.textContent = String(agents.length);
    toolCountBadge.textContent = String(availableTools.length);
    populateModelSelect(agentModelSelect, defaultModel);
    renderToolCheckboxes(simpleToolCheckboxesEl);
    renderAgentSidebar();
    renderToolSidebar();
    populateEvalAgentSelect();
  }

  function populateModelSelect(selectEl, selectedValue) {
    selectEl.innerHTML = "";
    const seen = new Set();
    for (const m of availableModels) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label || m.id;
      selectEl.appendChild(opt);
      seen.add(m.id);
    }
    if (selectedValue && !seen.has(selectedValue)) {
      const opt = document.createElement("option");
      opt.value = selectedValue;
      opt.textContent = selectedValue;
      selectEl.appendChild(opt);
    }
    selectEl.value = selectedValue || defaultModel;
  }

  function renderToolCheckboxes(container, selected = null, onChange = null) {
    const chosen = new Set(selected || availableTools.map((t) => t.name));
    container.innerHTML = "";
    for (const tool of availableTools) {
      const label = document.createElement("label");
      label.className = "tool-check";
      label.title = tool.description || "";

      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = tool.name;
      input.checked = chosen.has(tool.name);
      if (onChange) {
        input.addEventListener("change", () => {
          const picked = Array.from(
            container.querySelectorAll("input[type='checkbox']:checked")
          ).map((el) => el.value);
          onChange(picked);
        });
      }

      const code = document.createElement("code");
      code.textContent = tool.name;

      label.append(input, code);
      container.appendChild(label);
    }
  }

  function isAgentOpen(agentId) {
    for (const pane of openPanes.values()) {
      if (pane.agent.id === agentId) return true;
    }
    return false;
  }

  function renderAgentSidebar() {
    agentListEl.innerHTML = "";
    for (const agent of agents) {
      const card = document.createElement("article");
      const active = isAgentOpen(agent.id);
      card.className = `agent-card${active ? " active" : ""}`;
      card.dataset.agentId = agent.id;

      const top = document.createElement("div");
      top.className = "agent-card-top";

      const title = document.createElement("div");
      title.className = "agent-card-title";
      title.textContent = agent.name;

      const actions = document.createElement("div");
      actions.className = "agent-card-actions";

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = active ? "btn btn-sm btn-secondary" : "btn btn-sm btn-primary";
      openBtn.textContent = active ? "+ Another" : "Open";
      openBtn.addEventListener("click", () => openAgentPane(agent));
      actions.appendChild(openBtn);

      if (!agent.builtin) {
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "btn btn-sm btn-secondary";
        editBtn.textContent = "Edit";
        editBtn.addEventListener("click", () => openEditAgent(agent));
        actions.appendChild(editBtn);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "icon-btn";
        delBtn.title = "Delete custom agent";
        delBtn.textContent = "×";
        delBtn.addEventListener("click", () => deleteCustomAgent(agent.id));
        actions.appendChild(delBtn);
      } else if (agent.workflow && agent.workflow.mode === "workflow") {
        const viewBtn = document.createElement("button");
        viewBtn.type = "button";
        viewBtn.className = "btn btn-sm btn-secondary";
        viewBtn.textContent = "View Flow";
        viewBtn.title = "Inspect or clone workflow in Builder";
        viewBtn.addEventListener("click", () => openEditAgent(agent));
        actions.appendChild(viewBtn);
      }

      top.append(title, actions);

      const desc = document.createElement("p");
      desc.className = "agent-card-desc";
      desc.textContent = agent.description;

      const badges = document.createElement("div");
      badges.className = "agent-card-badges";

      const backendBadge = document.createElement("span");
      backendBadge.className = `badge ${agent.backend}`;
      backendBadge.textContent =
        agent.backend === "langgraph"
          ? "LangGraph"
          : agent.backend === "langflow"
          ? "Langflow"
          : "ADK";
      badges.appendChild(backendBadge);

      const isWorkflow = agent.workflow && agent.workflow.mode === "workflow";
      if (isWorkflow) {
        const wfBadge = document.createElement("span");
        wfBadge.className = "badge workflow";
        wfBadge.textContent = `${agent.workflow.nodes.length}-node flow`;
        badges.appendChild(wfBadge);
      } else {
        const toolsBadge = document.createElement("span");
        toolsBadge.className = "badge";
        toolsBadge.textContent = `${(agent.tools || []).length} tools`;
        badges.appendChild(toolsBadge);
      }

      card.append(top, desc, badges);
      agentListEl.appendChild(card);
    }
  }

  function renderToolSidebar() {
    toolListEl.innerHTML = "";
    for (const tool of availableTools) {
      const card = document.createElement("div");
      card.className = "tool-sidebar-card";

      const top = document.createElement("div");
      top.className = "agent-card-top";

      const title = document.createElement("div");
      title.className = "agent-card-title";
      title.textContent = tool.name;

      const actions = document.createElement("div");
      actions.className = "agent-card-actions";

      const badge = document.createElement("span");
      badge.className = `badge ${tool.builtin ? "" : "api"}`;
      badge.textContent = tool.builtin ? "mailbox" : `${tool.method || "API"}`;
      actions.appendChild(badge);

      if (!tool.builtin) {
        const testBtn = document.createElement("button");
        testBtn.type = "button";
        testBtn.className = "btn btn-sm btn-secondary";
        testBtn.textContent = "Test";
        testBtn.addEventListener("click", () => quickTestApiTool(tool));
        actions.appendChild(testBtn);

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "icon-btn";
        delBtn.title = "Delete custom API tool";
        delBtn.textContent = "×";
        delBtn.addEventListener("click", () => deleteCustomTool(tool.name));
        actions.appendChild(delBtn);
      }

      top.append(title, actions);

      const desc = document.createElement("p");
      desc.className = "agent-card-desc";
      desc.textContent = tool.description || tool.url || "";

      card.append(top, desc);
      toolListEl.appendChild(card);
    }
  }

  async function quickTestApiTool(tool) {
    const args = {};
    for (const p of tool.params || []) {
      if (p.required) {
        const val = window.prompt(
          `Enter value for '${p.name}' (${p.type}):`,
          p.default != null ? String(p.default) : "1"
        );
        if (val === null) return;
        args[p.name] =
          p.type === "integer"
            ? parseInt(val, 10)
            : p.type === "number"
            ? parseFloat(val)
            : p.type === "boolean"
            ? val.toLowerCase() === "true"
            : val;
      }
    }
    const res = await fetch(`/api/tools/${encodeURIComponent(tool.name)}/test`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ args }),
    });
    const data = await res.json();
    toolTestOutput.textContent = JSON.stringify(data, null, 2);
    toolTestOutput.classList.remove("hidden");
  }

  async function deleteCustomTool(toolName) {
    const res = await fetch(`/api/tools/${encodeURIComponent(toolName)}`, {
      method: "DELETE",
    });
    if (res.ok) await loadCatalog();
  }

  async function deleteCustomAgent(agentId) {
    const res = await fetch(`/api/agents/${encodeURIComponent(agentId)}`, {
      method: "DELETE",
    });
    if (!res.ok) return;
    for (const [paneId, pane] of Array.from(openPanes.entries())) {
      if (pane.agent.id === agentId) closePane(paneId);
    }
    await loadCatalog();
  }

  /* ======================== Chat Panes & Guardrails ======================== */
  function parseSseBuffer(buffer, onEvent) {
    const blocks = buffer.split("\n\n");
    const remainder = blocks.pop() ?? "";
    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventName = "message";
      const dataLines = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
      }
      if (dataLines.length === 0) continue;
      try {
        onEvent(eventName, JSON.parse(dataLines.join("\n")));
      } catch {
        onEvent(eventName, { raw: dataLines.join("\n") });
      }
    }
    return remainder;
  }

  function openAgentPane(agent) {
    const paneId = makeId();
    const paneEl = document.createElement("section");
    paneEl.className = "agent-pane";
    paneEl.dataset.paneId = paneId;
    paneEl.dataset.agentId = agent.id;

    const header = document.createElement("div");
    header.className = "pane-header";

    const titleWrap = document.createElement("div");
    titleWrap.className = "pane-title-wrap";

    const title = document.createElement("h3");
    title.className = "pane-title";
    title.textContent = agent.name;

    const sub = document.createElement("div");
    sub.className = "pane-sub";
    const modelTag = document.createElement("span");
    modelTag.className = "badge";
    modelTag.textContent = agent.model;
    sub.appendChild(modelTag);

    if (agent.workflow && agent.workflow.mode === "workflow") {
      const wfTag = document.createElement("span");
      wfTag.className = "badge workflow";
      wfTag.textContent = `${agent.workflow.nodes.length}-node flow`;
      sub.appendChild(wfTag);
    }

    const sessionTag = document.createElement("span");
    sub.appendChild(sessionTag);
    titleWrap.append(title, sub);

    const controls = document.createElement("div");
    controls.className = "pane-controls";

    const backendSelect = document.createElement("select");
    backendSelect.className = "pane-backend-select";
    backendSelect.ariaLabel = `Backend for ${agent.name}`;
    backendSelect.innerHTML = agent.langflow_flow_id
      ? '<option value="langflow">Langflow</option><option value="adk">ADK</option><option value="langgraph">LangGraph</option>'
      : '<option value="adk">ADK</option><option value="langgraph">LangGraph</option>';
    backendSelect.value = agent.backend || "adk";

    const clearBtn = document.createElement("button");
    clearBtn.type = "button";
    clearBtn.className = "btn btn-sm btn-secondary";
    clearBtn.textContent = "Clear";

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "icon-btn";
    closeBtn.title = "Close pane";
    closeBtn.textContent = "×";

    controls.append(backendSelect, clearBtn, closeBtn);
    header.append(titleWrap, controls);

    const body = document.createElement("div");
    body.className = "pane-messages-wrap";

    const empty = document.createElement("div");
    empty.className = "pane-empty";
    const emptyDesc = document.createElement("p");
    emptyDesc.textContent = agent.description;
    const chips = document.createElement("div");
    chips.className = "prompt-chips";

    const messagesEl = document.createElement("div");
    messagesEl.className = "messages";

    const composerWrap = document.createElement("div");
    composerWrap.className = "pane-composer-wrap";

    const form = document.createElement("form");
    form.className = "composer";

    const textarea = document.createElement("textarea");
    textarea.rows = 1;
    textarea.placeholder = `Message ${agent.name}...`;

    const composerActions = document.createElement("div");
    composerActions.className = "composer-actions";

    const stopBtn = document.createElement("button");
    stopBtn.type = "button";
    stopBtn.className = "btn btn-sm btn-danger hidden";
    stopBtn.textContent = "Stop";

    const sendBtn = document.createElement("button");
    sendBtn.type = "submit";
    sendBtn.className = "btn btn-sm btn-primary";
    sendBtn.textContent = "Send";

    composerActions.append(stopBtn, sendBtn);
    form.append(textarea, composerActions);
    composerWrap.appendChild(form);

    const paneState = {
      id: paneId,
      agent,
      sessionId: makeId(),
      controller: null,
      el: paneEl,
      body,
      empty,
      messagesEl,
      sessionTag,
      backendSelect,
      textarea,
      sendBtn,
      stopBtn,
    };

    sessionTag.textContent = `session: ${paneState.sessionId.slice(0, 8)}`;

    const ANALYTICS_PROMPTS = [
      {
        label: "Multi-Insight + Multi-Charts",
        prompt: "Give 3 key insights (customer segment, sales channel, and city revenue) with separate charts for each.",
      },
      {
        label: "Monthly Sales + Excel",
        prompt: "Analyze monthly completed revenue and export a summary and order details workbook to Excel.",
      },
      {
        label: "Interactive HTML Dashboard",
        prompt: "Analyze sales across categories and cities and build a downloadable interactive HTML dashboard.",
      },
    ];
    const HTML_REPORT_PROMPTS = [
      {
        label: "Full Sales HTML Dashboard",
        prompt: "Explore all sales tables and build a complete interactive HTML5 dashboard with KPIs, category & city charts, filterable table, and insights.",
      },
      {
        label: "Customer Cohort Dashboard",
        prompt: "Join customers and completed orders to analyze tier & city revenue, and design an interactive HTML dashboard.",
      },
      {
        label: "Store Visits vs Orders HTML",
        prompt: "Compare store visits, conversion metrics, and revenue across cities in a downloadable interactive HTML dashboard.",
      },
    ];
    const chipsSource =
      agent.id === "data_analyst_workflow"
        ? ANALYTICS_PROMPTS
        : agent.id === "html_report_workflow"
          ? HTML_REPORT_PROMPTS
          : STARTER_PROMPTS;
    for (const item of chipsSource) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip";
      chip.textContent = item.label;
      chip.addEventListener("click", () => sendPaneMessage(paneState, item.prompt));
      chips.appendChild(chip);
    }

    empty.append(emptyDesc, chips);
    body.append(empty, messagesEl);
    paneEl.append(header, body, composerWrap);
    panesGridEl.appendChild(paneEl);
    openPanes.set(paneId, paneState);

    textarea.addEventListener("input", () => {
      textarea.style.height = "auto";
      textarea.style.height = Math.min(textarea.scrollHeight, 120) + "px";
    });
    textarea.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendPaneMessage(paneState, textarea.value);
      }
    });
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      sendPaneMessage(paneState, textarea.value);
    });
    stopBtn.addEventListener("click", () => {
      if (paneState.controller) paneState.controller.abort();
    });
    clearBtn.addEventListener("click", () => {
      if (paneState.controller) paneState.controller.abort();
      paneState.sessionId = makeId();
      paneState.sessionTag.textContent = `session: ${paneState.sessionId.slice(0, 8)}`;
      paneState.messagesEl.innerHTML = "";
      paneState.empty.classList.remove("hidden");
    });
    closeBtn.addEventListener("click", () => closePane(paneId));

    updatePaneCount();
    renderAgentSidebar();
    return paneState;
  }

  function closePane(paneId) {
    const pane = openPanes.get(paneId);
    if (!pane) return;
    if (pane.controller) pane.controller.abort();
    pane.el.remove();
    openPanes.delete(paneId);
    updatePaneCount();
    renderAgentSidebar();
  }

  function setPaneStreaming(pane, active) {
    pane.sendBtn.disabled = active;
    pane.backendSelect.disabled = active;
    pane.stopBtn.classList.toggle("hidden", !active);
  }

  function appendUserBubble(pane, text) {
    pane.empty.classList.add("hidden");
    const wrapper = document.createElement("div");
    wrapper.className = "msg user";

    const role = document.createElement("div");
    role.className = "msg-role";
    role.textContent = "You";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;

    wrapper.append(role, bubble);
    pane.messagesEl.appendChild(wrapper);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function createAssistantBubble(pane, backend) {
    pane.empty.classList.add("hidden");
    const wrapper = document.createElement("div");
    wrapper.className = "msg assistant streaming";

    const role = document.createElement("div");
    role.className = "msg-role";
    role.textContent = `${pane.agent.name} · ${backend.toUpperCase()}`;

    const traceList = document.createElement("div");
    traceList.className = "trace-list hidden";

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = "";

    wrapper.append(role, traceList, bubble);
    pane.messagesEl.appendChild(wrapper);
    pane.body.scrollTop = pane.body.scrollHeight;
    return { wrapper, traceList, bubble };
  }

  function addNodeStep(pane, traceList, payload) {
    traceList.classList.remove("hidden");
    const pill = document.createElement("div");
    pill.className = "wf-step-pill";
    const left = document.createElement("span");
    left.textContent = `▶ Node: ${payload.node_name || payload.node_id} (${payload.node_kind || "llm"})`;
    const right = document.createElement("span");
    right.className = "badge";
    right.textContent = payload.model || "";
    pill.append(left, right);
    traceList.appendChild(pill);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function addRouteStep(pane, traceList, payload) {
    traceList.classList.remove("hidden");
    const pill = document.createElement("div");
    pill.className = "wf-route-pill";
    const targetLabel = payload.target === "__end__" ? "END" : payload.target;
    pill.textContent = `↪ Route: ${payload.source} → ${targetLabel} (${payload.reason || "next"})`;
    traceList.appendChild(pill);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function addToolCall(pane, traceList, name, args) {
    traceList.classList.remove("hidden");
    const details = document.createElement("details");
    details.className = "tool-item";

    const summary = document.createElement("summary");
    const tag = document.createElement("span");
    tag.className = "tool-tag";
    tag.textContent = `⚙ ${name}`;

    const stateText = document.createElement("span");
    stateText.textContent = "running...";

    summary.append(tag, stateText);

    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify({ args }, null, 2);

    details.append(summary, pre);
    traceList.appendChild(details);
    pane.body.scrollTop = pane.body.scrollHeight;
    return { details, stateText, pre };
  }

  function markToolResult(pane, traceList, pendingTools, name, result) {
    const entry = pendingTools.find((t) => t.name === name && !t.done);
    if (entry) {
      entry.done = true;
      entry.el.details.classList.add("done");
      entry.el.stateText.textContent = "completed";
      entry.el.pre.textContent = JSON.stringify({ args: entry.args, result }, null, 2);
      return;
    }

    const created = addToolCall(pane, traceList, name, {});
    created.details.classList.add("done");
    created.stateText.textContent = "completed";
    created.pre.textContent = JSON.stringify({ result }, null, 2);
  }

  function drawCanvasChart(canvas, spec, activeType) {
    const ctx = canvas.getContext("2d");
    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#090d16";
    ctx.fillRect(0, 0, W, H);

    const palette = ["#4f8cff", "#34d399", "#fbbf24", "#f472b6", "#a78bfa", "#38bdf8"];
    const labels = spec.labels || [];
    const series = spec.series || [];
    if (!labels.length || !series.length) return;

    if (activeType === "pie") {
      const vals = (series[0].data || []).map((v) => Math.max(0, Number(v) || 0));
      const total = vals.reduce((a, b) => a + b, 0) || 1;
      const cx = W * 0.34;
      const cy = H * 0.52;
      const r = Math.min(W, H) * 0.33;
      let start = -Math.PI / 2;

      vals.forEach((v, idx) => {
        const slice = (v / total) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, r, start, start + slice);
        ctx.closePath();
        ctx.fillStyle = palette[idx % palette.length];
        ctx.fill();
        start += slice;
      });

      // Donut center
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.45, 0, Math.PI * 2);
      ctx.fillStyle = "#090d16";
      ctx.fill();

      // Legend on right
      ctx.font = "12px system-ui, sans-serif";
      labels.forEach((lbl, idx) => {
        const ly = 36 + idx * 24;
        if (ly > H - 14) return;
        ctx.fillStyle = palette[idx % palette.length];
        ctx.fillRect(W * 0.63, ly - 10, 12, 12);
        ctx.fillStyle = "#e2e8f0";
        const pct = ((vals[idx] / total) * 100).toFixed(1);
        ctx.fillText(`${lbl}: ${vals[idx]} (${pct}%)`, W * 0.63 + 18, ly);
      });
      return;
    }

    // Bar or Line chart
    const padL = 56;
    const padR = 20;
    const padT = 32;
    const padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const allVals = series.flatMap((s) => (s.data || []).map((v) => Number(v) || 0));
    const maxVal = Math.max(1, ...allVals) * 1.12;

    // Grid lines & Y labels
    ctx.font = "11px ui-monospace, monospace";
    for (let i = 0; i <= 4; i++) {
      const y = padT + (plotH * i) / 4;
      const val = ((maxVal * (4 - i)) / 4).toFixed(maxVal >= 100 ? 0 : 1);
      ctx.strokeStyle = "#1e293b";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(W - padR, y);
      ctx.stroke();
      ctx.fillStyle = "#94a3b8";
      ctx.textAlign = "right";
      ctx.fillText(val, padL - 8, y + 4);
    }

    const groupW = plotW / labels.length;
    ctx.textAlign = "center";

    if (activeType === "line") {
      series.forEach((s, sIdx) => {
        const color = palette[sIdx % palette.length];
        ctx.strokeStyle = color;
        ctx.lineWidth = 2.5;
        ctx.beginPath();
        labels.forEach((_, i) => {
          const v = Number((s.data || [])[i]) || 0;
          const x = padL + groupW * (i + 0.5);
          const y = padT + plotH - (v / maxVal) * plotH;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();

        labels.forEach((_, i) => {
          const v = Number((s.data || [])[i]) || 0;
          const x = padL + groupW * (i + 0.5);
          const y = padT + plotH - (v / maxVal) * plotH;
          ctx.fillStyle = color;
          ctx.beginPath();
          ctx.arc(x, y, 4.5, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = "#e2e8f0";
          ctx.fillText(String(v), x, y - 9);
        });
      });
    } else {
      const barGroupW = Math.min(groupW * 0.72, 90);
      const singleBarW = barGroupW / Math.max(1, series.length);
      series.forEach((s, sIdx) => {
        const color = palette[sIdx % palette.length];
        labels.forEach((_, i) => {
          const v = Math.max(0, Number((s.data || [])[i]) || 0);
          const barH = (v / maxVal) * plotH;
          const x = padL + groupW * (i + 0.5) - barGroupW / 2 + sIdx * singleBarW;
          const y = padT + plotH - barH;
          ctx.fillStyle = color;
          ctx.fillRect(x + 1, y, Math.max(4, singleBarW - 2), barH);
          ctx.fillStyle = "#e2e8f0";
          ctx.fillText(String(v), x + singleBarW / 2, y - 5);
        });
      });
    }

    // X-axis labels
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "11px system-ui, sans-serif";
    labels.forEach((lbl, i) => {
      const x = padL + groupW * (i + 0.5);
      ctx.fillText(String(lbl).slice(0, 14), x, H - 18);
    });

    // Series legend
    let lx = padL;
    series.forEach((s, idx) => {
      ctx.fillStyle = palette[idx % palette.length];
      ctx.fillRect(lx, 10, 10, 10);
      ctx.fillStyle = "#cbd5e1";
      ctx.textAlign = "left";
      ctx.fillText(s.name, lx + 14, 19);
      lx += 110;
    });
  }

  function appendChartCard(pane, assistantWrapper, spec) {
    const card = document.createElement("div");
    card.className = "chart-card";

    const head = document.createElement("div");
    head.className = "chart-card-head";

    const title = document.createElement("strong");
    title.style.fontSize = "0.84rem";
    title.textContent = `📊 ${spec.title || "Chart"}`;

    const controls = document.createElement("div");
    controls.className = "chart-controls";

    let currentType = spec.chart_type || "bar";
    const canvas = document.createElement("canvas");
    canvas.className = "chart-canvas";
    canvas.width = 580;
    canvas.height = 270;

    ["bar", "line", "pie"].forEach((t) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `btn btn-sm ${t === currentType ? "btn-primary" : "btn-secondary"}`;
      btn.textContent = t.toUpperCase();
      btn.addEventListener("click", () => {
        currentType = t;
        controls.querySelectorAll("button[data-ctype]").forEach((b) => {
          b.className = `btn btn-sm ${b.dataset.ctype === currentType ? "btn-primary" : "btn-secondary"}`;
        });
        drawCanvasChart(canvas, spec, currentType);
      });
      btn.dataset.ctype = t;
      controls.appendChild(btn);
    });

    const dlBtn = document.createElement("button");
    dlBtn.type = "button";
    dlBtn.className = "btn btn-sm btn-secondary";
    dlBtn.textContent = "⬇ PNG";
    dlBtn.addEventListener("click", () => {
      const a = document.createElement("a");
      a.href = canvas.toDataURL("image/png");
      a.download = `${(spec.title || "chart").replace(/[^a-z0-9_-]+/gi, "_")}.png`;
      a.click();
    });
    controls.appendChild(dlBtn);

    head.append(title, controls);
    card.append(head, canvas);
    assistantWrapper.appendChild(card);
    drawCanvasChart(canvas, spec, currentType);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function appendExportCard(pane, assistantWrapper, exp) {
    const card = document.createElement("div");
    card.className = "export-card";

    const info = document.createElement("div");
    const title = document.createElement("strong");
    title.style.fontSize = "0.84rem";
    title.textContent = `📑 ${exp.title || exp.filename}`;
    const meta = document.createElement("div");
    meta.className = "muted-xs";
    meta.textContent = `Sheets: ${(exp.sheet_names || []).join(", ")} · ${exp.total_rows || 0} rows`;
    info.append(title, meta);

    const link = document.createElement("a");
    link.href = exp.download_url;
    link.download = exp.filename || "report.xlsx";
    link.className = "btn btn-sm btn-primary export-link";
    link.textContent = "⬇ Download Excel (.xlsx)";

    card.append(info, link);
    assistantWrapper.appendChild(card);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function stripRawHtmlBlocks(text) {
    let cleaned = String(text || "");
    // Hide ```html ... ``` fenced code blocks and raw <!DOCTYPE>/<html>/<div>/<table> dumps
    cleaned = cleaned.replace(/```html[\s\S]*?(?:```|$)/gi, "");
    cleaned = cleaned.replace(/<!DOCTYPE\s+html[\s\S]*$/gi, "");
    cleaned = cleaned.replace(/<html[\s\S]*$/gi, "");
    cleaned = cleaned.replace(/<(?:div|table|section|style|script)\b[\s\S]*$/gi, "");
    return cleaned.trim();
  }

  function formatInlineMarkdown(escapedLine) {
    return escapedLine
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*]+)\*(?!\*)/g, "$1<em>$2</em>");
  }

  function renderMarkdownToHtml(rawText) {
    const cleaned = stripRawHtmlBlocks(rawText);
    if (!cleaned) return "";

    // Extract non-html fenced code blocks first
    const codeBlocks = [];
    const withPlaceholders = cleaned.replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)(?:```|$)/g, (_, _lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre><code>${escapeHtml(code.trimEnd())}</code></pre>`);
      return `\n@@CODEBLOCK_${idx}@@\n`;
    });

    const lines = withPlaceholders.split(/\r?\n/);
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i];
      const trimmed = line.trim();

      if (!trimmed) {
        i += 1;
        continue;
      }

      const cbMatch = trimmed.match(/^@@CODEBLOCK_(\d+)@@$/);
      if (cbMatch) {
        out.push(codeBlocks[Number(cbMatch[1])] || "");
        i += 1;
        continue;
      }

      const heading = trimmed.match(/^(#{1,4})\s+(.+)$/);
      if (heading) {
        const lvl = heading[1].length;
        out.push(`<h${lvl}>${formatInlineMarkdown(escapeHtml(heading[2]))}</h${lvl}>`);
        i += 1;
        continue;
      }

      // Markdown table
      if (
        trimmed.startsWith("|") &&
        i + 1 < lines.length &&
        /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])
      ) {
        const parseRow = (r) =>
          r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const headers = parseRow(trimmed);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          bodyRows.push(parseRow(lines[i]));
          i += 1;
        }
        const ths = headers.map((h) => `<th>${formatInlineMarkdown(escapeHtml(h))}</th>`).join("");
        const trs = bodyRows
          .map(
            (r) =>
              `<tr>${headers
                .map((_, idx) => `<td>${formatInlineMarkdown(escapeHtml(r[idx] ?? ""))}</td>`)
                .join("")}</tr>`
          )
          .join("");
        out.push(`<div class="md-table-wrap"><table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table></div>`);
        continue;
      }

      // Unordered list
      if (/^[-*•]\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
          items.push(`<li>${formatInlineMarkdown(escapeHtml(lines[i].trim().replace(/^[-*•]\s+/, "")))}</li>`);
          i += 1;
        }
        out.push(`<ul>${items.join("")}</ul>`);
        continue;
      }

      // Ordered list
      if (/^\d+\.\s+/.test(trimmed)) {
        const items = [];
        while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
          items.push(`<li>${formatInlineMarkdown(escapeHtml(lines[i].trim().replace(/^\d+\.\s+/, "")))}</li>`);
          i += 1;
        }
        out.push(`<ol>${items.join("")}</ol>`);
        continue;
      }

      // Paragraph
      const paraLines = [];
      while (
        i < lines.length &&
        lines[i].trim() &&
        !/^(#{1,4}\s+|[-*•]\s+|\d+\.\s+|\||@@CODEBLOCK_\d+@@$)/.test(lines[i].trim())
      ) {
        paraLines.push(formatInlineMarkdown(escapeHtml(lines[i].trim())));
        i += 1;
      }
      out.push(`<p>${paraLines.join("<br />")}</p>`);
    }

    return out.join("");
  }

  function appendHtmlExportCard(pane, assistantWrapper, exp) {
    const card = document.createElement("div");
    card.className = "export-card html-export-card";

    const head = document.createElement("div");
    head.className = "html-export-head";

    const info = document.createElement("div");
    const title = document.createElement("strong");
    title.style.fontSize = "0.84rem";
    title.textContent = `🌐 ${exp.title || exp.filename}`;
    const meta = document.createElement("div");
    meta.className = "muted-xs";
    if (exp.mode === "interactive_dashboard") {
      meta.textContent = `Interactive HTML5 Dashboard · ${exp.chart_count || 0} chart(s) · ${exp.table_count || 0} table(s) · ${exp.total_rows || 0} rows · ${exp.size_kb || 0} KB`;
    } else if (exp.mode === "custom_dashboard") {
      meta.textContent = `Interactive HTML5 Dashboard · ${exp.size_kb || 0} KB · ${exp.filename}`;
    } else {
      meta.textContent = `${exp.table_count || 0} table(s) · ${exp.total_rows || 0} rows · ${exp.size_kb || ""} Self-contained HTML`;
    }
    info.append(title, meta);

    const actions = document.createElement("div");
    actions.className = "export-actions";

    const previewSrc = exp.preview_url || `${exp.download_url}?inline=true`;

    const preview = document.createElement("a");
    preview.href = previewSrc;
    preview.target = "_blank";
    preview.rel = "noopener";
    preview.className = "btn btn-sm btn-ghost export-link";
    preview.textContent = "👁 Preview HTML";

    const download = document.createElement("a");
    download.href = exp.download_url;
    download.download = exp.filename || "dashboard.html";
    download.className = "btn btn-sm btn-primary export-link";
    download.textContent = "⬇ Download HTML (.html)";

    actions.append(preview, download);
    head.append(info, actions);
    card.append(head);
    assistantWrapper.appendChild(card);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  function appendValidationSummary(pane, assistantWrapper, payload) {
    const details = document.createElement("details");
    details.className = `guardrail-details ${payload.passed ? "passed" : "warn"}`;

    const summary = document.createElement("summary");
    const left = document.createElement("span");
    left.textContent = payload.passed
      ? "🛡 Guardrails Passed"
      : `⚠ Guardrail Notice (${(payload.warnings || []).length})`;

    const right = document.createElement("span");
    const m = payload.metrics || {};
    right.textContent = `${m.latency_ms ?? "-"} ms · ${m.tool_calls ?? 0} tool(s)`;

    summary.append(left, right);

    const pre = document.createElement("pre");
    pre.textContent = JSON.stringify(
      { checks: payload.checks, warnings: payload.warnings, metrics: m },
      null,
      2
    );

    details.append(summary, pre);
    assistantWrapper.appendChild(details);
    pane.body.scrollTop = pane.body.scrollHeight;
  }

  async function sendPaneMessage(pane, text) {
    const trimmed = (text || "").trim();
    if (!trimmed || pane.controller) return;

    const backend = pane.backendSelect.value;
    appendUserBubble(pane, trimmed);
    pane.textarea.value = "";
    pane.textarea.style.height = "auto";

    const assistant = createAssistantBubble(pane, backend);
    assistant.rawText = "";
    const pendingTools = [];
    pane.controller = new AbortController();
    setPaneStreaming(pane, true);

    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: trimmed,
          backend,
          agent_id: pane.agent.id,
          session_id: pane.sessionId,
        }),
        signal: pane.controller.signal,
      });

      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errBody = await response.json();
          detail = errBody.detail || detail;
        } catch {
          // ignore
        }
        throw new Error(detail);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        buffer = parseSseBuffer(buffer, (eventName, payload) => {
          if (eventName === "start" && payload.session_id) {
            pane.sessionId = payload.session_id;
            pane.sessionTag.textContent = `session: ${pane.sessionId.slice(0, 8)}`;
          } else if (eventName === "node_start") {
            addNodeStep(pane, assistant.traceList, payload);
          } else if (eventName === "route") {
            addRouteStep(pane, assistant.traceList, payload);
          } else if (eventName === "tool_call") {
            const el = addToolCall(pane, assistant.traceList, payload.name, payload.args || {});
            pendingTools.push({
              name: payload.name,
              args: payload.args || {},
              done: false,
              el,
            });
          } else if (eventName === "tool_result") {
            markToolResult(pane, assistant.traceList, pendingTools, payload.name, payload.result);
          } else if (eventName === "token") {
            assistant.rawText += payload.text || "";
            const rendered = renderMarkdownToHtml(assistant.rawText);
            if (rendered) {
              assistant.bubble.innerHTML = rendered;
            }
            pane.body.scrollTop = pane.body.scrollHeight;
          } else if (eventName === "chart") {
            appendChartCard(pane, assistant.wrapper, payload);
          } else if (eventName === "export") {
            appendExportCard(pane, assistant.wrapper, payload);
          } else if (eventName === "html_export") {
            appendHtmlExportCard(pane, assistant.wrapper, payload);
          } else if (eventName === "validation") {
            appendValidationSummary(pane, assistant.wrapper, payload);
          } else if (eventName === "error") {
            const errBox = document.createElement("div");
            errBox.className = "error-banner";
            errBox.textContent = payload.message || "Streaming error occurred.";
            assistant.wrapper.appendChild(errBox);
          }
        });
      }
    } catch (err) {
      if (err.name === "AbortError") {
        if (!assistant.bubble.textContent) assistant.bubble.textContent = "[Stopped]";
      } else {
        const errBox = document.createElement("div");
        errBox.className = "error-banner";
        errBox.textContent = err.message || "Request failed.";
        assistant.wrapper.appendChild(errBox);
      }
    } finally {
      assistant.wrapper.classList.remove("streaming");
      pane.controller = null;
      setPaneStreaming(pane, false);
      pane.body.scrollTop = pane.body.scrollHeight;
    }
  }

  /* ======================== Drag & Drop Workflow Builder ======================== */
  function syncBuilderSections() {
    const isLangflow = agentBackendSelect.value === "langflow";
    langflowSection.classList.toggle("hidden", !isLangflow);
    simpleSection.classList.toggle("hidden", isLangflow || builderMode !== "simple");
    workflowSection.classList.toggle("hidden", isLangflow || builderMode !== "workflow");
    modeSimpleBtn.disabled = isLangflow;
    modeWorkflowBtn.disabled = isLangflow;
    if (!isLangflow && builderMode === "workflow") renderWorkflowBuilder();
  }

  function setBuilderMode(mode) {
    builderMode = mode;
    modeSimpleBtn.classList.toggle("active", mode === "simple");
    modeWorkflowBtn.classList.toggle("active", mode === "workflow");
    syncBuilderSections();
  }

  agentBackendSelect.addEventListener("change", syncBuilderSections);

  modeSimpleBtn.addEventListener("click", () => setBuilderMode("simple"));
  modeWorkflowBtn.addEventListener("click", () => setBuilderMode("workflow"));

  function scheduleWorkflowValidation() {
    if (validateTimer) clearTimeout(validateTimer);
    validateTimer = setTimeout(runWorkflowValidation, 180);
  }

  async function runWorkflowValidation() {
    if (builderMode !== "workflow") return;
    try {
      const res = await fetch("/api/workflows/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ workflow: wfDraft }),
      });
      const data = await res.json();
      if (!data.valid) {
        wfValidationBanner.className = "validation-banner invalid";
        wfValidationBanner.textContent = `✕ Validation Error: ${(data.errors || []).join(" · ")}`;
      } else if (data.warnings && data.warnings.length > 0) {
        wfValidationBanner.className = "validation-banner warn";
        wfValidationBanner.textContent = `⚠ Warning: ${data.warnings.join(" · ")}`;
      } else {
        const st = data.stats || {};
        wfValidationBanner.className = "validation-banner valid";
        wfValidationBanner.textContent = `✓ Workflow Valid (${st.nodes} nodes, ${st.edges} edges, reaches END). Drag nodes or click "Link →" to connect.`;
      }
    } catch {
      // ignore offline validation error
    }
  }

  function renderWorkflowBuilder() {
    if (!wfDraft.nodes.some((n) => n.id === selectedNodeId)) {
      selectedNodeId = wfDraft.nodes[0]?.id || "";
    }
    if (!wfDraft.nodes.some((n) => n.id === wfDraft.entry_node)) {
      wfDraft.entry_node = wfDraft.nodes[0]?.id || "";
    }

    wfEntrySelect.innerHTML = "";
    for (const node of wfDraft.nodes) {
      const opt = document.createElement("option");
      opt.value = node.id;
      opt.textContent = `${node.name} (${node.id})`;
      wfEntrySelect.appendChild(opt);
    }
    wfEntrySelect.value = wfDraft.entry_node;
    wfMaxHopsInput.value = String(wfDraft.max_hops || 8);

    renderCanvas();
    renderSelectedNodeEditor();
    renderWorkflowEdgesEditor();
    scheduleWorkflowValidation();
  }

  function drawEdgesSvg() {
    const ns = "http://www.w3.org/2000/svg";
    wfEdgesSvg.innerHTML = "";

    const defs = document.createElementNS(ns, "defs");
    const marker = document.createElementNS(ns, "marker");
    marker.setAttribute("id", "wf-arrow");
    marker.setAttribute("viewBox", "0 0 10 10");
    marker.setAttribute("refX", "8");
    marker.setAttribute("refY", "5");
    marker.setAttribute("markerWidth", "6");
    marker.setAttribute("markerHeight", "6");
    marker.setAttribute("orient", "auto");
    const mpath = document.createElementNS(ns, "path");
    mpath.setAttribute("d", "M 0 1 L 10 5 L 0 9 z");
    mpath.setAttribute("fill", "#94a3b8");
    marker.appendChild(mpath);
    defs.appendChild(marker);
    wfEdgesSvg.appendChild(defs);

    const posMap = new Map();
    wfDraft.nodes.forEach((n, idx) => {
      const x = Number.isFinite(n.x) ? n.x : 45 + (idx % 3) * 240;
      const y = Number.isFinite(n.y) ? n.y : 45 + Math.floor(idx / 3) * 140;
      posMap.set(n.id, { x, y, w: 190, h: 86 });
    });
    const endPos = { x: 740, y: 165, w: 105, h: 52 };

    for (const edge of wfDraft.edges) {
      const src = posMap.get(edge.source);
      const dst = edge.target === "__end__" ? endPos : posMap.get(edge.target);
      if (!src || !dst) continue;

      const x1 = src.x + src.w;
      const y1 = src.y + src.h / 2;
      const x2 = dst.x;
      const y2 = dst.y + dst.h / 2;
      const dx = Math.max(45, Math.abs(x2 - x1) * 0.45);

      const path = document.createElementNS(ns, "path");
      path.setAttribute(
        "d",
        `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
      );
      const stroke =
        edge.condition_type === "contains" ||
        edge.condition_type === "regex" ||
        edge.condition_type === "llm_route"
          ? "#fbbf24"
          : edge.condition_type === "default"
          ? "#14b8a6"
          : "#64748b";
      path.setAttribute("fill", "none");
      path.setAttribute("stroke", stroke);
      path.setAttribute("stroke-width", "2.2");
      path.setAttribute("marker-end", "url(#wf-arrow)");
      wfEdgesSvg.appendChild(path);

      const lblText = edge.label || edge.condition_value || edge.condition_type;
      const lx = (x1 + x2) / 2;
      const ly = (y1 + y2) / 2 - 6;

      const text = document.createElementNS(ns, "text");
      text.setAttribute("x", String(lx));
      text.setAttribute("y", String(ly));
      text.setAttribute("text-anchor", "middle");
      text.setAttribute("font-size", "11");
      text.setAttribute("font-weight", "600");
      text.setAttribute("fill", "#e2e8f0");
      text.textContent = lblText.slice(0, 24);
      wfEdgesSvg.appendChild(text);
    }
  }

  function setConnectingFrom(nodeId) {
    connectingFromNodeId = nodeId;
    cancelConnectBtn.classList.toggle("hidden", !nodeId);
    connectHint.textContent = nodeId
      ? `Click any target node or END to link from '${nodeId}'`
      : 'Drag nodes to arrange · Click a node to edit · Click "Link →" then target node to draw an edge';
    renderCanvas();
  }

  cancelConnectBtn.addEventListener("click", () => setConnectingFrom(null));

  function renderCanvas() {
    wfNodesLayer.innerHTML = "";
    drawEdgesSvg();

    // Render draggable workflow nodes
    wfDraft.nodes.forEach((node, idx) => {
      if (!Number.isFinite(node.x)) node.x = 45 + (idx % 3) * 240;
      if (!Number.isFinite(node.y)) node.y = 45 + Math.floor(idx / 3) * 140;

      const el = document.createElement("div");
      const isSelected = node.id === selectedNodeId;
      const isTargetMode = connectingFromNodeId && connectingFromNodeId !== node.id;
      el.className = `canvas-node ${node.kind === "router" ? "router" : ""}${
        isSelected ? " selected" : ""
      }${isTargetMode ? " link-target" : ""}`;
      el.style.left = `${node.x}px`;
      el.style.top = `${node.y}px`;

      const head = document.createElement("div");
      head.className = "canvas-node-head";

      const title = document.createElement("div");
      title.className = "canvas-node-title";
      title.textContent = `${node.id === wfDraft.entry_node ? "▶ " : ""}${node.name}`;

      const kindPill = document.createElement("span");
      kindPill.className = "badge";
      kindPill.textContent = node.kind;
      head.append(title, kindPill);

      const meta = document.createElement("div");
      meta.className = "canvas-node-meta";
      meta.textContent = `${node.model || defaultModel} · ${(node.tools || []).length} tools`;

      const actions = document.createElement("div");
      actions.className = "canvas-node-actions";

      const idLabel = document.createElement("span");
      idLabel.className = "muted-xs";
      idLabel.textContent = node.id;

      const linkBtn = document.createElement("button");
      linkBtn.type = "button";
      linkBtn.className = "link-handle-btn";
      linkBtn.textContent = connectingFromNodeId === node.id ? "Linking..." : "Link →";
      linkBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        setConnectingFrom(connectingFromNodeId === node.id ? null : node.id);
      });

      actions.append(idLabel, linkBtn);
      el.append(head, meta, actions);

      // Dragging + Click handling
      let startX = 0;
      let startY = 0;
      let origX = node.x;
      let origY = node.y;
      let moved = false;

      el.addEventListener("pointerdown", (e) => {
        if (e.target === linkBtn) return;
        if (connectingFromNodeId && connectingFromNodeId !== node.id) {
          wfDraft.edges.push({
            id: `edge_${Date.now()}`,
            source: connectingFromNodeId,
            target: node.id,
            condition_type: "always",
            condition_value: "",
            label: "Next",
          });
          setConnectingFrom(null);
          renderWorkflowBuilder();
          return;
        }
        startX = e.clientX;
        startY = e.clientY;
        origX = node.x;
        origY = node.y;
        moved = false;
        el.setPointerCapture(e.pointerId);

        const onMove = (ev) => {
          const dx = ev.clientX - startX;
          const dy = ev.clientY - startY;
          if (Math.abs(dx) > 3 || Math.abs(dy) > 3) moved = true;
          node.x = Math.max(10, Math.min(700, origX + dx));
          node.y = Math.max(10, Math.min(330, origY + dy));
          el.style.left = `${node.x}px`;
          el.style.top = `${node.y}px`;
          drawEdgesSvg();
        };

        const onUp = () => {
          el.removeEventListener("pointermove", onMove);
          el.removeEventListener("pointerup", onUp);
          if (!moved) {
            selectedNodeId = node.id;
            renderWorkflowBuilder();
          }
        };

        el.addEventListener("pointermove", onMove);
        el.addEventListener("pointerup", onUp);
      });

      wfNodesLayer.appendChild(el);
    });

    // END terminal node on canvas
    const endEl = document.createElement("div");
    endEl.className = `canvas-node end-node${connectingFromNodeId ? " link-target" : ""}`;
    endEl.style.left = "740px";
    endEl.style.top = "165px";
    endEl.innerHTML = '<div class="canvas-node-title">END</div><div class="canvas-node-meta">Finish flow</div>';
    endEl.addEventListener("click", () => {
      if (!connectingFromNodeId) return;
      wfDraft.edges.push({
        id: `edge_${Date.now()}`,
        source: connectingFromNodeId,
        target: "__end__",
        condition_type: "always",
        condition_value: "",
        label: "Done",
      });
      setConnectingFrom(null);
      renderWorkflowBuilder();
    });
    wfNodesLayer.appendChild(endEl);
  }

  function renderSelectedNodeEditor() {
    wfNodeEditorEl.innerHTML = "";
    const node = wfDraft.nodes.find((n) => n.id === selectedNodeId);
    selectedNodeBadge.textContent = node ? node.id : "none";
    if (!node) return;

    const row1 = document.createElement("div");
    row1.className = "form-row two-col";

    const nameField = document.createElement("label");
    nameField.className = "field";
    nameField.innerHTML = "<span>Node Display Name</span>";
    const nameIn = document.createElement("input");
    nameIn.type = "text";
    nameIn.value = node.name;
    nameIn.addEventListener("input", () => {
      node.name = nameIn.value;
      renderCanvas();
    });
    nameField.appendChild(nameIn);

    const kindField = document.createElement("label");
    kindField.className = "field";
    kindField.innerHTML = "<span>Node Role</span>";
    const kindSel = document.createElement("select");
    kindSel.innerHTML =
      '<option value="llm">LLM Worker (+ Tools)</option><option value="router">Router / Classifier</option>';
    kindSel.value = node.kind;
    kindSel.addEventListener("change", () => {
      node.kind = kindSel.value;
      renderCanvas();
      scheduleWorkflowValidation();
    });
    kindField.appendChild(kindSel);
    row1.append(nameField, kindField);

    const row2 = document.createElement("div");
    row2.className = "form-row two-col";

    const modelField = document.createElement("label");
    modelField.className = "field";
    modelField.innerHTML = "<span>Node Model</span>";
    const modelSel = document.createElement("select");
    populateModelSelect(modelSel, node.model || defaultModel);
    modelSel.addEventListener("change", () => {
      node.model = modelSel.value;
      renderCanvas();
    });
    modelField.appendChild(modelSel);

    const removeWrap = document.createElement("div");
    removeWrap.className = "field";
    removeWrap.innerHTML = "<span>Actions</span>";
    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "btn btn-sm btn-danger";
    removeBtn.textContent = "Delete Node";
    removeBtn.disabled = wfDraft.nodes.length <= 1;
    removeBtn.addEventListener("click", () => {
      if (wfDraft.nodes.length <= 1) return;
      wfDraft.nodes = wfDraft.nodes.filter((n) => n.id !== node.id);
      wfDraft.edges = wfDraft.edges.filter(
        (e) => e.source !== node.id && e.target !== node.id
      );
      selectedNodeId = wfDraft.nodes[0].id;
      renderWorkflowBuilder();
    });
    removeWrap.appendChild(removeBtn);
    row2.append(modelField, removeWrap);

    const instrField = document.createElement("label");
    instrField.className = "field";
    instrField.innerHTML = "<span>System Prompt for This Node</span>";
    const instrArea = document.createElement("textarea");
    instrArea.rows = 3;
    instrArea.value = node.instruction;
    instrArea.addEventListener("input", () => {
      node.instruction = instrArea.value;
      scheduleWorkflowValidation();
    });
    instrField.appendChild(instrArea);

    const toolsField = document.createElement("div");
    toolsField.className = "field";
    toolsField.innerHTML = "<span>Tools for This Node</span>";
    const toolsBox = document.createElement("div");
    toolsBox.className = "tool-checkboxes";
    renderToolCheckboxes(toolsBox, node.tools || [], (picked) => {
      node.tools = picked;
      renderCanvas();
      scheduleWorkflowValidation();
    });
    toolsField.appendChild(toolsBox);

    wfNodeEditorEl.append(row1, row2, instrField, toolsField);
  }

  function renderWorkflowEdgesEditor() {
    wfEdgesListEl.innerHTML = "";
    const nodeOptions = wfDraft.nodes
      .map((n) => `<option value="${n.id}">${n.name} (${n.id})</option>`)
      .join("");
    const targetOptions = `${nodeOptions}<option value="__end__">END (__end__)</option>`;

    wfDraft.edges.forEach((edge, idx) => {
      const row = document.createElement("div");
      row.className = "edge-row";

      const top = document.createElement("div");
      top.className = "edge-row-top";

      const srcSel = document.createElement("select");
      srcSel.innerHTML = nodeOptions;
      srcSel.value = edge.source;
      srcSel.addEventListener("change", () => {
        edge.source = srcSel.value;
        drawEdgesSvg();
        scheduleWorkflowValidation();
      });

      const tgtSel = document.createElement("select");
      tgtSel.innerHTML = targetOptions;
      tgtSel.value = edge.target;
      tgtSel.addEventListener("change", () => {
        edge.target = tgtSel.value;
        drawEdgesSvg();
        scheduleWorkflowValidation();
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "icon-btn";
      delBtn.textContent = "×";
      delBtn.title = "Delete edge";
      delBtn.addEventListener("click", () => {
        wfDraft.edges.splice(idx, 1);
        renderWorkflowBuilder();
      });

      top.append(srcSel, tgtSel, delBtn);

      const bottom = document.createElement("div");
      bottom.className = "edge-row-bottom";

      const condSel = document.createElement("select");
      condSel.innerHTML = `
        <option value="always">Always go to target</option>
        <option value="contains">If output contains...</option>
        <option value="regex">If output matches regex...</option>
        <option value="llm_route">AI decides intent...</option>
        <option value="default">Otherwise (fallback)</option>
      `;
      condSel.value = edge.condition_type;
      condSel.addEventListener("change", () => {
        edge.condition_type = condSel.value;
        drawEdgesSvg();
        scheduleWorkflowValidation();
      });

      const valIn = document.createElement("input");
      valIn.type = "text";
      valIn.placeholder = "Keyword / regex / intent";
      valIn.value = edge.condition_value || "";
      valIn.addEventListener("input", () => {
        edge.condition_value = valIn.value;
        drawEdgesSvg();
      });

      const lblIn = document.createElement("input");
      lblIn.type = "text";
      lblIn.placeholder = "Edge label";
      lblIn.value = edge.label || "";
      lblIn.addEventListener("input", () => {
        edge.label = lblIn.value;
        drawEdgesSvg();
      });

      bottom.append(condSel, valIn, lblIn);
      row.append(top, bottom);
      wfEdgesListEl.appendChild(row);
    });
  }

  wfEntrySelect.addEventListener("change", () => {
    wfDraft.entry_node = wfEntrySelect.value;
    renderCanvas();
    scheduleWorkflowValidation();
  });
  wfMaxHopsInput.addEventListener("change", () => {
    wfDraft.max_hops = Math.max(1, Math.min(20, parseInt(wfMaxHopsInput.value, 10) || 8));
  });

  wfAutoLayoutBtn.addEventListener("click", () => {
    wfDraft.nodes.forEach((n, idx) => {
      n.x = 45 + (idx % 3) * 235;
      n.y = 45 + Math.floor(idx / 3) * 145;
    });
    renderCanvas();
  });

  wfAddNodeBtn.addEventListener("click", () => {
    const idx = wfDraft.nodes.length + 1;
    let newId = `step_${idx}`;
    while (wfDraft.nodes.some((n) => n.id === newId)) {
      newId = `step_${idx}_${Math.floor(Math.random() * 100)}`;
    }
    wfDraft.nodes.push({
      id: newId,
      name: `Step ${idx}`,
      kind: "llm",
      model: agentModelSelect.value || defaultModel,
      instruction: "Process the user's request and cite observed tool data.",
      tools: ["search_emails"],
      x: 45 + ((idx - 1) % 3) * 235,
      y: 45 + Math.floor((idx - 1) / 3) * 145,
    });
    selectedNodeId = newId;
    renderWorkflowBuilder();
  });

  wfAddEdgeBtn.addEventListener("click", () => {
    if (wfDraft.nodes.length === 0) return;
    const src = selectedNodeId || wfDraft.nodes[0].id;
    const other = wfDraft.nodes.find((n) => n.id !== src);
    wfDraft.edges.push({
      id: `edge_${Date.now()}`,
      source: src,
      target: other ? other.id : "__end__",
      condition_type: "always",
      condition_value: "",
      label: "Next",
    });
    renderWorkflowBuilder();
  });

  document.querySelectorAll(".wf-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      wfDraft = createDefaultWorkflow(btn.dataset.wfPreset);
      selectedNodeId = wfDraft.nodes[0].id;
      renderWorkflowBuilder();
    });
  });

  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = SIMPLE_PRESETS[btn.dataset.preset] || SIMPLE_PRESETS.blank;
      agentNameInput.value = p.name;
      agentDescInput.value = p.description;
      agentBackendSelect.value = p.backend;
      agentInstructionInput.value = p.instruction;
      renderToolCheckboxes(simpleToolCheckboxesEl, p.tools);
    });
  });

  function openNewAgentBuilder() {
    editingAgentIdInput.value = "";
    builderTitle.textContent = "Create Agent & Workflow";
    saveAgentBtn.textContent = "Save & Open in Chat";
    agentModalError.classList.add("hidden");
    agentForm.reset();
    populateModelSelect(agentModelSelect, defaultModel);
    renderToolCheckboxes(simpleToolCheckboxesEl);
    wfDraft = createDefaultWorkflow("router");
    selectedNodeId = wfDraft.nodes[0].id;
    setBuilderMode("workflow");
    switchView("builder");
    agentNameInput.focus();
  }

  function openEditAgent(agent) {
    const isClone = Boolean(agent.builtin);
    editingAgentIdInput.value = isClone ? "" : agent.id;
    builderTitle.textContent = isClone
      ? `Inspect / Clone Workflow: ${agent.name}`
      : `Edit Agent: ${agent.name}`;
    saveAgentBtn.textContent = isClone ? "Clone & Save Copy" : "Update Agent";
    agentModalError.classList.add("hidden");
    agentNameInput.value = isClone ? `${agent.name} Copy` : agent.name;
    agentDescInput.value = agent.description || "";
    agentBackendSelect.value = agent.backend || "langgraph";
    populateModelSelect(agentModelSelect, agent.model || defaultModel);
    agentInstructionInput.value = agent.instruction || "";
    renderToolCheckboxes(simpleToolCheckboxesEl, agent.tools || []);

    if (agent.workflow && agent.workflow.mode === "workflow") {
      wfDraft = JSON.parse(JSON.stringify(agent.workflow));
      selectedNodeId = wfDraft.nodes[0]?.id || "";
      setBuilderMode("workflow");
    } else {
      wfDraft = createDefaultWorkflow("router");
      selectedNodeId = wfDraft.nodes[0].id;
      setBuilderMode("simple");
    }
    switchView("builder");
  }

  quickNewAgentBtn.addEventListener("click", openNewAgentBuilder);
  emptyNewAgentBtn.addEventListener("click", openNewAgentBuilder);
  resetBuilderBtn.addEventListener("click", openNewAgentBuilder);

  agentForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    agentModalError.classList.add("hidden");
    saveAgentBtn.disabled = true;

    const editingId = editingAgentIdInput.value.trim();
    const selectedSimpleTools = Array.from(
      simpleToolCheckboxesEl.querySelectorAll("input[type='checkbox']:checked")
    ).map((el) => el.value);

    const payload = {
      name: agentNameInput.value,
      description: agentDescInput.value,
      backend: agentBackendSelect.value,
      model: agentModelSelect.value,
      instruction:
        agentBackendSelect.value === "langflow"
          ? `Langflow flow (${lfFlowIdInput.value.trim()})`
          : builderMode === "simple"
          ? agentInstructionInput.value
          : `Multi-node workflow (${wfDraft.nodes.length} nodes)`,
      tools:
        agentBackendSelect.value === "simple" && builderMode === "simple"
          ? selectedSimpleTools
          : selectedSimpleTools,
      workflow:
        agentBackendSelect.value !== "langflow" && builderMode === "workflow"
          ? wfDraft
          : { mode: "simple", nodes: [], edges: [] },
      langflow_flow_id:
        agentBackendSelect.value === "langflow" ? lfFlowIdInput.value.trim() : "",
      langflow_url:
        agentBackendSelect.value === "langflow" ? lfUrlInput.value.trim() : "",
    };

    try {
      const url = editingId
        ? `/api/agents/${encodeURIComponent(editingId)}`
        : "/api/agents";
      const method = editingId ? "PUT" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save agent.");

      await loadCatalog();
      if (editingId) {
        for (const pane of openPanes.values()) {
          if (pane.agent.id === editingId) {
            pane.agent = data.agent;
            pane.backendSelect.value = data.agent.backend;
          }
        }
        renderAgentSidebar();
      } else {
        openAgentPane(data.agent);
      }
      switchView("chat");
    } catch (err) {
      agentModalError.textContent = err.message || "Could not save agent.";
      agentModalError.classList.remove("hidden");
    } finally {
      saveAgentBtn.disabled = false;
    }
  });

  /* ======================== Evaluations & Guardrails ======================== */
  function populateEvalAgentSelect() {
    const prev = evalAgentSelect.value;
    evalAgentSelect.innerHTML = "";
    for (const a of agents) {
      const opt = document.createElement("option");
      opt.value = a.id;
      opt.textContent = `${a.name} (${a.backend})`;
      evalAgentSelect.appendChild(opt);
    }
    if (prev && agents.some((a) => a.id === prev)) {
      evalAgentSelect.value = prev;
    } else if (agents.length > 0) {
      evalAgentSelect.value = agents[0].id;
      evalBackendSelect.value = agents[0].backend;
    }
  }

  evalAgentSelect.addEventListener("change", () => {
    const found = agents.find((a) => a.id === evalAgentSelect.value);
    if (found) evalBackendSelect.value = found.backend;
  });

  async function loadEvalsData() {
    const [cRes, rRes] = await Promise.all([
      fetch("/api/evals/cases"),
      fetch("/api/evals/runs"),
    ]);
    const cData = await cRes.json();
    const rData = await rRes.json();
    evalCases = cData.cases || [];
    evalRuns = rData.runs || [];
    renderEvalCases();
    renderEvalRuns();
  }

  function renderEvalCases() {
    evalCasesListEl.innerHTML = "";
    for (const c of evalCases) {
      const card = document.createElement("div");
      card.className = "eval-case-card";

      const top = document.createElement("div");
      top.className = "agent-card-top";

      const left = document.createElement("label");
      left.style.display = "flex";
      left.style.alignItems = "center";
      left.style.gap = "7px";
      left.style.cursor = "pointer";

      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.className = "eval-case-check";
      cb.value = c.id;
      cb.checked = true;

      const title = document.createElement("strong");
      title.style.fontSize = "0.84rem";
      title.textContent = c.name;
      left.append(cb, title);

      const right = document.createElement("div");
      right.className = "agent-card-actions";
      const tag = document.createElement("span");
      tag.className = "badge";
      tag.textContent = c.builtin ? "built-in" : "custom";
      right.appendChild(tag);

      if (!c.builtin) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "icon-btn";
        delBtn.textContent = "×";
        delBtn.addEventListener("click", async () => {
          await fetch(`/api/evals/cases/${encodeURIComponent(c.id)}`, {
            method: "DELETE",
          });
          loadEvalsData();
        });
        right.appendChild(delBtn);
      }

      top.append(left, right);

      const promptEl = document.createElement("p");
      promptEl.className = "agent-card-desc";
      promptEl.textContent = `"${c.prompt}"`;

      const badges = document.createElement("div");
      badges.className = "agent-card-badges";
      if (c.expected_tools?.length) {
        const b = document.createElement("span");
        b.className = "badge";
        b.textContent = `tools: ${c.expected_tools.join(", ")}`;
        badges.appendChild(b);
      }
      if (c.expected_contains?.length) {
        const b = document.createElement("span");
        b.className = "badge";
        b.textContent = `facts: ${c.expected_contains.join(", ")}`;
        badges.appendChild(b);
      }
      if (c.expected_route) {
        const b = document.createElement("span");
        b.className = "badge workflow";
        b.textContent = `route: ${c.expected_route}`;
        badges.appendChild(b);
      }

      card.append(top, promptEl, badges);
      evalCasesListEl.appendChild(card);
    }
  }

  function renderEvalRuns() {
    evalResultsListEl.innerHTML = "";
    if (evalRuns.length === 0) {
      evalSummaryBar.classList.add("hidden");
      evalResultsListEl.innerHTML =
        '<p class="muted-xs">No evaluation runs yet. Select an agent above and click "Run Evaluation Suite".</p>';
      return;
    }

    const latest = evalRuns[0];
    evalSummaryBar.classList.remove("hidden");
    evalSummaryBar.innerHTML = `
      <div class="eval-stat-card">
        <div class="eval-stat-label">Latest Pass Rate</div>
        <div class="eval-stat-value">${latest.pass_rate}% (${latest.passed_cases}/${latest.total_cases})</div>
      </div>
      <div class="eval-stat-card">
        <div class="eval-stat-label">Average Rubric Score</div>
        <div class="eval-stat-value">${latest.avg_score}%</div>
      </div>
      <div class="eval-stat-card">
        <div class="eval-stat-label">Avg Latency</div>
        <div class="eval-stat-value">${latest.avg_latency_ms} ms</div>
      </div>
      <div class="eval-stat-card">
        <div class="eval-stat-label">Target</div>
        <div class="eval-stat-value" style="font-size:0.95rem">${latest.agent_name} · ${latest.backend.toUpperCase()}</div>
      </div>
    `;

    for (const r of latest.results || []) {
      const card = document.createElement("div");
      card.className = "eval-result-card";

      const top = document.createElement("div");
      top.className = "agent-card-top";
      const title = document.createElement("strong");
      title.style.fontSize = "0.85rem";
      title.textContent = r.case_name;

      const right = document.createElement("div");
      right.className = "agent-card-badges";
      const statusBadge = document.createElement("span");
      statusBadge.className = `badge ${r.passed ? "pass" : "fail"}`;
      statusBadge.textContent = `${r.passed ? "PASS" : "FAIL"} · ${r.score}%`;
      const latBadge = document.createElement("span");
      latBadge.className = "badge";
      latBadge.textContent = `${r.latency_ms} ms`;
      right.append(statusBadge, latBadge);
      top.append(title, right);

      const checksHtml = (r.checks || [])
        .map(
          (chk) => `
          <div class="eval-check-row">
            <span>${chk.passed ? "✓" : "✕"} <strong>${chk.criterion}</strong></span>
            <span>${chk.detail}</span>
          </div>`
        )
        .join("");

      const checksWrap = document.createElement("div");
      checksWrap.className = "space-y";
      checksWrap.innerHTML = checksHtml;

      const preview = document.createElement("p");
      preview.className = "muted-xs";
      preview.textContent = r.error
        ? `Error: ${r.error}`
        : `Reply: ${r.response_preview || "(empty)"}`;

      card.append(top, checksWrap, preview);
      evalResultsListEl.appendChild(card);
    }
  }

  toggleNewEvalBtn.addEventListener("click", () => {
    newEvalForm.classList.toggle("hidden");
  });

  newEvalForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const splitCsv = (s) =>
      s
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
    const res = await fetch("/api/evals/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: evalNameInput.value,
        prompt: evalPromptInput.value,
        expected_route: evalRouteInput.value,
        expected_tools: splitCsv(evalToolsInput.value),
        expected_contains: splitCsv(evalContainsInput.value),
        forbidden_contains: splitCsv(evalForbiddenInput.value),
      }),
    });
    if (res.ok) {
      newEvalForm.reset();
      newEvalForm.classList.add("hidden");
      await loadEvalsData();
    }
  });

  runEvalsBtn.addEventListener("click", async () => {
    const selectedIds = Array.from(
      evalCasesListEl.querySelectorAll(".eval-case-check:checked")
    ).map((el) => el.value);
    if (selectedIds.length === 0) return;

    runEvalsBtn.disabled = true;
    evalRunStatus.textContent = `Running ${selectedIds.length} case(s)...`;
    try {
      const res = await fetch("/api/evals/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          agent_id: evalAgentSelect.value,
          backend: evalBackendSelect.value,
          case_ids: selectedIds,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Evaluation failed.");
      await loadEvalsData();
      evalRunStatus.textContent = `Completed (${data.run.pass_rate}% pass)`;
    } catch (err) {
      evalRunStatus.textContent = `Error: ${err.message}`;
    } finally {
      runEvalsBtn.disabled = false;
    }
  });

  /* ======================== Custom API Tool Builder ======================== */
  const API_PRESETS = {
    todo: {
      name: "fetch_todo",
      method: "GET",
      url: "https://jsonplaceholder.typicode.com/todos/{todo_id}",
      description: "Fetch a sample TODO item by todo_id from JSONPlaceholder.",
      headers: '{"Accept": "application/json"}',
      params: [
        {
          name: "todo_id",
          type: "integer",
          location: "path",
          required: true,
          description: "Numeric TODO ID (1-200)",
        },
      ],
    },
    post: {
      name: "create_post_item",
      method: "POST",
      url: "https://jsonplaceholder.typicode.com/posts",
      description: "Submit a new post item with title and body via REST POST.",
      headers: '{"Content-Type": "application/json"}',
      params: [
        { name: "title", type: "string", location: "body", required: true, description: "Post title" },
        { name: "body", type: "string", location: "body", required: true, description: "Post content" },
      ],
    },
    blank: {
      name: "",
      method: "GET",
      url: "",
      description: "",
      headers: "{}",
      params: [],
    },
  };

  function renderToolParamsEditor() {
    toolParamsListEl.innerHTML = "";
    toolParamsDraft.forEach((p, idx) => {
      const row = document.createElement("div");
      row.className = "param-row";

      const top = document.createElement("div");
      top.className = "param-row-top";

      const nameIn = document.createElement("input");
      nameIn.type = "text";
      nameIn.placeholder = "param_name";
      nameIn.value = p.name || "";
      nameIn.addEventListener("input", () => (p.name = nameIn.value));

      const descIn = document.createElement("input");
      descIn.type = "text";
      descIn.placeholder = "Description for LLM";
      descIn.value = p.description || "";
      descIn.addEventListener("input", () => (p.description = descIn.value));

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "icon-btn";
      delBtn.textContent = "×";
      delBtn.addEventListener("click", () => {
        toolParamsDraft.splice(idx, 1);
        renderToolParamsEditor();
      });

      top.append(nameIn, descIn, delBtn);

      const bottom = document.createElement("div");
      bottom.className = "param-row-bottom";

      const typeSel = document.createElement("select");
      typeSel.innerHTML =
        '<option value="string">string</option><option value="integer">integer</option><option value="number">number</option><option value="boolean">boolean</option>';
      typeSel.value = p.type || "string";
      typeSel.addEventListener("change", () => (p.type = typeSel.value));

      const locSel = document.createElement("select");
      locSel.innerHTML =
        '<option value="query">query</option><option value="path">path</option><option value="body">body</option>';
      locSel.value = p.location || "query";
      locSel.addEventListener("change", () => (p.location = locSel.value));

      const reqSel = document.createElement("select");
      reqSel.innerHTML = '<option value="true">required</option><option value="false">optional</option>';
      reqSel.value = p.required === false ? "false" : "true";
      reqSel.addEventListener("change", () => (p.required = reqSel.value === "true"));

      bottom.append(typeSel, locSel, reqSel);
      row.append(top, bottom);
      toolParamsListEl.appendChild(row);
    });
  }

  addParamBtn.addEventListener("click", () => {
    toolParamsDraft.push({
      name: `param_${toolParamsDraft.length + 1}`,
      type: "string",
      location: toolMethodSelect.value === "GET" ? "query" : "body",
      required: true,
      description: "",
    });
    renderToolParamsEditor();
  });

  document.querySelectorAll(".api-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = API_PRESETS[btn.dataset.apiPreset] || API_PRESETS.blank;
      toolNameInput.value = p.name;
      toolMethodSelect.value = p.method;
      toolUrlInput.value = p.url;
      toolDescInput.value = p.description;
      toolHeadersInput.value = p.headers;
      toolParamsDraft = JSON.parse(JSON.stringify(p.params || []));
      renderToolParamsEditor();
    });
  });

  toolForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    toolModalError.classList.add("hidden");
    saveToolBtn.disabled = true;

    let headersObj = {};
    const rawHeaders = toolHeadersInput.value.trim();
    if (rawHeaders) {
      try {
        headersObj = JSON.parse(rawHeaders);
      } catch {
        toolModalError.textContent = 'Headers must be valid JSON (e.g. {"Accept": "application/json"}).';
        toolModalError.classList.remove("hidden");
        saveToolBtn.disabled = false;
        return;
      }
    }

    try {
      const res = await fetch("/api/tools", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: toolNameInput.value,
          method: toolMethodSelect.value,
          url: toolUrlInput.value,
          description: toolDescInput.value,
          headers: headersObj,
          timeout_seconds: parseFloat(toolTimeoutInput.value) || 15,
          params: toolParamsDraft,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to save API tool.");
      toolForm.reset();
      toolParamsDraft = [];
      renderToolParamsEditor();
      await loadCatalog();
    } catch (err) {
      toolModalError.textContent = err.message || "Could not create API tool.";
      toolModalError.classList.remove("hidden");
    } finally {
      saveToolBtn.disabled = false;
    }
  });

  broadcastForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const prompt = broadcastInput.value.trim();
    if (!prompt || openPanes.size === 0) return;
    broadcastInput.value = "";
    for (const pane of openPanes.values()) {
      sendPaneMessage(pane, prompt);
    }
  });

  async function loadLangflowFlows() {
    try {
      const res = await fetch("/api/langflow/flows");
      const data = await res.json();
      const flows = data.flows || [];

      lfFlowSelect.innerHTML = '<option value="">-- Select a Langflow flow --</option>';
      for (const f of flows) {
        const opt = document.createElement("option");
        opt.value = f.id;
        opt.textContent = `${f.name} (${f.id.slice(0, 8)}...)`;
        opt.dataset.name = f.name;
        opt.dataset.desc = f.description || "";
        lfFlowSelect.appendChild(opt);
      }

      langflowSidebarListEl.innerHTML = "";
      if (flows.length === 0) {
        langflowSidebarListEl.innerHTML =
          '<p class="muted-xs">No Langflow flows found (start Langflow on 127.0.0.1:7860).</p>';
        return;
      }

      for (const f of flows) {
        const card = document.createElement("div");
        card.className = "agent-card";

        const top = document.createElement("div");
        top.className = "agent-card-top";
        const title = document.createElement("div");
        title.className = "agent-card-title";
        title.textContent = f.name;

        const chatBtn = document.createElement("button");
        chatBtn.type = "button";
        chatBtn.className = "btn btn-sm btn-primary";
        chatBtn.textContent = "Chat";
        chatBtn.addEventListener("click", () => startChatWithLangflowFlow(f));
        top.append(title, chatBtn);

        const desc = document.createElement("p");
        desc.className = "agent-card-desc";
        desc.textContent = f.description || `Flow ID: ${f.id.slice(0, 12)}...`;

        const badge = document.createElement("span");
        badge.className = "badge langflow";
        badge.textContent = "Langflow";

        card.append(top, desc, badge);
        langflowSidebarListEl.appendChild(card);
      }
    } catch {
      langflowSidebarListEl.innerHTML =
        '<p class="muted-xs">Langflow server offline.</p>';
    }
  }

  async function startChatWithLangflowFlow(flow) {
    const existing = agents.find(
      (a) => a.backend === "langflow" && a.langflow_flow_id === flow.id
    );
    if (existing) {
      openAgentPane(existing);
      return;
    }
    const res = await fetch("/api/agents", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: flow.name,
        description: flow.description || `Langflow flow ${flow.id}`,
        backend: "langflow",
        langflow_flow_id: flow.id,
        langflow_url: "http://127.0.0.1:7860",
      }),
    });
    if (!res.ok) return;
    const data = await res.json();
    await loadCatalog();
    openAgentPane(data.agent);
  }

  lfFlowSelect.addEventListener("change", () => {
    const opt = lfFlowSelect.selectedOptions[0];
    if (!opt || !opt.value) return;
    lfFlowIdInput.value = opt.value;
    if (!agentNameInput.value.trim() && opt.dataset.name) {
      agentNameInput.value = opt.dataset.name;
    }
    if (!agentDescInput.value.trim() && opt.dataset.desc) {
      agentDescInput.value = opt.dataset.desc;
    }
  });

  refreshLfSidebarBtn.addEventListener("click", loadLangflowFlows);
  refreshLfBuilderBtn.addEventListener("click", loadLangflowFlows);

  async function init() {
    await Promise.all([loadHealth(), loadCatalog(), loadLangflowFlows()]);
    const primary = agents.find((a) => a.id === "data_analyst_workflow") || agents[0];
    const secondary = agents.find((a) => a.id === "store_appointment_assistant") || agents[1];
    if (primary) openAgentPane(primary);
    if (secondary && secondary !== primary) openAgentPane(secondary);
    updatePaneCount();
  }

  init();
})();
