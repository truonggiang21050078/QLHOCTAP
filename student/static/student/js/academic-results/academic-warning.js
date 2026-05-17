// tailwind-config.js

 tailwind.config = {
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        primary: "#136dec",
        "background-light": "#f6f7f8",
        "background-dark": "#101822",
        "warning-yellow": "#f1c40f",
        "danger-red": "#e74c3c",
      },
      fontFamily: {
        display: ["Lexend"],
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
  const dashboardApi = body.dataset.academicWarningDashboardApi || "";

  const btn = document.getElementById("openAdvisor");
  const menu = document.getElementById("advisorMenu");

  const statusTitle = document.getElementById("academicWarningStatusTitle");
  const statusMessage = document.getElementById("academicWarningStatusMessage");
  const statusBanner = document.getElementById("academicWarningStatusBanner");
  const statusIconWrap = document.getElementById("academicWarningStatusIconWrap");
  const statusIcon = document.getElementById("academicWarningStatusIcon");
  const yearSelect = document.getElementById("academicWarningYearSelect");
  const yearDropdown = document.getElementById("academicWarningYearDropdown");
  const yearTrigger = document.getElementById("academicWarningYearTrigger");
  const yearMenu = document.getElementById("academicWarningYearMenu");
  const yearTriggerLabel = document.getElementById("academicWarningYearTriggerLabel");
  const yearArrow = document.getElementById("academicWarningYearArrow");
  const trendBars = document.getElementById("academicWarningTrendBars");

  const reasonList = document.getElementById("academicWarningReasonList");
  const reasonSection = document.getElementById("academicWarningReasonSection");
  const reasonCardsWrap = document.getElementById("academicWarningReasonCards");
  const reasonEmpty = document.getElementById("academicWarningReasonEmpty");
  const attentionBody = document.getElementById("academicWarningAttentionBody");
  const attentionEmpty = document.getElementById("academicWarningAttentionEmpty");
  const step1Title = document.getElementById("academicWarningStep1Title");
  const step1Desc = document.getElementById("academicWarningStep1Desc");
  const step2Title = document.getElementById("academicWarningStep2Title");
  const step2Desc = document.getElementById("academicWarningStep2Desc");
  const step2Badge = document.getElementById("academicWarningStep2Badge");
  const step3Title = document.getElementById("academicWarningStep3Title");
  const step3Desc = document.getElementById("academicWarningStep3Desc");

  const state = {
    selectedYear: "",
    payload: null,
    busy: false,
  };

  function parseInitialPayload() {
    const node = document.getElementById("academicWarningInitialPayload");
    if (!node || !node.textContent) return null;
    try {
      return JSON.parse(node.textContent);
    } catch (_error) {
      return null;
    }
  }

  function readJsonSafe(response) {
    return response
      .json()
      .catch(function () {
        return {};
      });
  }

  function applyStatusTone(level) {
    let borderColor = "#e74c3c";
    let iconColor = "#e74c3c";
    let iconBgColor = "rgba(231, 76, 60, 0.12)";
    if (level <= 0) {
      borderColor = "#22c55e";
      iconColor = "#16a34a";
      iconBgColor = "rgba(34, 197, 94, 0.12)";
    } else if (level === 1) {
      borderColor = "#f1c40f";
      iconColor = "#d4a30c";
      iconBgColor = "rgba(241, 196, 15, 0.12)";
    }

    if (statusBanner) statusBanner.style.borderLeftColor = borderColor;
    if (statusIconWrap) {
      statusIconWrap.style.color = iconColor;
      statusIconWrap.style.backgroundColor = iconBgColor;
    }

    if (statusIcon) {
      statusIcon.textContent = level <= 0 ? "check_circle" : "error_outline";
    }
  }

  function renderStatus(payload) {
    const summary = (payload && payload.summary) || {};
    const severity = (payload && payload.severity) || {};
    const level = Number(summary.warning_level || 0);
    const hasEnoughData = Boolean(summary.has_enough_data);

    applyStatusTone(level);

    if (statusTitle) {
      if (!hasEnoughData) {
        statusTitle.textContent = "Sinh viên hiện chưa thuộc diện cảnh báo học vụ";
      } else if (level <= 0) {
        statusTitle.textContent = "Trạng thái: An toàn";
      } else {
        statusTitle.textContent = `Trạng thái: ${summary.warning_title || "Không có cảnh báo"} (${severity.label || "An toàn"})`;
      }
      statusTitle.className = "text-lg font-semibold text-slate-900 dark:text-white";
    }
    if (statusMessage) {
      if (!hasEnoughData) {
        statusMessage.textContent = "Hiện chưa có đủ kết quả học tập để đánh giá cảnh báo học vụ.";
      } else {
        statusMessage.textContent = summary.warning_message || "Bạn hiện không có cảnh báo học vụ.";
      }
    }
  }

  function renderReasons(payload) {
    const reasons = Array.isArray(payload.reasons) ? payload.reasons : [];
    const hasReasons = reasons.length > 0;
    if (reasonCardsWrap) reasonCardsWrap.classList.remove("hidden");
    if (reasonEmpty) reasonEmpty.classList.add("hidden");

    if (!hasReasons) {
      if (reasonList) reasonList.replaceChildren();
      if (reasonCardsWrap) reasonCardsWrap.classList.add("hidden");
      if (reasonEmpty) reasonEmpty.classList.remove("hidden");
      return;
    }

    const frag = document.createDocumentFragment();
    reasons.forEach(function (reason) {
      const item = document.createElement("li");
      item.className = "rounded-lg border border-slate-200 dark:border-slate-700 p-3";

      const title = document.createElement("p");
      title.className = "text-sm font-semibold text-slate-800 dark:text-slate-200";
      title.textContent = String(reason.title || "Nguyên nhân");

      const desc = document.createElement("p");
      desc.className = "text-sm text-slate-500 mt-1";
      desc.textContent = String(reason.description || "");

      const badge = document.createElement("span");
      badge.className = "mt-2 inline-flex px-2 py-1 bg-warning-yellow/10 text-warning-yellow text-[11px] font-bold rounded uppercase";
      badge.textContent = String(reason.severity || "Cần theo dõi");

      item.appendChild(title);
      item.appendChild(desc);
      item.appendChild(badge);
      frag.appendChild(item);
    });
    if (reasonList) {
      reasonList.replaceChildren(frag);
    }
  }

  function renderAttentionSubjects(payload) {
    if (!attentionBody) return;
    const subjects = Array.isArray(payload.attention_subjects) ? payload.attention_subjects : [];
    if (!subjects.length) {
      attentionBody.replaceChildren();
      if (attentionEmpty) attentionEmpty.classList.remove("hidden");
      return;
    }
    if (attentionEmpty) attentionEmpty.classList.add("hidden");
    const frag = document.createDocumentFragment();
    subjects.forEach(function (subject) {
      const tr = document.createElement("tr");
      tr.className = "border-t border-slate-100 dark:border-slate-800";
      tr.innerHTML =
        `<td class="px-4 py-3 font-medium">${String(subject.subject_code || "--")}</td>` +
        `<td class="px-4 py-3">${String(subject.subject_name || "--")}</td>` +
        `<td class="px-4 py-3 text-center">${String(subject.latest_score || "--")}</td>`;
      frag.appendChild(tr);
    });
    attentionBody.replaceChildren(frag);
  }

  function renderTrend(payload) {
    if (!trendBars) return;
    const trend = Array.isArray(payload.trend) ? payload.trend : [];

    // Hide static mock bars to prevent visual flicker/duplication.
    const parent = trendBars.parentElement;
    if (parent) {
      Array.from(parent.children).forEach(function (child) {
        if (child !== trendBars) child.style.display = "none";
      });
    }

    const frag = document.createDocumentFragment();
    const visibleCount = Math.max(0, Math.min(trend.length, 6));
    if (parent) {
      if (visibleCount > 0 && visibleCount <= 2) {
        parent.classList.remove("justify-between");
        parent.classList.add("justify-center");
        const approximateBarWidth = visibleCount === 1 ? 220 : 180;
        const approximateGap = visibleCount === 1 ? 0 : 12;
        const targetMaxWidth = (visibleCount * approximateBarWidth) + ((visibleCount - 1) * approximateGap);
        trendBars.style.maxWidth = `${targetMaxWidth}px`;
        trendBars.style.width = "100%";
      } else {
        parent.classList.remove("justify-center");
        parent.classList.add("justify-between");
        trendBars.style.maxWidth = "";
        trendBars.style.width = "100%";
      }
    }
    if (!trend.length) {
      const empty = document.createElement("div");
      empty.className = "w-full text-center text-sm text-[#617289] py-8";
      empty.textContent = "Chưa có dữ liệu diễn biến GPA.";
      frag.appendChild(empty);
      trendBars.replaceChildren(frag);
      return;
    }

    if (trend.length === 1) {
      const item = trend[0] || {};
      const gpa = Number(item.gpa || 0);
      const percent = Math.max(0, Math.min(100, Math.round((gpa / 4) * 100)));

      const col = document.createElement("div");
      col.className = "w-full flex flex-col items-center gap-2";

      const wrap = document.createElement("div");
      wrap.className = "w-full max-w-[240px] rounded-t h-40 relative group bg-primary/20";

      const bar = document.createElement("div");
      bar.className = `${gpa < 2 ? "bg-danger-red" : "bg-primary"} absolute bottom-0 w-full rounded-t`;
      bar.style.height = `${percent}%`;

      const tooltip = document.createElement("div");
      tooltip.className = "absolute -top-8 left-1/2 -translate-x-1/2 bg-slate-800 text-white text-[10px] px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity";
      tooltip.textContent = `GPA: ${gpa.toFixed(2)}`;

      const label = document.createElement("span");
      label.className = `text-xs ${gpa < 2 ? "font-bold text-danger-red" : "text-slate-500"}`;
      label.textContent = `Học kỳ ${item.semester}`;

      wrap.appendChild(bar);
      wrap.appendChild(tooltip);
      col.appendChild(wrap);
      col.appendChild(label);
      frag.appendChild(col);
      trendBars.replaceChildren(frag);
      return;
    }

    trend.slice(-6).forEach(function (item) {
      const col = document.createElement("div");
      col.className = "flex-1 flex flex-col items-center gap-2";

      const wrap = document.createElement("div");
      wrap.className = "w-full rounded-t h-40 relative group bg-primary/20";

      const bar = document.createElement("div");
      const gpa = Number(item.gpa || 0);
      const percent = Math.max(0, Math.min(100, Math.round((gpa / 4) * 100)));
      bar.className = `${gpa < 2 ? "bg-danger-red" : "bg-primary"} absolute bottom-0 w-full rounded-t`;
      bar.style.height = `${percent}%`;

      const tooltip = document.createElement("div");
      tooltip.className = "absolute -top-8 left-1/2 -translate-x-1/2 bg-slate-800 text-white text-[10px] px-2 py-1 rounded opacity-0 group-hover:opacity-100 transition-opacity";
      tooltip.textContent = `GPA: ${gpa.toFixed(2)}`;

      const label = document.createElement("span");
      label.className = `text-xs ${gpa < 2 ? "font-bold text-danger-red" : "text-slate-500"}`;
      label.textContent = `Học kỳ ${item.semester}`;

      wrap.appendChild(bar);
      wrap.appendChild(tooltip);
      col.appendChild(wrap);
      col.appendChild(label);
      frag.appendChild(col);
    });

    trendBars.replaceChildren(frag);
  }

  function renderRecoveryPlan(payload) {
    const plan = (payload && payload.recovery_plan) || {};
    const p1 = plan.step1 || {};
    const p2 = plan.step2 || {};
    const p3 = plan.step3 || {};

    if (step1Title) step1Title.textContent = String(p1.title || "Theo dõi tiến độ học tập");
    if (step1Desc) step1Desc.textContent = String(p1.description || "");
    if (btn) {
      const shouldShowAdvisor = Boolean(p1.show_advisor_button);
      btn.classList.toggle("hidden", !shouldShowAdvisor);
      if (!shouldShowAdvisor && menu) menu.classList.add("hidden");
    }

    if (step2Title) step2Title.textContent = String(p2.title || "Chuẩn bị học kỳ tới");
    if (step2Desc) step2Desc.textContent = String(p2.description || "");
    if (step2Badge) step2Badge.textContent = String(p2.badge || "Theo dõi định kỳ");

    if (step3Title) step3Title.textContent = String(p3.title || "Kế hoạch tín chỉ học kỳ tới");
    if (step3Desc) step3Desc.textContent = String(p3.description || "");
  }

  function renderYearSelect(payload) {
    if (!yearSelect) return;
    const years = ((payload && payload.filters) || {}).years || [];
    const selected = (((payload && payload.filters) || {}).selected || {}).academic_year || "";

    const frag = document.createDocumentFragment();
    years.forEach(function (year) {
      const option = document.createElement("option");
      option.value = year;
      option.textContent = `Năm học ${year}`;
      if (year === selected) option.selected = true;
      frag.appendChild(option);
    });
    if (!years.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Chưa có dữ liệu";
      option.selected = true;
      frag.appendChild(option);
    }
    yearSelect.replaceChildren(frag);
    syncYearTriggerLabel();
    buildYearDropdownOptions();
  }

  function closeYearDropdown() {
    if (!yearMenu || !yearTrigger || !yearArrow) return;
    yearMenu.classList.add("hidden");
    yearTrigger.setAttribute("aria-expanded", "false");
    yearArrow.style.transform = "rotate(0deg)";
  }

  function syncYearTriggerLabel() {
    if (!yearSelect || !yearTriggerLabel) return;
    const selected = yearSelect.options[yearSelect.selectedIndex];
    yearTriggerLabel.textContent = selected ? selected.textContent : "Tất cả năm học";
  }

  function buildYearDropdownOptions() {
    if (!yearSelect || !yearMenu) return;
    const options = Array.from(yearSelect.options || []);
    yearMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const isActive = value === String(yearSelect.value || "");
        return (
          '<button type="button" role="option" data-value="' +
          value.replace(/"/g, "&quot;") +
          '" class="block w-full rounded-lg px-3 py-2 text-left text-sm transition-colors ' +
          (isActive ? "bg-[#2563eb] text-white font-semibold" : "text-[#1e56c9] hover:bg-[#f1f6ff]") +
          '">' +
          String(option.textContent || "") +
          "</button>"
        );
      })
      .join("");
  }

  function initYearDropdown() {
    if (!yearDropdown || !yearTrigger || !yearMenu || !yearSelect) return;

    yearTrigger.addEventListener("click", function () {
      const willOpen = yearMenu.classList.contains("hidden");
      if (willOpen) {
        yearMenu.classList.remove("hidden");
        yearTrigger.setAttribute("aria-expanded", "true");
        if (yearArrow) yearArrow.style.transform = "rotate(180deg)";
      } else {
        closeYearDropdown();
      }
    });

    yearMenu.addEventListener("click", function (event) {
      const option = event.target.closest("button[data-value]");
      if (!option) return;
      const nextValue = String(option.dataset.value || "");
      if (String(yearSelect.value || "") !== nextValue) {
        yearSelect.value = nextValue;
        yearSelect.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        syncYearTriggerLabel();
        buildYearDropdownOptions();
      }
      closeYearDropdown();
    });

    document.addEventListener("click", function (event) {
      if (!yearDropdown.contains(event.target)) {
        closeYearDropdown();
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") closeYearDropdown();
    });

    yearSelect.addEventListener("change", function () {
      syncYearTriggerLabel();
      buildYearDropdownOptions();
    });
  }

  function renderAll(payload) {
    state.payload = payload || {};
    state.selectedYear = ((((state.payload || {}).filters || {}).selected || {}).academic_year || "");

    requestAnimationFrame(function () {
      renderStatus(state.payload);
      renderReasons(state.payload);
      renderTrend(state.payload);
      renderYearSelect(state.payload);
      renderRecoveryPlan(state.payload);
      renderAttentionSubjects(state.payload);
    });
  }

  async function loadDashboard() {
    if (!dashboardApi || state.busy) return;
    state.busy = true;
    try {
      const params = new URLSearchParams();
      if (state.selectedYear) params.set("academic_year", state.selectedYear);
      const response = await fetch(`${dashboardApi}?${params.toString()}`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải dữ liệu cảnh báo học vụ.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải dữ liệu cảnh báo học vụ.");
    } finally {
      state.busy = false;
    }
  }

  if (yearSelect) {
    yearSelect.addEventListener("change", function () {
      state.selectedYear = String(yearSelect.value || "");
      loadDashboard();
    });
  }

  initYearDropdown();

  if (btn && menu) {
    btn.addEventListener("click", function (event) {
      event.stopPropagation();
      menu.classList.toggle("hidden");
    });

    document.addEventListener("click", function (event) {
      if (!menu.contains(event.target) && !btn.contains(event.target)) {
        menu.classList.add("hidden");
      }
    });
  }

  const initialPayload = parseInitialPayload();
  if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }
});
