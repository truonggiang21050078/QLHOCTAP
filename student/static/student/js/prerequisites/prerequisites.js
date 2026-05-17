// =========================================================
// Tailwind config
// =========================================================
tailwind.config = {
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        primary: "#136dec",
        "background-light": "#f6f7f8",
        "background-dark": "#101822",
        "status-passed": "#07883b",
        "status-learning": "#136dec",
        "status-locked": "#617289",
        "status-ready": "#f59e0b",
      },
      fontFamily: {
        display: ["Lexend", "sans-serif"],
      },
      borderRadius: {
        DEFAULT: "0.25rem",
        lg: "0.5rem",
        xl: "0.75rem",
        full: "9999px",
      },
    },
  },
};

document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const endpoint = body.dataset.prerequisitesDashboardApi || "";

  const el = {
    metaLabel: document.getElementById("prerequisitesMetaLabel"),
    searchInput: document.getElementById("prerequisitesSearchInput"),
    yearBtn: document.getElementById("yearBtn"),
    yearText: document.getElementById("yearText"),
    yearMenu: document.getElementById("yearMenu"),
    yearArrow: document.getElementById("yearArrow"),
    semesterBtn: document.getElementById("semesterBtn"),
    semesterText: document.getElementById("semesterText"),
    semesterMenu: document.getElementById("semesterMenu"),
    semesterArrow: document.getElementById("semesterArrow"),
    graphContainer: document.getElementById("prerequisitesGraphContainer"),
    graphCanvas: document.getElementById("prerequisitesGraphCanvas"),
    zoomInBtn: document.getElementById("prerequisitesZoomIn"),
    zoomOutBtn: document.getElementById("prerequisitesZoomOut"),
    resetViewBtn: document.getElementById("prerequisitesResetView"),
    fitViewBtn: document.getElementById("prerequisitesFitView"),
    tableBody: document.getElementById("prerequisitesTableBody"),
    tableRangeLabel: document.getElementById("prerequisitesTableRangeLabel"),
    tableTotalLabel: document.getElementById("prerequisitesTableTotalLabel"),
    tablePrevPageButton: document.getElementById("prerequisitesTablePrevPageButton"),
    tableNextPageButton: document.getElementById("prerequisitesTableNextPageButton"),
    tablePageButtons: document.getElementById("prerequisitesTablePageButtons"),
  };

  if (!endpoint || !el.graphCanvas || !el.tableBody) {
    document.documentElement.classList.remove("prerequisites-hydrating");
    return;
  }

  const state = {
    requestId: 0,
    controller: null,
    hydrated: false,
    rowsSignature: "",
    selectedYear: "",
    selectedSemester: 0,
    q: "",
    years: [],
    semesters: [],
    zoom: 1,
    minZoom: 0.55,
    maxZoom: 1.8,
    baseGraphWidth: 950,
    baseGraphHeight: 380,
    virtualCanvasSize: 24000,
    virtualOriginX: 12000,
    virtualOriginY: 12000,
    cameraX: 0,
    cameraY: 0,
    isDragging: false,
    dragOriginX: 0,
    dragOriginY: 0,
    dragStartCameraX: 0,
    dragStartCameraY: 0,
    activePointerId: null,
    tablePage: 1,
    tableRows: [],
  };
  const TABLE_ROWS_PER_PAGE = 10;
  const FILTER_STORAGE_KEY = "student.prerequisites.filters";

  function loadPersistedFilters() {
    try {
      const raw = localStorage.getItem(FILTER_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return;
      state.q = String(parsed.q || "").trim().toLowerCase();
      state.selectedYear = String(parsed.selectedYear || "").trim();
      const semester = Number(parsed.selectedSemester || 0);
      state.selectedSemester = semester === 1 || semester === 2 || semester === 3 ? semester : 0;
    } catch (_error) {}
  }

  function persistFilters() {
    try {
      localStorage.setItem(
        FILTER_STORAGE_KEY,
        JSON.stringify({
          q: String(state.q || ""),
          selectedYear: String(state.selectedYear || ""),
          selectedSemester: Number(state.selectedSemester || 0),
        }),
      );
    } catch (_error) {}
  }
  function getViewportSize() {
    if (!el.graphContainer) {
      return { width: 0, height: 0 };
    }
    return {
      width: Math.max(el.graphContainer.clientWidth, 320),
      height: Math.max(el.graphContainer.clientHeight, 260),
    };
  }

  function clampCameraSoft() {
    const travelLimit = state.virtualCanvasSize * 1.5;
    state.cameraX = Math.max(-travelLimit, Math.min(travelLimit, state.cameraX));
    state.cameraY = Math.max(-travelLimit, Math.min(travelLimit, state.cameraY));
  }

  function centerGraphAtCurrentZoom() {
    const viewport = getViewportSize();
    state.cameraX = (viewport.width - state.baseGraphWidth * state.zoom) / 2 - state.virtualOriginX;
    state.cameraY = (viewport.height - state.baseGraphHeight * state.zoom) / 2 - state.virtualOriginY;
    clampCameraSoft();
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatAcademicYear(value) {
    const text = String(value || "").trim();
    if (!text) return "--";
    return text.replace(/[–—]/g, "-").replace(/\s*-\s*/g, " - ");
  }

  function formatProgramYear(value) {
    const normalized = formatAcademicYear(value).replace(/\s*-\s*/g, "-");
    const parts = normalized.split("-");
    if (parts.length === 2 && /^\d{4}$/.test(parts[0]) && /^\d{4}$/.test(parts[1])) {
      return parts[0] + "–" + parts[1];
    }
    return formatAcademicYear(value);
  }

  function formatMajor(value) {
    const text = String(value || "").trim().replace(/\s+/g, " ");
    if (!text) return "--";
    return text.replace(/\bKĩ\b/gi, "Kỹ");
  }

  function releaseHydration() {
    if (state.hydrated) return;
    state.hydrated = true;
    document.documentElement.classList.remove("prerequisites-hydrating");
  }

  function setBusy(isBusy) {
    document.documentElement.classList.toggle("prerequisites-busy", Boolean(isBusy));
  }

  function statusClass(status) {
    if (status === "completed") {
      return {
        card: "bg-status-passed/10 border-status-passed",
        icon: "check_circle",
        iconClass: "text-status-passed",
        badge: "bg-green-100 dark:bg-green-900 text-green-700 dark:text-green-300",
      };
    }
    if (status === "studying") {
      return {
        card: "bg-status-learning/10 border-status-learning",
        icon: "sync",
        iconClass: "text-status-learning",
        badge: "bg-blue-100 dark:bg-blue-900 text-blue-700 dark:text-blue-300",
      };
    }
    if (status === "debt") {
      return {
        card: "bg-status-locked/10 border-status-locked border-dashed opacity-80",
        icon: "lock",
        iconClass: "text-status-locked",
        badge: "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300",
      };
    }
    return {
      card: "bg-status-ready/10 border-status-ready",
      icon: "lock_open",
      iconClass: "text-status-ready",
      badge: "bg-yellow-100 dark:bg-yellow-900 text-yellow-700 dark:text-yellow-300",
    };
  }

  function buildDashboardUrl() {
    const url = new URL(endpoint, window.location.origin);
    if (state.q) url.searchParams.set("q", state.q);
    if (state.selectedYear) url.searchParams.set("academic_year", state.selectedYear);
    if (state.selectedSemester > 0) url.searchParams.set("semester", String(state.selectedSemester));
    return url.toString();
  }

  function nodeDepthMap(nodes) {
    const byCode = {};
    nodes.forEach(function (n) {
      byCode[n.subject_code] = n;
    });
    const memo = {};

    function depthOf(code, stack) {
      if (memo[code] !== undefined) return memo[code];
      if (stack.has(code)) return 0;
      const node = byCode[code];
      if (!node) return 0;
      stack.add(code);
      let depth = 0;
      (node.prerequisites || []).forEach(function (prereq) {
        depth = Math.max(depth, depthOf(prereq, stack) + 1);
      });
      stack.delete(code);
      memo[code] = depth;
      return depth;
    }

    Object.keys(byCode).forEach(function (code) {
      depthOf(code, new Set());
    });
    return memo;
  }

  function computeNodeLayout(nodes, edges) {
    const depthMap = nodeDepthMap(nodes);
    const columns = {};
    nodes.forEach(function (node) {
      const code = String(node.subject_code || "").trim();
      if (!code) return;
      const depth = depthMap[code] || 0;
      if (!columns[depth]) columns[depth] = [];
      columns[depth].push(node);
    });

    const sortedDepths = Object.keys(columns)
      .map(function (value) { return Number(value); })
      .sort(function (a, b) { return a - b; });

    const rowIndexByCode = {};
    sortedDepths.forEach(function (depth) {
      const ordered = columns[depth].slice().sort(function (a, b) {
        const aCode = String(a.subject_code || "");
        const bCode = String(b.subject_code || "");
        const aPrereqs = Array.isArray(a.prerequisites) ? a.prerequisites : [];
        const bPrereqs = Array.isArray(b.prerequisites) ? b.prerequisites : [];
        const aWeight =
          aPrereqs.reduce(function (sum, code) {
            const idx = rowIndexByCode[String(code || "").trim()];
            return sum + (typeof idx === "number" ? idx : 0);
          }, 0) / Math.max(aPrereqs.length, 1);
        const bWeight =
          bPrereqs.reduce(function (sum, code) {
            const idx = rowIndexByCode[String(code || "").trim()];
            return sum + (typeof idx === "number" ? idx : 0);
          }, 0) / Math.max(bPrereqs.length, 1);
        if (aWeight !== bWeight) return aWeight - bWeight;
        return aCode.localeCompare(bCode, "vi", { sensitivity: "base" });
      });
      ordered.forEach(function (node, index) {
        rowIndexByCode[String(node.subject_code || "").trim()] = index;
      });
      columns[depth] = ordered;
    });

    const NODE_W = 180;
    const NODE_H = 96;
    const COL_GAP = 120;
    const ROW_GAP = 34;
    const PAD_X = 48;
    const PAD_Y = 36;
    const LANE = 30;

    const positioned = [];
    sortedDepths.forEach(function (depth) {
      const list = columns[depth] || [];
      list.forEach(function (node, rowIndex) {
        positioned.push({
          node: node,
          code: String(node.subject_code || "").trim(),
          x: PAD_X + depth * (NODE_W + COL_GAP),
          y: PAD_Y + rowIndex * (NODE_H + ROW_GAP),
          w: NODE_W,
          h: NODE_H,
        });
      });
    });

    const posByCode = {};
    positioned.forEach(function (item) {
      posByCode[item.code] = item;
    });

    const maxX = positioned.reduce(function (acc, item) { return Math.max(acc, item.x + item.w); }, 0);
    const maxY = positioned.reduce(function (acc, item) { return Math.max(acc, item.y + item.h); }, 0);
    const baseWidth = Math.max(950, maxX + PAD_X);
    const baseHeight = Math.max(380, maxY + PAD_Y);

    function laneOffsetForEdge(fromCode, toCode) {
      const seedText = String(fromCode || "") + "->" + String(toCode || "");
      let hash = 0;
      for (let i = 0; i < seedText.length; i += 1) {
        hash = (hash * 31 + seedText.charCodeAt(i)) % 997;
      }
      const bucket = hash % 5; // 0..4
      return (bucket - 2) * 7; // -14, -7, 0, 7, 14
    }

    const edgeHtml = (edges || [])
      .map(function (edge) {
        const from = posByCode[String(edge.from || "").trim()];
        const to = posByCode[String(edge.to || "").trim()];
        if (!from || !to) return "";
        const edgeType = String(edge.type || "").trim().toLowerCase();
        const isCoreq = edgeType === "coreq" || edgeType === "corequisite";
        const fromCenterX = from.x + from.w;
        const fromCenterY = from.y + from.h / 2;
        const toCenterX = to.x;
        const toCenterY = to.y + to.h / 2;

        if (!isCoreq) {
          // Dùng lane riêng theo từng edge để tránh các cạnh chồng trục gây hiểu nhầm nối sai.
          const lane = laneOffsetForEdge(edge.from, edge.to);
          const fromCtrlX = Math.round(fromCenterX + Math.max((toCenterX - fromCenterX) * 0.28, 36));
          const toCtrlX = Math.round(toCenterX - Math.max((toCenterX - fromCenterX) * 0.28, 36));
          const fromCtrlY = Math.round(fromCenterY + lane);
          const toCtrlY = Math.round(toCenterY + lane);
          const path =
            "M " +
            fromCenterX +
            " " +
            fromCenterY +
            " C " +
            fromCtrlX +
            " " +
            fromCtrlY +
            ", " +
            toCtrlX +
            " " +
            toCtrlY +
            ", " +
            toCenterX +
            " " +
            toCenterY;
          return '<path class="prereq-connector" d="' + path + '" marker-end="url(#prereq-arrow)"></path>';
        }

        const isForward = from.x <= to.x;
        const startX = isForward ? from.x + from.w : from.x;
        const endX = isForward ? to.x : to.x + to.w;
        const laneOffset = LANE + Math.abs(toCenterY - fromCenterY) * 0.08;
        const topY = Math.min(from.y, to.y) - laneOffset;
        const path =
          "M " +
          startX +
          " " +
          fromCenterY +
          " C " +
          startX +
          " " +
          topY +
          ", " +
          endX +
          " " +
          topY +
          ", " +
          endX +
          " " +
          toCenterY;
        return '<path class="coreq-connector" d="' + path + '" marker-start="url(#coreq-arrow)" marker-end="url(#coreq-arrow)"></path>';
      })
      .join("");

    return {
      positioned: positioned,
      baseWidth: baseWidth,
      baseHeight: baseHeight,
      edgeHtml: edgeHtml,
    };
  }

  function applyZoom(zoom, focusX, focusY) {
    if (!el.graphContainer) return;
    const prevZoom = state.zoom;
    const nextZoom = Math.max(state.minZoom, Math.min(state.maxZoom, Number(zoom) || 1));
    if (Math.abs(nextZoom - prevZoom) < 0.001) return;
    const containerRect = el.graphContainer.getBoundingClientRect();
    const localX = typeof focusX === "number" ? focusX : containerRect.width / 2;
    const localY = typeof focusY === "number" ? focusY : containerRect.height / 2;
    const stageLeft = state.virtualOriginX + state.cameraX;
    const stageTop = state.virtualOriginY + state.cameraY;
    const worldX = (localX - stageLeft) / prevZoom;
    const worldY = (localY - stageTop) / prevZoom;
    state.zoom = nextZoom;
    state.cameraX = localX - worldX * nextZoom - state.virtualOriginX;
    state.cameraY = localY - worldY * nextZoom - state.virtualOriginY;
    clampCameraSoft();
    syncGraphScale();
  }

  function syncGraphScale() {
    if (!el.graphContainer || !el.graphCanvas) return;
    const viewport = getViewportSize();
    el.graphCanvas.style.minWidth = viewport.width + "px";
    el.graphCanvas.style.minHeight = viewport.height + "px";
    el.graphCanvas.style.width = state.virtualCanvasSize + "px";
    el.graphCanvas.style.height = state.virtualCanvasSize + "px";

    clampCameraSoft();
    const stage = el.graphCanvas.querySelector(".graph-stage");
    if (stage) {
      stage.style.transform =
        "translate3d(" +
        Math.round(state.virtualOriginX + state.cameraX) +
        "px," +
        Math.round(state.virtualOriginY + state.cameraY) +
        "px,0) scale(" +
        state.zoom.toFixed(4) +
        ")";
    }
  }

  function fitGraphToViewport() {
    const viewport = getViewportSize();
    const fitZoom = Math.min(
      (viewport.width - 48) / state.baseGraphWidth,
      (viewport.height - 48) / state.baseGraphHeight,
      state.maxZoom
    );
    state.zoom = Math.max(state.minZoom, Math.min(fitZoom, 1.12));
    centerGraphAtCurrentZoom();
    syncGraphScale();
  }

  function resetGraphView() {
    state.zoom = 1;
    centerGraphAtCurrentZoom();
    syncGraphScale();
  }

  function renderGraph(nodes, edges) {
    const layout = computeNodeLayout(nodes || [], edges || []);
    state.baseGraphWidth = layout.baseWidth;
    state.baseGraphHeight = layout.baseHeight;

    const cardsHtml = layout.positioned
      .map(function (item) {
        const view = statusClass(item.node.status);
        return (
          '<div class="prereq-node absolute border-2 transition-shadow ' +
          view.card +
          '" style="left:' +
          item.x +
          'px;top:' +
          item.y +
          'px;width:' +
          item.w +
          'px;min-height:' +
          item.h +
          'px;">' +
          '<p class="text-[10px] font-bold mb-1">' +
          escapeHtml(item.node.subject_code) +
          '</p>' +
          '<p class="subject-name text-xs font-semibold">' +
          escapeHtml(item.node.subject_name) +
          '</p>' +
          '<div class="mt-2 flex justify-end">' +
          '<span class="material-symbols-outlined text-sm ' +
          view.iconClass +
          '">' +
          view.icon +
          "</span></div></div>"
        );
      })
      .join("");

    el.graphCanvas.innerHTML =
      '<div class="graph-stage absolute left-0 top-0" style="width:' +
      layout.baseWidth +
      "px;height:" +
      layout.baseHeight +
      'px;transform-origin:0 0;">' +
      '<svg class="absolute inset-0 size-full pointer-events-none" viewBox="0 0 ' +
      layout.baseWidth +
      " " +
      layout.baseHeight +
      '" preserveAspectRatio="none">' +
      '<defs>' +
      '<marker id="prereq-arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto">' +
      '<polygon fill="#64748b" points="0 0, 10 3.5, 0 7"></polygon></marker>' +
      '<marker id="coreq-arrow" markerWidth="10" markerHeight="7" refX="9" refY="3.5" orient="auto-start-reverse">' +
      '<polygon fill="#b91c1c" points="0 0, 10 3.5, 0 7"></polygon></marker>' +
      "</defs>" +
      layout.edgeHtml +
      "</svg>" +
      cardsHtml +
      "</div>";
    if (!state.hydrated) {
      centerGraphAtCurrentZoom();
    }
    syncGraphScale();
  }

  function createTablePaginationButton(label, page, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.page = String(page);
    button.className = isActive
      ? "size-8 flex items-center justify-center rounded bg-primary text-white text-sm font-bold shadow-sm"
      : "size-8 flex items-center justify-center rounded border border-transparent text-[#617289] hover:bg-white dark:hover:bg-gray-800 text-sm font-bold transition-colors";
    button.textContent = String(label);
    return button;
  }

  function createTablePaginationEllipsis() {
    const span = document.createElement("span");
    span.className = "px-2 text-[#617289]";
    span.textContent = "...";
    return span;
  }

  function renderTablePagination(totalPages, totalRows) {
    if (!el.tablePrevPageButton || !el.tableNextPageButton || !el.tablePageButtons) return;

    const hasRows = totalRows > 0;
    el.tablePrevPageButton.disabled = !hasRows || state.tablePage <= 1;
    el.tablePrevPageButton.classList.toggle("opacity-50", !hasRows || state.tablePage <= 1);
    el.tableNextPageButton.disabled = !hasRows || state.tablePage >= totalPages;
    el.tableNextPageButton.classList.toggle("opacity-50", !hasRows || state.tablePage >= totalPages);

    el.tablePageButtons.innerHTML = "";
    if (!hasRows) return;

    const pages = [];
    if (totalPages <= 5) {
      for (let page = 1; page <= totalPages; page += 1) pages.push(page);
    } else {
      pages.push(1);
      const start = Math.max(2, state.tablePage - 1);
      const end = Math.min(totalPages - 1, state.tablePage + 1);
      if (start > 2) pages.push("ellipsis-start");
      for (let page = start; page <= end; page += 1) pages.push(page);
      if (end < totalPages - 1) pages.push("ellipsis-end");
      pages.push(totalPages);
    }

    pages.forEach(function (item) {
      if (typeof item === "number") {
        el.tablePageButtons.appendChild(createTablePaginationButton(item, item, item === state.tablePage));
      } else {
        el.tablePageButtons.appendChild(createTablePaginationEllipsis());
      }
    });
  }

  function renderTable(rows) {
    state.tableRows = Array.isArray(rows) ? rows : [];

    if (!Array.isArray(rows) || !rows.length) {
      state.rowsSignature = "__empty__";
      el.tableBody.innerHTML =
        '<tr><td colspan="6" class="px-6 py-6 text-sm text-slate-500 text-center">Chưa có dữ liệu môn học.</td></tr>';
      if (el.tableRangeLabel) el.tableRangeLabel.textContent = "0 - 0";
      if (el.tableTotalLabel) el.tableTotalLabel.textContent = "0";
      renderTablePagination(1, 0);
      return;
    }

    const signature = JSON.stringify(
      state.tableRows.map(function (x) {
        return [
          x.subject_code,
          x.status,
          x.status_label,
          x.credits,
          (x.prerequisites || []).join(","),
          (x.corequisites || []).join(","),
        ];
      }),
    );
    if (signature !== state.rowsSignature) {
      state.tablePage = 1;
    }
    state.rowsSignature = signature;

    const totalRows = state.tableRows.length;
    const totalPages = Math.max(1, Math.ceil(totalRows / TABLE_ROWS_PER_PAGE));
    if (state.tablePage > totalPages) state.tablePage = totalPages;

    const startIndex = (state.tablePage - 1) * TABLE_ROWS_PER_PAGE;
    const visibleRows = state.tableRows.slice(startIndex, startIndex + TABLE_ROWS_PER_PAGE);

    el.tableBody.innerHTML = visibleRows
      .map(function (row) {
        const view = statusClass(row.status);
        const prereqHtml = (row.prerequisites || []).length
          ? (row.prerequisites || [])
              .map(function (code) {
                return (
                  '<span class="block w-fit px-2 py-0.5 bg-gray-100 dark:bg-gray-700 rounded text-[10px] font-medium">' +
                  escapeHtml(code) +
                  "</span>"
                );
              })
              .join('<div class="h-1"></div>')
          : '<span class="text-xs text-slate-400">Không có</span>';
        const coreqHtml = (row.corequisites || []).length
          ? (row.corequisites || [])
              .map(function (code) {
                return (
                  '<span class="block w-fit px-2 py-0.5 bg-gray-100 dark:bg-gray-700 rounded text-[10px] font-medium">' +
                  escapeHtml(code) +
                  "</span>"
                );
              })
              .join('<div class="h-1"></div>')
          : '<span class="text-xs text-slate-400">Không có</span>';

        return (
          '<tr class="hover:bg-gray-50 dark:hover:bg-[#212a36] transition-colors">' +
          '<td class="px-6 py-4 text-[13px] font-bold">' +
          escapeHtml(row.subject_code) +
          "</td>" +
          '<td class="px-6 py-4 text-sm">' +
          escapeHtml(row.subject_name) +
          "</td>" +
          '<td class="px-6 py-4 text-sm">' +
          escapeHtml(row.credits) +
          "</td>" +
          '<td class="px-6 py-4 text-sm">' +
          prereqHtml +
          "</td>" +
          '<td class="px-6 py-4 text-sm">' +
          coreqHtml +
          "</td>" +
          '<td class="px-6 py-4"><span class="px-2 py-1 rounded text-xs font-bold ' +
          view.badge +
          '">' +
          escapeHtml(row.status_label) +
          "</span></td></tr>"
        );
      })
      .join("");

    const visibleCount = visibleRows.length;
    const startLabel = visibleCount ? startIndex + 1 : 0;
    const endLabel = visibleCount ? startIndex + visibleCount : 0;
    if (el.tableRangeLabel) {
      el.tableRangeLabel.textContent = visibleCount ? startLabel + " - " + endLabel : "0 - 0";
    }
    if (el.tableTotalLabel) {
      el.tableTotalLabel.textContent = String(totalRows);
    }
    renderTablePagination(totalPages, totalRows);
  }

  function buildYearMenu(years) {
    if (!el.yearMenu) return;
    const options = [{ value: "", label: "Tất cả năm học" }].concat(
      (years || []).map(function (year) {
        return { value: String(year), label: String(year) };
      }),
    );
    el.yearMenu.innerHTML = options
      .map(function (item) {
        const active = String(item.value) === String(state.selectedYear || "");
        return (
          '<li data-year-value="' +
          escapeHtml(item.value) +
          '" class="year-option px-4 py-2 hover:bg-gray-100 dark:hover:bg-[#2a3038] cursor-pointer ' +
          (active ? "text-primary font-semibold" : "") +
          '">' +
          escapeHtml(item.label) +
          "</li>"
        );
      })
      .join("");
  }

  function buildSemesterMenu(semesters) {
    if (!el.semesterMenu) return;
    const normalizedSemesters = (semesters || [])
      .map(function (sem) { return Number(sem) || 0; })
      .filter(function (sem) { return sem === 1 || sem === 2 || sem === 3; })
      .sort(function (a, b) { return a - b; });

    const options = [{ value: "", label: "Tất cả học kỳ" }].concat(
      normalizedSemesters.map(function (sem) {
        return { value: String(sem), label: "Học kỳ " + String(sem) };
      }),
    );
    el.semesterMenu.innerHTML = options
      .map(function (item) {
        const active = Number(item.value || 0) === Number(state.selectedSemester || 0);
        return (
          '<li data-semester-value="' +
          escapeHtml(item.value) +
          '" class="semester-option px-4 py-2 hover:bg-gray-100 dark:hover:bg-[#2a3038] cursor-pointer ' +
          (active ? "text-primary font-semibold" : "") +
          '">' +
          escapeHtml(item.label) +
          "</li>"
        );
      })
      .join("");
  }

  function renderFilters(payload) {
    const filters = (payload && payload.filters) || {};
    state.years = Array.isArray(filters.years) ? filters.years : [];
    state.semesters = (Array.isArray(filters.semesters) ? filters.semesters : [])
      .map(function (sem) { return Number(sem) || 0; })
      .filter(function (sem) { return sem === 1 || sem === 2 || sem === 3; })
      .sort(function (a, b) { return a - b; });
    if (
      state.selectedSemester > 0 &&
      state.selectedSemester !== 1 &&
      state.selectedSemester !== 2 &&
      state.selectedSemester !== 3
    ) {
      state.selectedSemester = 0;
    }

    buildYearMenu(state.years);
    buildSemesterMenu(state.semesters);

    if (el.yearText) {
      const yearLabel = state.selectedYear ? formatAcademicYear(state.selectedYear) : "Tất cả năm học";
      el.yearText.innerHTML = 'Năm học: <span class="text-primary">' + escapeHtml(yearLabel) + "</span>";
    }
    if (el.semesterText) {
      el.semesterText.textContent =
        state.selectedSemester > 0 ? "Học kỳ " + state.selectedSemester : "Tất cả học kỳ";
    }
    if (el.searchInput && String(el.searchInput.value || "") !== String(state.q || "")) {
      el.searchInput.value = String(state.q || "");
    }
  }

  function renderMeta(payload) {
    if (!el.metaLabel) return;
    const program = (payload && payload.program) || {};
    const major = formatMajor(program.major || "");
    const cohort = String(program.cohort || "").trim() || "--";
    const academicYear = formatProgramYear(program.academic_year || "");
    el.metaLabel.innerHTML =
      '<span class="block text-[15px] font-semibold text-[#111418] dark:text-white">Chuyên ngành: <span class="text-primary">' +
      escapeHtml(major) +
      "</span></span>" +
      '<span class="block mt-0.5 text-sm text-[#334155] dark:text-slate-300">Lớp/khóa: <span class="font-semibold">' +
      escapeHtml(cohort) +
      '</span> <span class="mx-1 text-[#94a3b8]">•</span> Niên khóa: <span class="font-semibold">' +
      escapeHtml(academicYear) +
      "</span></span>";
  }

  function renderPayload(payload) {
    const selected = ((payload || {}).filters || {}).selected || {};
    state.selectedYear = String(selected.academic_year || state.selectedYear || "");
    state.selectedSemester = Number(selected.semester || state.selectedSemester || 0);
    const graphNodes = ((payload || {}).graph || {}).nodes || [];
    const graphEdges = ((payload || {}).graph || {}).edges || [];

    renderMeta(payload);
    renderFilters(payload);
    renderGraph(graphNodes, graphEdges);
    if (!state.hydrated) {
      fitGraphToViewport();
    }
    renderTable((payload || {}).rows || []);
    persistFilters();
  }

  function renderError() {
    el.graphCanvas.innerHTML =
      '<div class="absolute inset-0 flex items-center justify-center text-sm text-slate-500">Không thể tải sơ đồ môn học.</div>';
    if (!state.rowsSignature) {
      el.tableBody.innerHTML =
        '<tr><td colspan="6" class="px-6 py-6 text-sm text-slate-500 text-center">Vui lòng thử lại sau.</td></tr>';
    }
  }

  async function fetchDashboard() {
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    state.requestId += 1;
    const requestId = state.requestId;
    setBusy(true);

    try {
      const response = await fetch(buildDashboardUrl(), {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
        signal: state.controller.signal,
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (requestId !== state.requestId) return;
      renderPayload(payload);
    } catch (error) {
      if (error.name !== "AbortError") {
        renderError();
      }
    } finally {
      if (requestId === state.requestId) {
        setBusy(false);
        releaseHydration();
      }
    }
  }

  function closeMenus() {
    if (el.yearMenu) el.yearMenu.classList.add("hidden");
    if (el.semesterMenu) el.semesterMenu.classList.add("hidden");
    if (el.yearArrow) el.yearArrow.classList.remove("rotate-180");
    if (el.semesterArrow) el.semesterArrow.classList.remove("rotate-180");
  }

  function bindEvents() {
    let searchTimer = null;
    if (el.searchInput) {
      el.searchInput.addEventListener("input", function () {
        state.q = String(el.searchInput.value || "").trim().toLowerCase();
        persistFilters();
        if (searchTimer) window.clearTimeout(searchTimer);
        searchTimer = window.setTimeout(function () {
          fetchDashboard();
        }, 180);
      });
    }

    if (el.yearBtn && el.yearMenu && el.yearArrow) {
      el.yearBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const open = !el.yearMenu.classList.contains("hidden");
        closeMenus();
        if (!open) {
          el.yearMenu.classList.remove("hidden");
          el.yearArrow.classList.add("rotate-180");
        }
      });
      el.yearMenu.addEventListener("click", function (event) {
        const item = event.target.closest("[data-year-value]");
        if (!item) return;
        state.selectedYear = String(item.dataset.yearValue || "").trim();
        state.selectedSemester = 0;
        persistFilters();
        closeMenus();
        fetchDashboard();
      });
    }

    if (el.semesterBtn && el.semesterMenu && el.semesterArrow) {
      el.semesterBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const open = !el.semesterMenu.classList.contains("hidden");
        closeMenus();
        if (!open) {
          el.semesterMenu.classList.remove("hidden");
          el.semesterArrow.classList.add("rotate-180");
        }
      });
      el.semesterMenu.addEventListener("click", function (event) {
        const item = event.target.closest("[data-semester-value]");
        if (!item) return;
        const value = String(item.dataset.semesterValue || "").trim();
        state.selectedSemester = value ? Number(value) : 0;
        persistFilters();
        closeMenus();
        fetchDashboard();
      });
    }

    if (el.tablePrevPageButton) {
      el.tablePrevPageButton.addEventListener("click", function () {
        if (state.tablePage <= 1) return;
        state.tablePage -= 1;
        renderTable(state.tableRows);
      });
    }

    if (el.tableNextPageButton) {
      el.tableNextPageButton.addEventListener("click", function () {
        const totalPages = Math.max(1, Math.ceil((state.tableRows || []).length / TABLE_ROWS_PER_PAGE));
        if (state.tablePage >= totalPages) return;
        state.tablePage += 1;
        renderTable(state.tableRows);
      });
    }

    if (el.tablePageButtons) {
      el.tablePageButtons.addEventListener("click", function (event) {
        const button = event.target.closest("button[data-page]");
        if (!button) return;
        const page = Number(button.dataset.page || 1);
        if (!Number.isFinite(page) || page <= 0 || page === state.tablePage) return;
        state.tablePage = page;
        renderTable(state.tableRows);
      });
    }

    if (el.zoomInBtn) {
      el.zoomInBtn.addEventListener("click", function () {
        applyZoom(state.zoom * 1.15);
      });
    }
    if (el.zoomOutBtn) {
      el.zoomOutBtn.addEventListener("click", function () {
        applyZoom(state.zoom / 1.15);
      });
    }
    if (el.resetViewBtn) {
      el.resetViewBtn.addEventListener("click", function () {
        resetGraphView();
      });
    }
    if (el.fitViewBtn) {
      el.fitViewBtn.addEventListener("click", function () {
        fitGraphToViewport();
      });
    }

    if (el.graphContainer) {
      el.graphContainer.addEventListener(
        "wheel",
        function (event) {
          event.preventDefault();
          // Trackpad pinch (ctrlKey=true) => zoom tại vị trí con trỏ.
          if (event.ctrlKey) {
            const rect = el.graphContainer.getBoundingClientRect();
            const focusX = event.clientX - rect.left;
            const focusY = event.clientY - rect.top;
            const wheelFactor = Math.exp(-event.deltaY * 0.0015);
            applyZoom(state.zoom * wheelFactor, focusX, focusY);
            return;
          }

          // Trackpad 2 ngón (không ctrlKey) => pan theo deltaX/deltaY.
          state.cameraX -= Number(event.deltaX || 0);
          state.cameraY -= Number(event.deltaY || 0);
          syncGraphScale();
        },
        { passive: false },
      );

      function startDragging(pointerId, clientX, clientY) {
        state.isDragging = true;
        state.activePointerId = pointerId;
        state.dragOriginX = clientX;
        state.dragOriginY = clientY;
        state.dragStartCameraX = state.cameraX;
        state.dragStartCameraY = state.cameraY;
        el.graphContainer.classList.add("graph-dragging");
      }

      function updateDragging(clientX, clientY) {
        if (!state.isDragging || !el.graphContainer) return;
        const dx = clientX - state.dragOriginX;
        const dy = clientY - state.dragOriginY;
        state.cameraX = state.dragStartCameraX + dx;
        state.cameraY = state.dragStartCameraY + dy;
        syncGraphScale();
      }

      function endDragging(pointerId) {
        if (!state.isDragging || !el.graphContainer) return;
        if (state.activePointerId !== null && pointerId !== null && pointerId !== state.activePointerId) return;
        state.isDragging = false;
        state.activePointerId = null;
        el.graphContainer.classList.remove("graph-dragging");
      }

      // Pan theo cơ chế pointer events để ổn định trên chuột, touch, trackpad.
      el.graphContainer.addEventListener("pointerdown", function (event) {
        if (event.target && event.target.closest && event.target.closest(".graph-action-btn")) {
          return;
        }
        if (event.button !== 0 && event.pointerType !== "touch") return;
        event.preventDefault();
        startDragging(event.pointerId, event.clientX, event.clientY);
        if (typeof el.graphContainer.setPointerCapture === "function") {
          try {
            el.graphContainer.setPointerCapture(event.pointerId);
          } catch (_error) {}
        }
      });

      el.graphContainer.addEventListener("pointermove", function (event) {
        if (!state.isDragging || event.pointerId !== state.activePointerId) return;
        event.preventDefault();
        updateDragging(event.clientX, event.clientY);
      });

      function finishPointerDrag(event) {
        const pointerId = event ? event.pointerId : null;
        endDragging(pointerId);
        if (pointerId !== null && typeof el.graphContainer.releasePointerCapture === "function") {
          try {
            el.graphContainer.releasePointerCapture(pointerId);
          } catch (_error) {}
        }
      }

      el.graphContainer.addEventListener("pointerup", function (event) {
        finishPointerDrag(event);
      });

      el.graphContainer.addEventListener("pointercancel", function (event) {
        finishPointerDrag(event);
      });

      el.graphContainer.addEventListener("lostpointercapture", function (event) {
        finishPointerDrag(event);
      });

      window.addEventListener("blur", function () {
        endDragging(null);
      });

      window.addEventListener("resize", function () {
        syncGraphScale();
      });
    }

    document.addEventListener("click", function (event) {
      const insideYear = el.yearBtn && (el.yearBtn.contains(event.target) || (el.yearMenu && el.yearMenu.contains(event.target)));
      const insideSemester = el.semesterBtn && (el.semesterBtn.contains(event.target) || (el.semesterMenu && el.semesterMenu.contains(event.target)));
      if (!insideYear && !insideSemester) closeMenus();
    });
  }

  bindEvents();
  loadPersistedFilters();
  if (el.searchInput && state.q) {
    el.searchInput.value = state.q;
  }
  fetchDashboard();
});
