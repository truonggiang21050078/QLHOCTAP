document.addEventListener("DOMContentLoaded", function () {
  const DEFAULT_CALENDAR_SLOT_HEIGHT = 40;
  const BACKEND_SLOT_HEIGHT = 80;
  const FILTER_STORAGE_KEY = "study-schedule.filters:" + String(window.location.pathname || "");
  const PERIOD_TIME_RANGES = [
    "07:00-07:45",
    "07:50-08:35",
    "08:55-09:40",
    "09:45-10:30",
    "10:35-11:20",
    "13:00-13:45",
    "13:50-14:35",
    "14:55-15:40",
    "15:45-16:30",
    "16:35-17:20",
  ];
  const body = document.body;
  const dashboardApi = body.dataset.studyScheduleDashboardApi || "";

  const prevWeekBtn = document.getElementById("studySchedulePrevWeekBtn");
  const nextWeekBtn = document.getElementById("studyScheduleNextWeekBtn");
  const weekLabel = document.getElementById("studyScheduleWeekLabel");
  const subjectCount = document.getElementById("studyScheduleSubjectCount");
  const creditCount = document.getElementById("studyScheduleCreditCount");
  const hintText = document.getElementById("studyScheduleHintText");

  const yearBtn = document.getElementById("yearBtn");
  const yearText = document.getElementById("yearText");
  const yearArrow = document.getElementById("yearArrow");
  const yearMenu = document.getElementById("yearMenu");

  const semesterBtn = document.getElementById("semesterBtn");
  const semesterText = document.getElementById("semesterText");
  const semesterArrow = document.getElementById("semesterArrow");
  const semesterMenu = document.getElementById("semesterMenu");

  const dayDateEls = {
    2: document.getElementById("studyScheduleDate2"),
    3: document.getElementById("studyScheduleDate3"),
    4: document.getElementById("studyScheduleDate4"),
    5: document.getElementById("studyScheduleDate5"),
    6: document.getElementById("studyScheduleDate6"),
    7: document.getElementById("studyScheduleDate7"),
    8: document.getElementById("studyScheduleDate8"),
  };

  const dayEventContainers = {
    2: document.getElementById("studyScheduleDay2Events"),
    3: document.getElementById("studyScheduleDay3Events"),
    4: document.getElementById("studyScheduleDay4Events"),
    5: document.getElementById("studyScheduleDay5Events"),
    6: document.getElementById("studyScheduleDay6Events"),
    7: document.getElementById("studyScheduleDay7Events"),
    8: document.getElementById("studyScheduleDay8Events"),
  };

  const state = {
    payload: null,
    selectedYear: "",
    selectedSemester: 0,
    weekOffset: 0,
    resetWeekByTermChange: false,
    busy: false,
    isWeekEditing: false,
    slotHeight: DEFAULT_CALENDAR_SLOT_HEIGHT,
  };

  function applySlotHeight() {
    document.documentElement.style.setProperty("--study-slot-height", `${state.slotHeight}px`);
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
      week_offset: Number(state.weekOffset || 0) || 0,
    };
    try {
      window.localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function parseInitialPayload() {
    const script = document.getElementById("studyScheduleInitialPayload");
    if (!script || !script.textContent) return null;
    try {
      return JSON.parse(script.textContent);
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

  function setBusy(isBusy) {
    state.busy = !!isBusy;
    if (prevWeekBtn) prevWeekBtn.disabled = state.busy;
    if (nextWeekBtn) nextWeekBtn.disabled = state.busy;
  }

  function closeMenus() {
    if (yearMenu) yearMenu.classList.add("hidden");
    if (semesterMenu) semesterMenu.classList.add("hidden");
    if (yearArrow) yearArrow.style.transform = "rotate(0deg)";
    if (semesterArrow) semesterArrow.style.transform = "rotate(0deg)";
  }

  function toggleMenu(menuEl, arrowEl) {
    if (!menuEl) return;
    const willOpen = menuEl.classList.contains("hidden");
    closeMenus();
    if (willOpen) {
      menuEl.classList.remove("hidden");
      if (arrowEl) arrowEl.style.transform = "rotate(180deg)";
    }
  }

  function createMenuItem(label, onClick, options) {
    const opts = options || {};
    const isSelected = Boolean(opts.selected);
    const isDisabled = Boolean(opts.disabled);
    const li = document.createElement("li");
    li.className = [
      "px-4 py-2.5 text-sm font-medium transition-colors",
      isSelected
        ? "bg-blue-50 text-primary"
        : "text-slate-700 hover:bg-slate-50 hover:text-slate-900",
      isDisabled ? "cursor-default opacity-60" : "cursor-pointer",
    ].join(" ");
    li.textContent = label;
    if (!isDisabled) {
      li.addEventListener("click", function () {
        closeMenus();
        onClick();
      });
    }
    return li;
  }

  function renderFilterMenus(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};
    const years = Array.isArray(filters.years) ? filters.years : [];
    const semesters = Array.isArray(filters.semesters) ? filters.semesters : [];

    const selectedYear = String(selected.academic_year || "").trim();
    const selectedSemester = Number(selected.semester || 0);

    if (yearText) {
      yearText.innerHTML = `Năm học: <span class="text-primary font-semibold">${selectedYear || "--"}</span>`;
    }
    if (semesterText) {
      semesterText.innerHTML = `<span class="text-primary font-semibold">${
        selectedSemester > 0 ? `Học kỳ ${selectedSemester}` : "--"
      }</span>`;
    }

    if (yearMenu) {
      const yearFragment = document.createDocumentFragment();
      if (!years.length) {
        yearFragment.appendChild(createMenuItem("--", function () {}, { disabled: true }));
      } else {
        years.forEach(function (yearValue) {
          const normalizedYear = String(yearValue || "");
          yearFragment.appendChild(
            createMenuItem(
              normalizedYear,
              function () {
                state.selectedYear = normalizedYear;
                state.selectedSemester = 0;
                state.resetWeekByTermChange = true;
                loadDashboard();
              },
              { selected: normalizedYear === selectedYear }
            )
          );
        });
      }
      yearMenu.replaceChildren(yearFragment);
    }

    if (semesterMenu) {
      const semesterFragment = document.createDocumentFragment();
      if (!semesters.length) {
        semesterFragment.appendChild(createMenuItem("--", function () {}, { disabled: true }));
      } else {
        semesters.forEach(function (semesterValue) {
          const normalizedSemester = Number(semesterValue || 0);
          semesterFragment.appendChild(
            createMenuItem(
              `Học kỳ ${normalizedSemester}`,
              function () {
                state.selectedSemester = normalizedSemester;
                state.resetWeekByTermChange = true;
                loadDashboard();
              },
              { selected: normalizedSemester === selectedSemester }
            )
          );
        });
      }
      semesterMenu.replaceChildren(semesterFragment);
    }
  }

  function renderWeek(payload) {
    const week = (payload && payload.week) || {};
    if (weekLabel && !state.isWeekEditing) weekLabel.textContent = week.label || "--";

    const dayDates = Array.isArray(week.day_dates) ? week.day_dates : [];
    dayDates.forEach(function (item) {
      const dayCode = Number(item.day_of_week || 0);
      const el = dayDateEls[dayCode];
      if (el) el.textContent = item.date_text || "";
    });
  }

  function getDisplayedWeekNumber() {
    const fromPayload = Number(state.payload && state.payload.week && state.payload.week.week_number);
    if (Number.isFinite(fromPayload) && fromPayload > 0) return fromPayload;
    const labelText = String((weekLabel && weekLabel.textContent) || "");
    const matched = labelText.match(/Tuần\s+(\d+)/i);
    if (matched) {
      const parsed = Number.parseInt(matched[1], 10);
      if (parsed > 0) return parsed;
    }
    return 1;
  }

  function getEditableWeekMax() {
    const fromPayload = Number(state.payload && state.payload.week && state.payload.week.max_week);
    if (Number.isFinite(fromPayload) && fromPayload >= 1) return Math.floor(fromPayload);
    return 60;
  }

  function stopWeekInlineEdit(options) {
    const opts = options || {};
    state.isWeekEditing = false;
    if (!weekLabel) return;
    if (opts.preserveText) return;
    const week = (state.payload && state.payload.week) || {};
    weekLabel.textContent = week.label || "--";
  }

  function beginWeekInlineEdit() {
    if (!weekLabel || state.busy || state.isWeekEditing) return;
    state.isWeekEditing = true;

    const currentWeek = getDisplayedWeekNumber();
    const input = document.createElement("input");
    input.type = "text";
    input.inputMode = "numeric";
    input.autocomplete = "off";
    input.maxLength = 2;
    input.value = String(currentWeek);
    input.className =
      "w-10 h-6 text-center text-sm font-semibold rounded border border-slate-300 dark:border-slate-600 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 focus:ring-2 focus:ring-primary/40";
    input.setAttribute("aria-label", "Nhập số tuần");

    weekLabel.innerHTML = "";
    weekLabel.append("Tuần ", input);
    input.focus();
    input.select();

    const sanitizeDigits = function () {
      input.value = String(input.value || "").replace(/\D+/g, "");
    };

    let handled = false;
    const cancelEdit = function () {
      if (handled) return;
      handled = true;
      stopWeekInlineEdit();
    };

    const confirmEdit = function () {
      if (handled) return;
      handled = true;
      sanitizeDigits();

      const raw = String(input.value || "").trim();
      if (!raw) {
        stopWeekInlineEdit();
        return;
      }

      const maxWeek = getEditableWeekMax();
      const targetWeek = Math.max(1, Math.min(maxWeek, Number.parseInt(raw, 10) || 1));
      const currentDisplayedWeek = getDisplayedWeekNumber();
      const referenceWeek = currentDisplayedWeek - Number(state.weekOffset || 0);
      state.weekOffset = targetWeek - referenceWeek;
      stopWeekInlineEdit({ preserveText: true });
      loadDashboard();
    };

    input.addEventListener("input", sanitizeDigits);
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        confirmEdit();
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        cancelEdit();
      }
    });
    input.addEventListener("blur", function () {
      cancelEdit();
    });
  }

  function buildEventCard(item) {
    const event = document.createElement("div");
    const rawTop = Number(item.top || 0);
    const rawHeight = Number(item.height || BACKEND_SLOT_HEIGHT);
    const topPx = (rawTop / BACKEND_SLOT_HEIGHT) * state.slotHeight;
    const heightPx = Math.max((rawHeight / BACKEND_SLOT_HEIGHT) * state.slotHeight - 4, state.slotHeight - 6);
    const duration = Math.max(Math.round(rawHeight / BACKEND_SLOT_HEIGHT), 1);

    event.className = [
      "study-schedule-event-card absolute left-1 right-1 border-l-4 rounded-r-md p-1.5 shadow-sm hover:shadow-md transition-shadow overflow-hidden",
      (item.color && item.color.bg) || "bg-blue-100 dark:bg-blue-900/30",
      (item.color && item.color.border) || "border-blue-500",
    ].join(" ");
    event.style.top = `${topPx}px`;
    event.style.height = `${heightPx}px`;
    event.dataset.duration = String(duration);

    const title = document.createElement("h4");
    title.className = ["text-[11px] font-bold leading-tight", (item.color && item.color.text) || "text-blue-900 dark:text-blue-100"].join(" ");
    title.textContent = item.subject_name || "--";

    const meta = document.createElement("div");
    meta.className = "flex flex-col gap-0.5 mt-0.5";

    const room = document.createElement("span");
    room.className = "text-[9px] flex items-center gap-1 text-slate-700 dark:text-slate-300";
    room.innerHTML = `<span class="material-symbols-outlined text-[12px]">location_on</span>${item.room || "--"}`;

    const teacher = document.createElement("span");
    teacher.className = "text-[9px] flex items-center gap-1 text-slate-700 dark:text-slate-300";
    teacher.innerHTML = `<span class="material-symbols-outlined text-[12px]">person</span>${item.instructor_name || "--"}`;

    const period = document.createElement("span");
    period.className = "text-[9px] font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-1";
    period.innerHTML = `<span class="material-symbols-outlined text-[12px]">schedule</span>${toTimeLabel(item.period_label)}`;

    meta.appendChild(room);
    meta.appendChild(teacher);
    meta.appendChild(period);
    event.appendChild(title);
    event.appendChild(meta);
    return event;
  }

  function toTimeLabel(periodLabel) {
    const raw = String(periodLabel || "").trim();
    if (!raw) return "--";
    const match = raw.match(/Tiết\s+(\d+)(?:\s*-\s*(\d+))?/i);
    if (!match) return raw;

    let startPeriod = Number.parseInt(match[1], 10) || 0;
    let endPeriod = Number.parseInt(match[2] || match[1], 10) || startPeriod;
    if (startPeriod <= 0 || endPeriod <= 0) return raw;
    if (endPeriod < startPeriod) {
      const swap = startPeriod;
      startPeriod = endPeriod;
      endPeriod = swap;
    }

    const startRange = PERIOD_TIME_RANGES[startPeriod - 1] || "";
    const endRange = PERIOD_TIME_RANGES[endPeriod - 1] || "";
    const startTime = startRange.split("-")[0] || "";
    const endTime = endRange.split("-")[1] || "";
    if (!startTime || !endTime) return raw;
    return `${startTime}-${endTime}`;
  }

  function renderEvents(payload) {
    Object.keys(dayEventContainers).forEach(function (dayKey) {
      const container = dayEventContainers[dayKey];
      if (container) container.replaceChildren();
    });

    const events = Array.isArray(payload.weekly_events) ? payload.weekly_events : [];
    events.forEach(function (item) {
      const dayCode = Number(item.day_of_week || 0);
      const container = dayEventContainers[dayCode];
      if (!container) return;
      container.appendChild(buildEventCard(item));
    });

    window.requestAnimationFrame(adjustSlotHeightByContent);
  }

  function adjustSlotHeightByContent() {
    const cards = Array.from(document.querySelectorAll(".study-schedule-event-card"));
    if (!cards.length) {
      if (state.slotHeight !== DEFAULT_CALENDAR_SLOT_HEIGHT) {
        state.slotHeight = DEFAULT_CALENDAR_SLOT_HEIGHT;
        applySlotHeight();
        renderEvents(state.payload || {});
      }
      return;
    }

    let requiredSlotHeight = DEFAULT_CALENDAR_SLOT_HEIGHT;
    cards.forEach(function (card) {
      const duration = Math.max(Number.parseInt(card.dataset.duration || "1", 10) || 1, 1);
      const contentHeight = Math.ceil(card.scrollHeight + 6);
      const perSlot = Math.ceil(contentHeight / duration);
      if (perSlot > requiredSlotHeight) requiredSlotHeight = perSlot;
    });

    requiredSlotHeight = Math.max(DEFAULT_CALENDAR_SLOT_HEIGHT, Math.min(requiredSlotHeight, 120));
    if (Math.abs(requiredSlotHeight - state.slotHeight) > 1) {
      state.slotHeight = requiredSlotHeight;
      applySlotHeight();
      renderEvents(state.payload || {});
    }
  }

  function renderSummary(payload) {
    const summary = (payload && payload.summary) || {};
    const publication = (payload && payload.publication) || {};
    if (subjectCount) subjectCount.textContent = String(summary.subject_count || 0);
    if (creditCount) creditCount.textContent = String(summary.credit_count || 0);

    const rows = Array.isArray(payload.rows) ? payload.rows : [];
    if (hintText) {
      if (!publication.is_published) {
        hintText.textContent = "Chưa có lịch học. Nhà trường chưa cập nhật thời khóa biểu cho học kỳ đã chọn.";
      } else {
        hintText.textContent = rows.length
          ? "Lịch học đã đồng bộ từ các môn đã đăng ký trong học kỳ đã chọn."
          : "Chưa có lịch học trong học kỳ đã chọn.";
      }
    }
  }

  function renderAll(payload) {
    state.payload = payload || {};
    const selected = (state.payload.filters && state.payload.filters.selected) || {};
    state.selectedYear = String(selected.academic_year || "");
    state.selectedSemester = Number(selected.semester || 0);
    state.weekOffset = Number((state.payload.week && state.payload.week.offset) || state.weekOffset || 0);

    requestAnimationFrame(function () {
      applySlotHeight();
      renderFilterMenus(state.payload);
      renderWeek(state.payload);
      renderEvents(state.payload);
      renderSummary(state.payload);
    });
    persistFilters();
  }

  async function loadDashboard() {
    if (!dashboardApi || state.busy) return;
    persistFilters();
    setBusy(true);
    try {
      const params = new URLSearchParams();
      if (state.selectedYear) params.set("academic_year", state.selectedYear);
      if (Number(state.selectedSemester) > 0) params.set("semester", String(state.selectedSemester));
      if (!state.resetWeekByTermChange) {
        params.set("week_offset", String(state.weekOffset || 0));
      }

      const response = await fetch(`${dashboardApi}?${params.toString()}`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải lịch học.");
      renderAll(data);
      state.resetWeekByTermChange = false;
    } catch (error) {
      window.alert(error.message || "Không thể tải lịch học.");
    } finally {
      state.resetWeekByTermChange = false;
      setBusy(false);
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

  document.addEventListener("click", function (event) {
    if (!yearMenu || !semesterMenu) return;
    if (yearBtn && yearBtn.contains(event.target)) return;
    if (semesterBtn && semesterBtn.contains(event.target)) return;
    closeMenus();
  });

  if (prevWeekBtn) {
    prevWeekBtn.addEventListener("click", function () {
      if (getDisplayedWeekNumber() <= 1) return;
      state.weekOffset -= 1;
      loadDashboard();
    });
  }
  if (nextWeekBtn) {
    nextWeekBtn.addEventListener("click", function () {
      state.weekOffset += 1;
      loadDashboard();
    });
  }

  if (weekLabel) {
    weekLabel.classList.add("cursor-text");
    weekLabel.title = "Bấm để nhập nhanh số tuần";
    weekLabel.addEventListener("click", function () {
      beginWeekInlineEdit();
    });
  }

  const initialPayload = parseInitialPayload();
  const persisted = readPersistedFilters();
  if (persisted) {
    state.selectedYear = String(persisted.academic_year || "").trim();
    state.selectedSemester = Number(persisted.semester || 0) || 0;
    state.weekOffset = Number(persisted.week_offset || 0) || 0;
    loadDashboard();
  } else if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }
});
