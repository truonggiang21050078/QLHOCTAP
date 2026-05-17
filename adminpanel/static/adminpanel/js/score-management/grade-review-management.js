document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.gradeReviewDashboardApi || "";
  const actionApi = body.dataset.gradeReviewActionApi || "";
  const statusFilter = document.getElementById("gradeReviewStatusFilter");
  const tableBody = document.getElementById("gradeReviewTableBody");
  const statusDropdown = document.getElementById("gradeReviewStatusDropdown");
  const statusTrigger = document.getElementById("gradeReviewStatusTrigger");
  const statusMenu = document.getElementById("gradeReviewStatusMenu");
  const statusTriggerLabel = document.getElementById("gradeReviewStatusTriggerLabel");

  function getCsrfToken() {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.startsWith("csrftoken=")) {
        return decodeURIComponent(cookie.slice("csrftoken=".length));
      }
    }
    return "";
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatScore(value) {
    if (value === null || value === undefined || value === "") return "--";
    const num = Number(value);
    if (!Number.isFinite(num)) return "--";
    return num.toFixed(1);
  }

  function normalizeScoreInput(value) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    const normalized = raw.replace(",", ".");
    const num = Number(normalized);
    if (!Number.isFinite(num) || num < 0 || num > 10) {
      throw new Error("Điểm phải là số từ 0 đến 10.");
    }
    return num.toFixed(1);
  }

  function statusBadge(label, status) {
    const classes = {
      pending: "bg-amber-100 text-amber-700",
      approved: "bg-emerald-100 text-emerald-700",
      rejected: "bg-red-100 text-red-700",
    };
    const cls = classes[String(status || "")] || "bg-slate-100 text-slate-700";
    return '<span class="inline-flex px-2.5 py-1 rounded-full text-xs font-semibold ' + cls + '">' + escapeHtml(label) + "</span>";
  }

  function closeStatusDropdown() {
    if (!statusDropdown || !statusTrigger || !statusMenu) return;
    statusDropdown.classList.remove("is-open");
    statusMenu.classList.add("hidden");
    statusTrigger.setAttribute("aria-expanded", "false");
  }

  function syncStatusTriggerLabel() {
    if (!statusFilter || !statusTriggerLabel) return;
    const selected = statusFilter.options[statusFilter.selectedIndex];
    statusTriggerLabel.textContent = selected ? selected.textContent : "Tất cả trạng thái";
  }

  function buildStatusDropdownOptions() {
    if (!statusFilter || !statusMenu) return;
    const options = Array.from(statusFilter.options || []);
    statusMenu.innerHTML = options
      .map(function (option) {
        const isActive = String(option.value || "") === String(statusFilter.value || "");
        return (
          '<button type="button" role="option" data-value="' +
          escapeHtml(option.value) +
          '" class="grade-review-status-option' +
          (isActive ? " is-active" : "") +
          '" aria-selected="' +
          (isActive ? "true" : "false") +
          '">' +
          escapeHtml(option.textContent || "") +
          "</button>"
        );
      })
      .join("");
  }

  function initStatusDropdown() {
    if (!statusFilter || !statusDropdown || !statusTrigger || !statusMenu) return;
    syncStatusTriggerLabel();
    buildStatusDropdownOptions();

    statusTrigger.addEventListener("click", function () {
      const willOpen = statusMenu.classList.contains("hidden");
      if (!willOpen) {
        closeStatusDropdown();
        return;
      }
      statusDropdown.classList.add("is-open");
      statusMenu.classList.remove("hidden");
      statusTrigger.setAttribute("aria-expanded", "true");
    });

    statusMenu.addEventListener("click", function (event) {
      const option = event.target.closest(".grade-review-status-option");
      if (!option) return;
      const nextValue = String(option.dataset.value || "");
      if (String(statusFilter.value || "") !== nextValue) {
        statusFilter.value = nextValue;
        syncStatusTriggerLabel();
        buildStatusDropdownOptions();
        statusFilter.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        syncStatusTriggerLabel();
      }
      closeStatusDropdown();
    });

    document.addEventListener("click", function (event) {
      if (!statusDropdown.contains(event.target)) {
        closeStatusDropdown();
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closeStatusDropdown();
      }
    });

    statusFilter.addEventListener("change", function () {
      syncStatusTriggerLabel();
      buildStatusDropdownOptions();
    });
  }

  async function runAction(reviewId, action, processScore, finalExamScore) {
    if (!actionApi) return;
    if (action !== "approve" && !window.confirm("Xác nhận từ chối yêu cầu phúc khảo này?")) {
      return;
    }

    const response = await fetch(actionApi, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        review_id: reviewId,
        action: action,
        process_score: processScore,
        final_exam_score: finalExamScore,
      }),
    });
    const data = await response.json().catch(function () {
      return {};
    });
    if (!response.ok) {
      throw new Error(data.error || "Không thể xử lý yêu cầu phúc khảo.");
    }
  }

  function renderRows(rows) {
    const data = Array.isArray(rows) ? rows : [];
    if (!tableBody) return;
    if (!data.length) {
      tableBody.innerHTML =
        '<tr><td colspan="8" class="px-4 py-8 text-center text-sm text-slate-500">Không có yêu cầu phúc khảo.</td></tr>';
      return;
    }
    tableBody.innerHTML = data
      .map(function (item) {
        const processText = formatScore(item.process_score);
        const finalText = formatScore(item.final_exam_score);
        const scoreCellHtml = item.can_action
          ? '<div class="flex flex-col items-center gap-2">' +
            '<label class="inline-flex items-center gap-1 text-xs text-slate-600">QT: ' +
            '<input data-field="process_score" type="text" inputmode="decimal" value="' +
            escapeHtml(processText === "--" ? "" : processText) +
            '" class="h-6 w-12 rounded-md border border-slate-300 px-1 text-xs text-center focus:border-blue-400 focus:ring-blue-400" />' +
            "</label>" +
            '<label class="inline-flex items-center gap-1 text-xs text-slate-600">CK: ' +
            '<input data-field="final_exam_score" type="text" inputmode="decimal" value="' +
            escapeHtml(finalText === "--" ? "" : finalText) +
            '" class="h-6 w-12 rounded-md border border-slate-300 px-1 text-xs text-center focus:border-blue-400 focus:ring-blue-400" />' +
            "</label>" +
            "</div>"
          : '<div class="flex flex-col items-center gap-1.5">' +
            '<div class="inline-flex items-center gap-1 text-xs text-slate-600">QT: <span class="text-xs font-medium text-slate-700">' +
            escapeHtml(processText) +
            "</span></div>" +
            '<div class="inline-flex items-center gap-1 text-xs text-slate-600">CK: <span class="text-xs font-medium text-slate-700">' +
            escapeHtml(finalText) +
            "</span></div>" +
            "</div>";
        const actionHtml = item.can_action
          ? '<div class="inline-flex items-center gap-2">' +
            '<button data-action="approve" data-id="' +
            escapeHtml(item.id) +
            '" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-emerald-100 text-emerald-700 hover:bg-emerald-200">Duyệt</button>' +
            '<button data-action="reject" data-id="' +
            escapeHtml(item.id) +
            '" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-red-100 text-red-700 hover:bg-red-200">Từ chối</button>' +
            "</div>"
          : '<span class="text-xs text-slate-400">--</span>';

        return (
          "<tr class=\"border-b border-slate-100\">" +
          '<td class="px-4 py-3 text-sm font-semibold text-slate-900">' +
          escapeHtml(item.student_code) +
          "</td>" +
          '<td class="px-4 py-3 text-sm text-slate-700">' +
          escapeHtml(item.full_name) +
          "</td>" +
          '<td class="px-4 py-3 text-sm text-slate-700">' +
          escapeHtml(item.subject_name || "--") +
          "</td>" +
          '<td class="px-4 py-3 text-sm text-slate-700">' +
          escapeHtml(item.class_code_short || item.class_code || "--") +
          "</td>" +
          '<td class="px-4 py-3 text-sm text-slate-700 max-w-[280px]">' +
          escapeHtml(item.reason) +
          "</td>" +
          '<td class="px-4 py-3 text-sm text-center text-slate-700">' +
          scoreCellHtml +
          "</td>" +
          '<td class="px-4 py-3 text-center">' +
          statusBadge(item.status_label, item.status) +
          "</td>" +
          '<td class="px-4 py-3 text-center">' +
          actionHtml +
          "</td>" +
          "</tr>"
        );
      })
      .join("");
  }

  async function loadData() {
    if (!dashboardApi) return;
    const url = new URL(dashboardApi, window.location.origin);
    const status = String(statusFilter ? statusFilter.value : "").trim();
    if (status) url.searchParams.set("status", status);
    const response = await fetch(url.toString(), {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });
    const data = await response.json().catch(function () {
      return {};
    });
    if (!response.ok) {
      throw new Error(data.error || "Không thể tải danh sách phúc khảo.");
    }
    renderRows(data.rows || []);
  }

  if (statusFilter) {
    statusFilter.addEventListener("change", function () {
      loadData().catch(function (error) {
        window.alert(error.message || "Không thể tải danh sách phúc khảo.");
      });
    });
  }

  initStatusDropdown();

  if (tableBody) {
    tableBody.addEventListener("click", function (event) {
      const btn = event.target.closest("button[data-action]");
      if (!btn) return;
      const action = String(btn.dataset.action || "");
      const reviewId = Number(btn.dataset.id || 0);
      const row = btn.closest("tr");
      const processInput = row ? row.querySelector('input[data-field="process_score"]') : null;
      const finalInput = row ? row.querySelector('input[data-field="final_exam_score"]') : null;
      const processValue = processInput
        ? action === "approve"
          ? normalizeScoreInput(processInput.value)
          : String(processInput.value || "").trim()
        : "";
      const finalValue = finalInput
        ? action === "approve"
          ? normalizeScoreInput(finalInput.value)
          : String(finalInput.value || "").trim()
        : "";
      runAction(reviewId, action, processValue, finalValue)
        .then(function () {
          return loadData();
        })
        .catch(function (error) {
          window.alert(error.message || "Không thể xử lý yêu cầu phúc khảo.");
        });
    });
  }

  loadData().catch(function (error) {
    window.alert(error.message || "Không thể tải danh sách phúc khảo.");
  });
});
