document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.academicResultsDashboardApi || "";
  const reviewRequestApi = body.dataset.academicResultsReviewRequestApi || "";
  const FILTER_STORAGE_KEY = "academic-results.filters:" + String(window.location.pathname || "");
  const SCROLL_STORAGE_KEY = "academic-results.scroll:" + String(window.location.pathname || "");
  const scrollContainer =
    document.getElementById("mainContent") ||
    document.querySelector("main.flex-1.min-w-0.overflow-y-auto") ||
    document.querySelector("main");

  const warningTitle = document.getElementById("academicResultsWarningTitle");
  const warningMessage = document.getElementById("academicResultsWarningMessage");
  const warningBanner = document.getElementById("academicResultsWarningBanner");
  const warningIconWrap = document.getElementById("academicResultsWarningIconWrap");
  const warningIcon = document.getElementById("academicResultsWarningIcon");
  const warningAction = document.getElementById("academicResultsWarningAction");
  const cumulativeGpaEl = document.getElementById("academicResultsCumulativeGpa");
  const semesterGpaEl = document.getElementById("academicResultsSemesterGpa");
  const cumulativeGpaDeltaEl = document.getElementById("academicResultsCumulativeGpaDelta");
  const cumulativeGpaDeltaIconEl = document.getElementById("academicResultsCumulativeGpaDeltaIcon");
  const cumulativeGpaDeltaValueEl = document.getElementById("academicResultsCumulativeGpaDeltaValue");
  const semesterGpaDeltaEl = document.getElementById("academicResultsSemesterGpaDelta");
  const semesterGpaDeltaIconEl = document.getElementById("academicResultsSemesterGpaDeltaIcon");
  const semesterGpaDeltaValueEl = document.getElementById("academicResultsSemesterGpaDeltaValue");
  const earnedCreditsEl = document.getElementById("academicResultsEarnedCredits");
  const requiredCreditsEl = document.getElementById("academicResultsRequiredCredits");
  const progressBarEl = document.getElementById("academicResultsProgressBar");
  const rankLabelEl = document.getElementById("academicResultsRankLabel");

  const yearBtn = document.getElementById("yearBtn");
  const yearText = document.getElementById("yearText");
  const yearArrow = document.getElementById("yearArrow");
  const yearMenu = document.getElementById("yearMenu");
  const semesterBtn = document.getElementById("semesterBtn");
  const semesterText = document.getElementById("semesterText");
  const semesterArrow = document.getElementById("semesterArrow");
  const semesterMenu = document.getElementById("semesterMenu");

  const chartContainer = document.getElementById("academicResultsCreditChart");
  const gpaTrendBars = document.getElementById("academicResultsGpaTrendBars");
  const gpaChartTypeBtn = document.getElementById("academicResultsGpaChartTypeBtn");
  const gpaChartTypeText = document.getElementById("academicResultsGpaChartTypeText");
  const gpaChartTypeArrow = document.getElementById("academicResultsGpaChartTypeArrow");
  const gpaChartTypeMenu = document.getElementById("academicResultsGpaChartTypeMenu");
  const tableBody = document.getElementById("academicResultsTableBody");
  const paginationSummaryEl = document.getElementById("academicResultsPaginationSummary");
  const pagePrevBtn = document.getElementById("academicResultsPagePrev");
  const pageNextBtn = document.getElementById("academicResultsPageNext");
  const pageNumbersWrap = document.getElementById("academicResultsPageNumbers");

  const termRegisteredCreditsEl = document.getElementById("academicResultsTermRegisteredCredits");
  const termEarnedCreditsEl = document.getElementById("academicResultsTermEarnedCredits");
  const termFailedCoursesEl = document.getElementById("academicResultsTermFailedCourses");
  const termGpaEl = document.getElementById("academicResultsTermGpa");
  const knowledgeLabelEls = [
    document.getElementById("academicResultsKnowledgeLabel1"),
    document.getElementById("academicResultsKnowledgeLabel2"),
    document.getElementById("academicResultsKnowledgeLabel3"),
  ];
  const knowledgeValueEls = [
    document.getElementById("academicResultsKnowledgeValue1"),
    document.getElementById("academicResultsKnowledgeValue2"),
    document.getElementById("academicResultsKnowledgeValue3"),
  ];
  const knowledgeBarEls = [
    document.getElementById("academicResultsKnowledgeBar1"),
    document.getElementById("academicResultsKnowledgeBar2"),
    document.getElementById("academicResultsKnowledgeBar3"),
  ];
  const knowledgeHintEl = document.getElementById("academicResultsKnowledgeHint");

  const state = {
    payload: null,
    selectedYear: "",
    selectedSemester: 0,
    currentPage: 1,
    pageSize: 10,
    busy: false,
    gpaChartType: "bar",
    gpaLineChart: null,
  };

  function getScrollTop() {
    if (!scrollContainer) return Number(window.scrollY || 0);
    return Number(scrollContainer.scrollTop || 0);
  }

  function applyScrollTop(nextTop) {
    const safeTop = Number.isFinite(nextTop) && nextTop >= 0 ? nextTop : 0;
    if (!scrollContainer) {
      window.scrollTo(0, safeTop);
      return;
    }
    scrollContainer.scrollTop = safeTop;
  }

  function saveScrollPosition() {
    try {
      window.sessionStorage.setItem(
        SCROLL_STORAGE_KEY,
        JSON.stringify({
          path: String(window.location.pathname || ""),
          top: getScrollTop(),
        })
      );
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let raw = "";
    try {
      raw = window.sessionStorage.getItem(SCROLL_STORAGE_KEY) || "";
    } catch (_error) {
      raw = "";
    }
    if (!raw) return;

    let parsed = null;
    try {
      parsed = JSON.parse(raw);
    } catch (_error) {
      parsed = null;
    }
    if (!parsed || String(parsed.path || "") !== String(window.location.pathname || "")) return;

    const top = Number(parsed.top);
    if (!Number.isFinite(top) || top < 0) return;

    applyScrollTop(top);
    window.requestAnimationFrame(function () {
      applyScrollTop(top);
    });
  }

  function readPersistedFilters() {
    try {
      const raw = window.localStorage.getItem(FILTER_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_error) {
      return null;
    }
  }

  function persistFilters() {
    const payload = {
      academic_year: String(state.selectedYear || "").trim(),
      semester: Number(state.selectedSemester || 0) || 0,
      gpa_chart_type: state.gpaChartType === "line" ? "line" : "bar",
    };
    try {
      window.localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function parseInitialPayload() {
    const node = document.getElementById("academicResultsInitialPayload");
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

  function openReviewReasonModal() {
    return new Promise(function (resolve) {
      const overlay = document.createElement("div");
      overlay.className = "fixed inset-0 z-[120] bg-black/50 flex items-center justify-center p-4";
      overlay.innerHTML =
        '<div class="w-full max-w-xl rounded-2xl border border-[#dbe0e6] dark:border-[#2a3038] bg-white dark:bg-[#111827] shadow-2xl">' +
        '<div class="px-5 py-4 border-b border-[#eef2f7] dark:border-[#2a3038]">' +
        '<h3 class="text-lg font-bold text-[#111418] dark:text-white">Nhập lý do phúc khảo</h3>' +
        '<p class="mt-1 text-sm text-[#617289] dark:text-[#97a5b6]">Vui lòng nêu rõ nội dung cần được xem xét lại.</p>' +
        "</div>" +
        '<div class="px-5 py-4">' +
        '<textarea id="academicResultsReviewReasonInput" class="w-full min-h-[120px] rounded-xl border border-[#dbe0e6] dark:border-[#3a4454] bg-white dark:bg-[#0f172a] px-3 py-2 text-sm text-[#111418] dark:text-white outline-none focus:ring-2 focus:ring-primary" placeholder="Ví dụ: Em đề nghị kiểm tra lại điểm thành phần và điểm tổng kết..."></textarea>' +
        '<p id="academicResultsReviewReasonError" class="mt-2 hidden text-xs font-medium text-rose-600 dark:text-rose-400">Vui lòng nhập lý do phúc khảo.</p>' +
        "</div>" +
        '<div class="px-5 pb-5 flex items-center justify-end gap-3">' +
        '<button type="button" data-review-modal-action="cancel" class="inline-flex items-center justify-center rounded-xl px-4 py-2 text-sm font-semibold border border-[#dbe0e6] dark:border-[#3a4454] text-[#334155] dark:text-[#cbd5e1] hover:bg-[#f8fafc] dark:hover:bg-[#1f2937]">Hủy</button>' +
        '<button type="button" data-review-modal-action="submit" class="inline-flex items-center justify-center rounded-xl px-4 py-2 text-sm font-semibold bg-primary text-white hover:opacity-90">Gửi yêu cầu</button>' +
        "</div>" +
        "</div>";

      let settled = false;
      function cleanup(result) {
        if (settled) return;
        settled = true;
        document.removeEventListener("keydown", onEsc);
        overlay.remove();
        resolve(result);
      }

      function onEsc(event) {
        if (event.key === "Escape") {
          cleanup(null);
        }
      }

      const input = overlay.querySelector("#academicResultsReviewReasonInput");
      const errorText = overlay.querySelector("#academicResultsReviewReasonError");
      const cancelBtn = overlay.querySelector('[data-review-modal-action="cancel"]');
      const submitBtn = overlay.querySelector('[data-review-modal-action="submit"]');

      cancelBtn.addEventListener("click", function () {
        cleanup(null);
      });
      submitBtn.addEventListener("click", function () {
        const reasonText = String(input ? input.value : "").trim();
        if (!reasonText) {
          if (errorText) errorText.classList.remove("hidden");
          if (input) input.focus();
          return;
        }
        cleanup(reasonText);
      });
      if (input) {
        input.addEventListener("input", function () {
          if (errorText) errorText.classList.add("hidden");
        });
      }
      overlay.addEventListener("click", function (event) {
        if (event.target === overlay) {
          cleanup(null);
        }
      });

      document.body.appendChild(overlay);
      document.addEventListener("keydown", onEsc);
      if (input) input.focus();
    });
  }

  function closeMenus() {
    if (yearMenu) yearMenu.classList.add("hidden");
    if (semesterMenu) semesterMenu.classList.add("hidden");
    if (gpaChartTypeMenu) gpaChartTypeMenu.classList.add("hidden");
    if (yearArrow) yearArrow.style.transform = "rotate(0deg)";
    if (semesterArrow) semesterArrow.style.transform = "rotate(0deg)";
    if (gpaChartTypeArrow) gpaChartTypeArrow.style.transform = "rotate(0deg)";
  }

  function toggleMenu(menu, arrow) {
    if (!menu) return;
    const open = menu.classList.contains("hidden");
    closeMenus();
    if (open) {
      menu.classList.remove("hidden");
      if (arrow) arrow.style.transform = "rotate(180deg)";
    }
  }

  function createMenuItem(label, onSelect, options) {
    const opts = options || {};
    const isSelected = Boolean(opts.selected);
    const li = document.createElement("li");
    li.className = [
      "px-4 py-2 rounded-lg cursor-pointer transition-colors whitespace-nowrap",
      isSelected
        ? "bg-[#eaf3ff] text-primary font-semibold"
        : "hover:bg-gray-100 dark:hover:bg-[#2a3038] text-[#111418] dark:text-white",
    ].join(" ");
    li.textContent = label;
    li.addEventListener("click", function () {
      closeMenus();
      onSelect();
    });
    return li;
  }

  function syncGpaChartTypeDropdown() {
    if (gpaChartTypeText) {
      gpaChartTypeText.textContent = state.gpaChartType === "line" ? "Biểu đồ đường" : "Biểu đồ cột";
    }
    if (gpaChartTypeMenu) {
      const items = gpaChartTypeMenu.querySelectorAll("[data-gpa-chart-type]");
      items.forEach(function (item) {
        const type = String(item.getAttribute("data-gpa-chart-type") || "");
        const selected = type === state.gpaChartType;
        item.classList.toggle("bg-[#2563eb]", selected);
        item.classList.toggle("text-white", selected);
        item.classList.toggle("hover:bg-[#2563eb]", selected);
      });
    }
  }

  function renderFilters(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};
    const years = Array.isArray(filters.years) ? filters.years : [];
    const semesters = Array.isArray(filters.semesters) ? filters.semesters : [];

    if (yearText) {
      yearText.innerHTML = `Năm Học: <span class="text-primary">${selected.academic_year || "Tất cả năm"}</span>`;
    }
    if (semesterText) {
      const selectedSemester = Number(selected.semester || 0);
      semesterText.innerHTML =
        selectedSemester > 0
          ? `<span class="text-primary font-semibold">Học kỳ ${selectedSemester}</span>`
          : `<span class="text-primary font-semibold">Tất cả học kỳ</span>`;
    }

    if (yearMenu) {
      const frag = document.createDocumentFragment();
      years.forEach(function (yearValue) {
        const normalizedYear = String(yearValue || "");
        frag.appendChild(
          createMenuItem(yearValue, function () {
            state.selectedYear = normalizedYear;
            state.selectedSemester = 0;
            loadDashboard();
          }, { selected: normalizedYear === String(selected.academic_year || "") })
        );
      });
      if (!years.length) {
        frag.appendChild(createMenuItem("--", function () {}));
      }
      yearMenu.replaceChildren(frag);
    }

    if (semesterMenu) {
      const frag = document.createDocumentFragment();
      frag.appendChild(
        createMenuItem("Tất cả học kỳ", function () {
          state.selectedSemester = 0;
          loadDashboard();
        }, { selected: Number(selected.semester || 0) === 0 })
      );
      semesters.forEach(function (semesterValue) {
        const normalizedSemester = Number(semesterValue || 0);
        frag.appendChild(
          createMenuItem(`Học kỳ ${semesterValue}`, function () {
            state.selectedSemester = normalizedSemester;
            loadDashboard();
          }, { selected: normalizedSemester === Number(selected.semester || 0) })
        );
      });
      semesterMenu.replaceChildren(frag);
    }
  }

  function renderSummary(payload) {
    const summary = (payload && payload.summary) || {};
    const warningSummary = (payload && payload.warning_summary) || summary;
    const warningLevel = Number(warningSummary.warning_level || 0);
    const hasEnoughData = Boolean(warningSummary.has_enough_data);
    const isWarning = warningLevel > 0;
    const toneKey = warningLevel >= 2 ? "danger" : (warningLevel === 1 ? "watch" : "safe");
    const toneClasses = {
      banner: [
        "bg-red-50", "dark:bg-red-900/20", "border-red-200", "dark:border-red-800/50",
        "bg-amber-50", "dark:bg-amber-900/20", "border-amber-200", "dark:border-amber-800/50",
        "bg-emerald-50", "dark:bg-emerald-900/20", "border-emerald-200", "dark:border-emerald-800/50",
      ],
      iconWrap: [
        "bg-red-100", "dark:bg-red-900/40", "text-red-600", "dark:text-red-400",
        "bg-amber-100", "dark:bg-amber-900/40", "text-amber-600", "dark:text-amber-400",
        "bg-emerald-100", "dark:bg-emerald-900/40", "text-emerald-600", "dark:text-emerald-400",
      ],
      title: [
        "text-red-800", "dark:text-red-200",
        "text-amber-800", "dark:text-amber-200",
        "text-emerald-800", "dark:text-emerald-200",
      ],
      message: [
        "text-red-700", "dark:text-red-300",
        "text-amber-700", "dark:text-amber-300",
        "text-emerald-700", "dark:text-emerald-300",
      ],
      action: [
        "bg-red-500", "hover:bg-red-600", "shadow-red-500/20",
        "bg-amber-500", "hover:bg-amber-600", "shadow-amber-500/20",
        "bg-emerald-500", "hover:bg-emerald-600", "shadow-emerald-500/20",
      ],
    };
    const toneMap = {
      safe: {
        banner: ["bg-emerald-50", "dark:bg-emerald-900/20", "border-emerald-200", "dark:border-emerald-800/50"],
        iconWrap: ["bg-emerald-100", "dark:bg-emerald-900/40", "text-emerald-600", "dark:text-emerald-400"],
        title: ["text-emerald-800", "dark:text-emerald-200"],
        message: ["text-emerald-700", "dark:text-emerald-300"],
        action: ["bg-emerald-500", "hover:bg-emerald-600", "shadow-emerald-500/20"],
      },
      watch: {
        banner: ["bg-amber-50", "dark:bg-amber-900/20", "border-amber-200", "dark:border-amber-800/50"],
        iconWrap: ["bg-amber-100", "dark:bg-amber-900/40", "text-amber-600", "dark:text-amber-400"],
        title: ["text-amber-800", "dark:text-amber-200"],
        message: ["text-amber-700", "dark:text-amber-300"],
        action: ["bg-amber-500", "hover:bg-amber-600", "shadow-amber-500/20"],
      },
      danger: {
        banner: ["bg-red-50", "dark:bg-red-900/20", "border-red-200", "dark:border-red-800/50"],
        iconWrap: ["bg-red-100", "dark:bg-red-900/40", "text-red-600", "dark:text-red-400"],
        title: ["text-red-800", "dark:text-red-200"],
        message: ["text-red-700", "dark:text-red-300"],
        action: ["bg-red-500", "hover:bg-red-600", "shadow-red-500/20"],
      },
    };

    function applyTone(element, allClasses, activeClasses) {
      if (!element) return;
      element.classList.remove.apply(element.classList, allClasses);
      element.classList.add.apply(element.classList, activeClasses);
    }

    applyTone(warningBanner, toneClasses.banner, toneMap[toneKey].banner);
    applyTone(warningIconWrap, toneClasses.iconWrap, toneMap[toneKey].iconWrap);
    applyTone(warningTitle, toneClasses.title, toneMap[toneKey].title);
    applyTone(warningMessage, toneClasses.message, toneMap[toneKey].message);
    applyTone(warningAction, toneClasses.action, toneMap[toneKey].action);
    if (warningIcon) {
      warningIcon.textContent = isWarning ? "warning" : "check_circle";
    }

    if (warningTitle) {
      if (!hasEnoughData) {
        warningTitle.textContent = "Sinh viên hiện chưa thuộc diện cảnh báo học vụ";
      } else if (warningLevel <= 0) {
        warningTitle.textContent = "An toàn";
      } else {
        warningTitle.textContent = warningSummary.warning_title || "Không có cảnh báo";
      }
    }
    if (warningMessage) {
      warningMessage.textContent = hasEnoughData
        ? (warningSummary.warning_message || "")
        : "Hiện chưa có đủ kết quả học tập để đánh giá cảnh báo học vụ.";
    }

    if (cumulativeGpaEl) {
      const value = Number(summary.cumulative_gpa || 0).toFixed(2);
      cumulativeGpaEl.innerHTML = `${value}<span class="text-lg text-slate-400 font-normal">/4.0</span>`;
    }
    if (semesterGpaEl) {
      const value = Number(summary.semester_gpa || 0).toFixed(2);
      semesterGpaEl.innerHTML = `${value}<span class="text-lg text-slate-400 font-normal">/4.0</span>`;
    }

    function renderGpaDelta(deltaElement, iconElement, valueElement, rawDelta) {
      if (!deltaElement) return;
      const deltaValue = Number(rawDelta || 0);
      const safeDelta = Number.isFinite(deltaValue) ? deltaValue : 0;
      const isUp = safeDelta > 0;
      const isDown = safeDelta < 0;
      const absText = Math.abs(safeDelta).toFixed(2);
      const signedText = (isUp ? "+" : isDown ? "-" : "") + absText;

      deltaElement.classList.remove("text-emerald-500", "text-rose-500", "text-slate-500");
      deltaElement.classList.add(isUp ? "text-emerald-500" : isDown ? "text-rose-500" : "text-slate-500");
      if (valueElement) {
        valueElement.textContent = signedText;
      }

      if (iconElement) {
        iconElement.textContent = isUp ? "north" : isDown ? "south" : "remove";
      }
    }

    renderGpaDelta(
      cumulativeGpaDeltaEl,
      cumulativeGpaDeltaIconEl,
      cumulativeGpaDeltaValueEl,
      summary.cumulative_gpa_delta
    );
    renderGpaDelta(
      semesterGpaDeltaEl,
      semesterGpaDeltaIconEl,
      semesterGpaDeltaValueEl,
      summary.semester_gpa_delta
    );

    if (earnedCreditsEl) {
      earnedCreditsEl.innerHTML = `${summary.earned_credits || 0}<span class="text-lg text-slate-400 font-normal">/<span id="academicResultsRequiredCredits">${summary.required_credits || 0}</span></span>`;
    }
    if (requiredCreditsEl) requiredCreditsEl.textContent = String(summary.required_credits || 0);
    if (progressBarEl) progressBarEl.style.width = `${Math.max(0, Math.min(100, Number(summary.progress_percent || 0)))}%`;
    if (rankLabelEl) rankLabelEl.textContent = summary.rank_label || "--";

    const term = (payload && payload.term_summary) || {};
    if (termRegisteredCreditsEl) termRegisteredCreditsEl.textContent = String(term.registered_credits || 0);
    if (termEarnedCreditsEl) termEarnedCreditsEl.textContent = String(term.earned_credits || 0);
    if (termFailedCoursesEl) termFailedCoursesEl.textContent = String(term.failed_courses || 0);
    if (termGpaEl) termGpaEl.textContent = Number(term.semester_gpa || 0).toFixed(2);
  }

  function renderChart(payload) {
    if (!chartContainer) return;
    const items = Array.isArray(payload.credit_chart) ? payload.credit_chart : [];
    const frag = document.createDocumentFragment();

    if (!items.length) {
      const empty = document.createElement("div");
      empty.className = "w-full text-center text-sm text-[#617289] py-8";
      empty.textContent = "Chưa có dữ liệu tín chỉ theo học kỳ.";
      frag.appendChild(empty);
      chartContainer.replaceChildren(frag);
      return;
    }

    const visibleItems = items.slice(-6);
    const canCenterLargeBars = visibleItems.length > 0 && visibleItems.length <= 3;
    const yMax = 19;

    const outer = document.createElement("div");
    outer.className = "w-full h-full grid grid-cols-[40px_1fr] gap-2";

    const yAxis = document.createElement("div");
    yAxis.className = "h-[176px] relative text-right pr-1 text-[#94a3b8] text-xs font-medium";
    const plot = document.createElement("div");
    plot.className = "h-[176px] relative";

    [0, 0.25, 0.5, 0.75, 1].forEach(function (ratio, idx) {
      const tickMap = [19, 15, 10, 5, 0];
      const tickValue = tickMap[idx];
      const y = `${ratio * 100}%`;

      const tick = document.createElement("span");
      tick.className = "absolute right-1 -translate-y-1/2";
      tick.style.top = y;
      tick.textContent = String(tickValue);
      yAxis.appendChild(tick);

      const grid = document.createElement("div");
      grid.className = `absolute left-0 right-0 -translate-y-1/2 border-t ${idx === 4 ? "border-[#d1d5db]" : "border-[#e5e7eb]"}`;
      grid.style.top = y;
      plot.appendChild(grid);
    });

    const bars = document.createElement("div");
    bars.className = "absolute inset-0 flex items-end px-4";
    bars.classList.toggle("justify-center", canCenterLargeBars);
    bars.classList.toggle("justify-between", !canCenterLargeBars);
    bars.style.gap = canCenterLargeBars ? "2.25rem" : "1rem";

    visibleItems.forEach(function (item) {
      const achieved = Number(item.achieved_credits || 0);
      const percent = Math.max(0, Math.min(100, (achieved / yMax) * 100));

      const col = document.createElement("div");
      col.className = "relative h-full flex flex-col items-center";
      col.style.width = canCenterLargeBars ? "42px" : "32px";

      const wrap = document.createElement("div");
      wrap.className = "w-full h-full relative flex items-end group";

      const bar = document.createElement("div");
      bar.className = "w-full rounded-t-[6px] bg-primary transition-[filter] duration-150 group-hover:brightness-95";
      bar.style.height = `${percent}%`;
      bar.title = `Đạt được: ${achieved} | Mục tiêu: ${Number(item.target_credits || 0)}`;

      const value = document.createElement("span");
      value.className = "pointer-events-none absolute left-1/2 -translate-x-1/2 whitespace-nowrap rounded-md bg-slate-100 px-1.5 py-0.5 text-xs font-bold text-primary opacity-0 transition-opacity duration-150 group-hover:opacity-100";
      value.style.bottom = `calc(${percent}% + 8px)`;
      value.textContent = String(achieved);

      const label = document.createElement("span");
      label.className = "absolute -bottom-5 left-1/2 -translate-x-1/2 whitespace-nowrap text-xs font-medium text-[#64748b] leading-none";
      const rawLabel = String(item.label || "--").trim();
      const shortLabel = rawLabel.split("/")[0] || rawLabel;
      label.textContent = shortLabel;

      wrap.appendChild(value);
      wrap.appendChild(bar);
      col.appendChild(wrap);
      col.appendChild(label);
      bars.appendChild(col);
    });

    plot.appendChild(bars);
    outer.appendChild(yAxis);
    outer.appendChild(plot);
    frag.appendChild(outer);
    chartContainer.replaceChildren(frag);
  }

  function renderGpaTrend(payload) {
    if (!gpaTrendBars) return;
    const trend = Array.isArray(payload.credit_chart) ? payload.credit_chart : [];
    const frag = document.createDocumentFragment();

    if (!trend.length) {
      const empty = document.createElement("div");
      empty.className = "w-full text-center text-sm text-[#617289] py-8";
      empty.textContent = "Chưa có dữ liệu diễn biến GPA.";
      frag.appendChild(empty);
      gpaTrendBars.replaceChildren(frag);
      return;
    }

    const visibleItems = trend.slice(-6);
    function getSemesterLabel(semester) {
      const raw = String(semester || "").trim();
      if (!raw) return "HK--";
      if (/^\d+$/.test(raw)) return `HK${raw}`;
      return raw;
    }

    const chartType = state.gpaChartType === "line" ? "line" : "bar";
    const canCenterLargeBars = visibleItems.length > 0 && visibleItems.length <= 3;
    gpaTrendBars.className = "relative z-10 h-full overflow-visible";

    if (chartType === "line") {
      if (state.gpaLineChart && typeof state.gpaLineChart.destroy === "function") {
        state.gpaLineChart.destroy();
      }
      state.gpaLineChart = null;

      const canvasWrap = document.createElement("div");
      canvasWrap.className = "absolute inset-0";
      const canvas = document.createElement("canvas");
      canvas.className = "h-full w-full";
      canvasWrap.appendChild(canvas);
      frag.appendChild(canvasWrap);

      const semesterLabels = document.createElement("div");
      semesterLabels.className = "pointer-events-none absolute inset-x-0 -bottom-5 flex items-center justify-between";
      visibleItems.forEach(function (item) {
        const label = document.createElement("span");
        label.className = "text-xs font-medium text-[#64748b] dark:text-slate-300 leading-none";
        label.textContent = getSemesterLabel(item.semester);
        semesterLabels.appendChild(label);
      });
      frag.appendChild(semesterLabels);
      gpaTrendBars.replaceChildren(frag);

      if (typeof window.Chart === "function") {
        const labels = visibleItems.map(function (item) {
          return getSemesterLabel(item.semester);
        });
        const values = visibleItems.map(function (item) {
          return Math.max(0, Math.min(4, Number(item.gpa || 0)));
        });

        state.gpaLineChart = new window.Chart(canvas.getContext("2d"), {
          type: "line",
          data: {
            labels: labels,
            datasets: [
              {
                data: values,
                borderColor: "#3b82f6",
                backgroundColor: "#2563eb",
                borderWidth: 2,
                tension: 0.2,
                pointRadius: 6,
                pointHoverRadius: 7,
                pointBorderWidth: 0,
                pointBackgroundColor: "#2563eb",
                fill: false,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            interaction: {
              mode: "nearest",
              intersect: true,
            },
            plugins: {
              legend: { display: false },
              tooltip: {
                callbacks: {
                  title: function (ctx) {
                    return "";
                  },
                  label: function (ctx) {
                    return `${Number(ctx.raw || 0).toFixed(2)}`;
                  },
                },
              },
            },
            scales: {
              x: {
                display: false,
                offset: false,
                grid: { display: false, drawBorder: false, drawTicks: false },
                border: { display: false },
                ticks: { display: false },
              },
              y: {
                display: false,
                min: 0,
                max: 4,
                ticks: {
                  stepSize: 1,
                  display: false,
                  color: "#94a3b8",
                  callback: function (value) {
                    return `${Number(value).toFixed(1)}`;
                  },
                },
                border: { display: false },
                grid: {
                  display: false,
                  drawBorder: false,
                  drawTicks: false,
                },
              },
            },
          },
        });
      }
      return;
    }

    if (state.gpaLineChart && typeof state.gpaLineChart.destroy === "function") {
      state.gpaLineChart.destroy();
      state.gpaLineChart = null;
    }

    gpaTrendBars.classList.add("flex", "items-end", "px-4");
    gpaTrendBars.classList.toggle("justify-center", canCenterLargeBars);
    gpaTrendBars.classList.toggle("justify-between", !canCenterLargeBars);
    gpaTrendBars.style.gap = canCenterLargeBars ? "2.25rem" : "1rem";

    visibleItems.forEach(function (item) {
      const col = document.createElement("div");
      col.className = "relative h-full flex flex-col items-center";
      col.style.width = canCenterLargeBars ? "42px" : "32px";

      const wrap = document.createElement("div");
      wrap.className = "w-full h-full relative flex items-end group";

      const gpa = Number(item.gpa || 0);
      const percent = Math.max(0, Math.min(100, (gpa / 4) * 100));
      const dataNode = document.createElement("div");
      dataNode.className = "w-full rounded-t-[6px] bg-[#1d72f3] transition-[filter] duration-150 group-hover:brightness-95";
      dataNode.style.height = `${percent}%`;
      dataNode.setAttribute("aria-label", `${getSemesterLabel(item.semester)}: GPA ${gpa.toFixed(2)}`);

      const tooltip = document.createElement("div");
      tooltip.className = "pointer-events-none absolute left-1/2 -translate-x-1/2 whitespace-nowrap rounded-md bg-slate-100 px-2 py-0.5 text-xs font-bold text-primary opacity-0 transition-opacity duration-150 group-hover:opacity-100";
      tooltip.textContent = `${gpa.toFixed(2)}`;
      tooltip.style.bottom = `calc(${percent}% + 8px)`;

      const label = document.createElement("span");
      label.className = "absolute -bottom-5 left-1/2 -translate-x-1/2 text-xs font-medium text-[#64748b] dark:text-slate-300 leading-none";
      label.textContent = getSemesterLabel(item.semester);

      wrap.appendChild(tooltip);
      wrap.appendChild(dataNode);
      col.appendChild(wrap);
      col.appendChild(label);
      frag.appendChild(col);
    });

    gpaTrendBars.replaceChildren(frag);
  }

  function renderRows(payload) {
    if (!tableBody) return;
    const rows = Array.isArray(payload.rows) ? payload.rows : [];
    const totalRows = rows.length;
    const totalPages = Math.max(Math.ceil(totalRows / state.pageSize), 1);
    if (state.currentPage > totalPages) state.currentPage = totalPages;
    if (state.currentPage < 1) state.currentPage = 1;
    const startIndex = totalRows > 0 ? (state.currentPage - 1) * state.pageSize : 0;
    const endIndexExclusive = Math.min(startIndex + state.pageSize, totalRows);
    const pageRows = rows.slice(startIndex, endIndexExclusive);
    const frag = document.createDocumentFragment();

    if (!totalRows) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 9;
      td.className = "px-6 py-8 text-center text-sm text-[#617289]";
      td.textContent = "Không có dữ liệu điểm cho bộ lọc hiện tại.";
      tr.appendChild(td);
      frag.appendChild(tr);
      tableBody.replaceChildren(frag);
      renderPagination(totalRows, 0, 0, totalPages);
      return;
    }

    pageRows.forEach(function (item) {
      const tr = document.createElement("tr");
      tr.className = item.row_class || "hover:bg-slate-50/50 dark:hover:bg-slate-800/30 transition-colors";

      function td(cls, text) {
        const el = document.createElement("td");
        el.className = cls;
        el.textContent = text;
        return el;
      }

      tr.appendChild(td("px-6 py-4 text-[12px] font-bold text-slate-900 dark:text-slate-300", item.subject_code || "--"));
      tr.appendChild(td("px-6 py-4 text-sm text-slate-700 dark:text-slate-400", item.subject_name || "--"));
      tr.appendChild(td("px-6 py-4 text-sm text-slate-700 dark:text-slate-400 text-center", String(item.credits || 0)));
      tr.appendChild(td("px-6 py-4 text-sm text-slate-700 dark:text-slate-400 text-center", item.process_score_text || "--"));
      tr.appendChild(td("px-6 py-4 text-sm text-slate-700 dark:text-slate-400 text-center", item.final_exam_score_text || "--"));
      tr.appendChild(td("px-6 py-4 text-sm font-semibold text-slate-600 dark:text-slate-300 text-center", item.total_score_text || "--"));
      tr.appendChild(td("px-6 py-4 text-sm font-semibold text-slate-600 dark:text-slate-300 text-center", `${item.grade_4_text || "--"} (${item.grade_letter || "--"})`));

      const statusTd = document.createElement("td");
      statusTd.className = "px-6 py-4 text-center";
      const badge = document.createElement("span");
      badge.className = `inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium mx-auto ${item.status_badge || "bg-slate-100 text-slate-700"}`;
      badge.textContent = item.status_label || "--";
      statusTd.appendChild(badge);

      const actionTd = document.createElement("td");
      actionTd.className = "px-6 py-4 text-right";
      const regradeState = String(item.regrade_state || "hidden");
      if (regradeState === "available") {
        const action = document.createElement("button");
        action.type = "button";
        action.className = "text-xs font-semibold text-primary hover:underline flex items-center gap-1 ml-auto";
        action.innerHTML = '<span class="material-symbols-outlined text-sm">history_edu</span>Phúc khảo';
        action.addEventListener("click", async function () {
          if (!reviewRequestApi) {
            window.alert("Chức năng phúc khảo chưa sẵn sàng.");
            return;
          }
          const scoreRecordId = Number(item.score_record_id || 0);
          if (scoreRecordId <= 0) {
            window.alert("Không xác định được bản ghi điểm để phúc khảo.");
            return;
          }
          const reasonText = await openReviewReasonModal();
          if (!reasonText) return;
          action.disabled = true;
          try {
            const response = await fetch(reviewRequestApi, {
              method: "POST",
              headers: {
                "Content-Type": "application/json",
                "X-CSRFToken": getCsrfToken(),
                Accept: "application/json",
              },
              credentials: "same-origin",
              body: JSON.stringify({
                score_record_id: scoreRecordId,
                reason: reasonText,
              }),
            });
            const data = await readJsonSafe(response);
            if (!response.ok) {
              throw new Error(data.error || "Không thể gửi yêu cầu phúc khảo.");
            }
            window.alert(data.message || "Đã gửi yêu cầu phúc khảo.");
            await loadDashboard();
          } catch (error) {
            window.alert(error.message || "Không thể gửi yêu cầu phúc khảo.");
          } finally {
            action.disabled = false;
          }
        });
        actionTd.appendChild(action);
      } else if (regradeState === "expired") {
        const expiredBadge = document.createElement("span");
        expiredBadge.className =
          "inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-400 cursor-not-allowed";
        expiredBadge.innerHTML = '<span class="material-symbols-outlined text-sm">history_edu</span>Phúc khảo';
        actionTd.appendChild(expiredBadge);
      } else if (regradeState === "submitted") {
        const submittedBadge = document.createElement("span");
        submittedBadge.className =
          "inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-400";
        submittedBadge.textContent = "Đã gửi";
        actionTd.appendChild(submittedBadge);
      }

      tr.appendChild(statusTd);
      tr.appendChild(actionTd);
      frag.appendChild(tr);
    });

    tableBody.replaceChildren(frag);
    renderPagination(totalRows, startIndex + 1, endIndexExclusive, totalPages);
  }

  function createPageButton(label, page, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = String(label);
    button.className = isActive
      ? "inline-flex h-9 min-w-[36px] items-center justify-center rounded-lg bg-primary px-2 text-sm font-semibold text-white"
      : "inline-flex h-9 min-w-[36px] items-center justify-center rounded-lg border border-[#dbe0e6] bg-white px-2 text-sm font-medium text-[#334155] transition hover:bg-[#f8fafc] dark:border-[#2a3038] dark:bg-[#1a222c] dark:text-[#cbd5e1] dark:hover:bg-[#243041]";
    if (!isActive) {
      button.addEventListener("click", function () {
        state.currentPage = page;
        renderRows(state.payload || {});
      });
    } else {
      button.disabled = true;
    }
    return button;
  }

  function createEllipsis() {
    const span = document.createElement("span");
    span.className = "inline-flex h-9 min-w-[24px] items-center justify-center text-sm text-[#64748b]";
    span.textContent = "...";
    return span;
  }

  function buildVisiblePages(totalPages, currentPage) {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, function (_item, idx) {
        return idx + 1;
      });
    }
    const pages = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) pages.push("...");
    for (let page = start; page <= end; page += 1) pages.push(page);
    if (end < totalPages - 1) pages.push("...");
    pages.push(totalPages);
    return pages;
  }

  function renderPagination(totalRows, from, to, totalPages) {
    if (paginationSummaryEl) {
      paginationSummaryEl.textContent = `Hiển thị ${from} - ${to} trong tổng số ${totalRows} môn học`;
    }
    if (pagePrevBtn) {
      pagePrevBtn.disabled = state.currentPage <= 1 || totalRows <= 0;
    }
    if (pageNextBtn) {
      pageNextBtn.disabled = state.currentPage >= totalPages || totalRows <= 0;
    }
    if (!pageNumbersWrap) return;
    if (totalRows <= 0) {
      pageNumbersWrap.replaceChildren();
      return;
    }
    const frag = document.createDocumentFragment();
    const pages = buildVisiblePages(totalPages, state.currentPage);
    pages.forEach(function (entry) {
      if (entry === "...") {
        frag.appendChild(createEllipsis());
        return;
      }
      const page = Number(entry);
      frag.appendChild(createPageButton(page, page, page === state.currentPage));
    });
    pageNumbersWrap.replaceChildren(frag);
  }

  function renderKnowledgeBlocks(payload) {
    const blocks = Array.isArray(payload.knowledge_blocks) ? payload.knowledge_blocks : [];
    const fallbackBarColors = ["bg-emerald-500", "bg-primary", "bg-indigo-400"];
    const knownBarColors = ["bg-emerald-500", "bg-primary", "bg-indigo-400"];
    for (let i = 0; i < 3; i += 1) {
      const item = blocks[i] || {};
      if (knowledgeLabelEls[i]) {
        knowledgeLabelEls[i].textContent = item.label || "--";
      }
      if (knowledgeValueEls[i]) {
        knowledgeValueEls[i].textContent = `${Number(item.earned_credits || 0)}/${Number(item.total_credits || 0)} TC`;
      }
      if (knowledgeBarEls[i]) {
        const rawPercent = Number(item.percent);
        const computedPercent = Number(item.total_credits || 0) > 0
          ? (Number(item.earned_credits || 0) * 100) / Number(item.total_credits || 0)
          : 0;
        const percent = Math.max(0, Math.min(100, Number.isFinite(rawPercent) ? rawPercent : computedPercent));
        knowledgeBarEls[i].style.width = `${percent}%`;
        // Đồng bộ màu thanh theo backend, tránh mất màu khi render lại.
        knowledgeBarEls[i].classList.remove(...knownBarColors);
        knowledgeBarEls[i].classList.add(String(item.color_class || fallbackBarColors[i]));
      }
    }

    const knowledgeSummary = payload.knowledge_summary || {};
    if (knowledgeHintEl) {
      knowledgeHintEl.textContent = `Cần thêm ${Number(knowledgeSummary.remaining_credits || 0)} tín chỉ để tốt nghiệp`;
    }
  }

  function renderAll(payload) {
    const scrollBeforeRender = getScrollTop();
    state.payload = payload || {};
    const selected = (state.payload.filters && state.payload.filters.selected) || {};
    state.selectedYear = String(selected.academic_year || "");
    state.selectedSemester = Number(selected.semester || 0);
    state.currentPage = 1;
    persistFilters();

    requestAnimationFrame(function () {
      renderFilters(state.payload);
      renderSummary(state.payload);
      renderChart(state.payload);
      renderGpaTrend(state.payload);
      renderKnowledgeBlocks(state.payload);
      renderRows(state.payload);
      applyScrollTop(scrollBeforeRender);
      saveScrollPosition();
    });
  }

  async function loadDashboard() {
    if (!dashboardApi || state.busy) return;
    persistFilters();
    state.busy = true;
    try {
      const params = new URLSearchParams();
      if (state.selectedYear) params.set("academic_year", state.selectedYear);
      if (Number(state.selectedSemester) > 0) {
        params.set("semester", String(state.selectedSemester));
      } else if (Number(state.selectedSemester) === 0) {
        params.set("semester", "0");
      }

      const response = await fetch(`${dashboardApi}?${params.toString()}`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải dữ liệu kết quả học tập.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải dữ liệu kết quả học tập.");
    } finally {
      state.busy = false;
    }
  }

  if (yearBtn) {
    yearBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      toggleMenu(yearMenu, yearArrow);
    });
  }
  if (semesterBtn) {
    semesterBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      toggleMenu(semesterMenu, semesterArrow);
    });
  }

  if (pagePrevBtn) {
    pagePrevBtn.addEventListener("click", function () {
      if (state.currentPage <= 1) return;
      state.currentPage -= 1;
      renderRows(state.payload || {});
    });
  }

  if (pageNextBtn) {
    pageNextBtn.addEventListener("click", function () {
      const rows = Array.isArray((state.payload || {}).rows) ? state.payload.rows : [];
      const totalPages = Math.max(Math.ceil(rows.length / state.pageSize), 1);
      if (state.currentPage >= totalPages) return;
      state.currentPage += 1;
      renderRows(state.payload || {});
    });
  }

  if (gpaChartTypeBtn) {
    gpaChartTypeBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      toggleMenu(gpaChartTypeMenu, gpaChartTypeArrow);
    });
  }

  if (gpaChartTypeMenu) {
    const items = gpaChartTypeMenu.querySelectorAll("[data-gpa-chart-type]");
    items.forEach(function (item) {
      item.addEventListener("click", function () {
        state.gpaChartType = String(item.getAttribute("data-gpa-chart-type") || "") === "line" ? "line" : "bar";
        syncGpaChartTypeDropdown();
        closeMenus();
        persistFilters();
        if (state.payload) renderGpaTrend(state.payload);
      });
    });
  }

  if (gpaChartTypeMenu || gpaChartTypeBtn) {
    syncGpaChartTypeDropdown();
  }

  document.addEventListener("click", function (event) {
    if (yearBtn && yearBtn.contains(event.target)) return;
    if (semesterBtn && semesterBtn.contains(event.target)) return;
    if (gpaChartTypeBtn && gpaChartTypeBtn.contains(event.target)) return;
    if (gpaChartTypeMenu && gpaChartTypeMenu.contains(event.target)) return;
    closeMenus();
  });

  if (!gpaChartTypeBtn && !gpaChartTypeMenu) {
    // fallback for legacy select-based markup
    const gpaChartTypeSelect = document.getElementById("academicResultsGpaChartType");
    if (gpaChartTypeSelect) {
      gpaChartTypeSelect.addEventListener("change", function () {
        state.gpaChartType = gpaChartTypeSelect.value === "line" ? "line" : "bar";
        persistFilters();
        if (state.payload) renderGpaTrend(state.payload);
      });
    }
  }

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  if (scrollContainer) {
    let ticking = false;
    scrollContainer.addEventListener(
      "scroll",
      function () {
        if (ticking) return;
        ticking = true;
        window.requestAnimationFrame(function () {
          saveScrollPosition();
          ticking = false;
        });
      },
      { passive: true }
    );
  }

  document.addEventListener("submit", saveScrollPosition, true);
  document.addEventListener(
    "click",
    function (event) {
      const target = event.target;
      if (!target || !(target instanceof Element)) return;
      if (target.closest("a, button")) {
        saveScrollPosition();
      }
    },
    true
  );

  window.addEventListener("beforeunload", saveScrollPosition, { passive: true });
  window.addEventListener("pagehide", saveScrollPosition);

  restoreScrollPosition();

  const initialPayload = parseInitialPayload();
  const persisted = readPersistedFilters();
  if (persisted) {
    state.gpaChartType = persisted.gpa_chart_type === "line" ? "line" : "bar";
  }
  syncGpaChartTypeDropdown();

  if (persisted) {
    state.selectedYear = String(persisted.academic_year || "").trim();
    state.selectedSemester = Number(persisted.semester || 0) || 0;
    loadDashboard();
  } else if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }
});
