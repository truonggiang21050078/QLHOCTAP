document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.semesterScheduleDashboardApi || "";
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

  const yearBtn = document.getElementById("yearBtn");
  const yearText = document.getElementById("yearText");
  const yearArrow = document.getElementById("yearArrow");
  const yearMenu = document.getElementById("yearMenu");

  const semesterBtn = document.getElementById("semesterBtn");
  const semesterText = document.getElementById("semesterText");
  const semesterArrow = document.getElementById("semesterArrow");
  const semesterMenu = document.getElementById("semesterMenu");

  const tableBody = document.getElementById("semesterScheduleTableBody");

  const state = {
    payload: null,
    selectedYear: "",
    selectedSemester: 0,
    busy: false,
  };

  function parseInitialPayload() {
    const script = document.getElementById("semesterScheduleInitialPayload");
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
    const li = document.createElement("li");
    const isSelected = Boolean(opts.selected);
    li.className = isSelected
      ? "px-4 py-2 cursor-pointer bg-[#eaf3ff] text-primary font-semibold"
      : "px-4 py-2 hover:bg-gray-100 dark:hover:bg-[#2a3038] cursor-pointer";
    li.textContent = label;
    li.addEventListener("click", function () {
      closeMenus();
      onClick();
    });
    return li;
  }

  function formatClassCode(classCode) {
    const raw = String(classCode || "").trim();
    if (!raw) return "--";
    const parts = raw.split(".");
    if (parts.length >= 2 && /^\d{8}$/.test(parts[0])) {
      return parts.slice(1).join(".");
    }
    return raw;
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

  function renderRows(payload) {
    if (!tableBody) return;
    const rows = Array.isArray(payload.rows) ? payload.rows : [];
    const fragment = document.createDocumentFragment();

    if (!rows.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.className = "px-6 py-8 text-sm text-center text-[#617289]";
      td.textContent = "Không có dữ liệu lịch học cho bộ lọc hiện tại.";
      tr.appendChild(td);
      fragment.appendChild(tr);
      tableBody.replaceChildren(fragment);
      return;
    }

    rows.forEach(function (item) {
      const tr = document.createElement("tr");
      tr.className = "hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors";

      const codeTd = document.createElement("td");
      codeTd.className = "px-6 py-4 text-sm font-medium whitespace-nowrap";
      codeTd.textContent = item.subject_code || "--";

      const nameTd = document.createElement("td");
      nameTd.className = "px-6 py-4";
      const nameEl = document.createElement("p");
      nameEl.className = "text-sm font-bold text-slate-900 dark:text-white";
      nameEl.textContent = item.subject_name || "--";
      nameTd.appendChild(nameEl);

      const creditTd = document.createElement("td");
      creditTd.className = "px-6 py-4 text-sm";
      creditTd.textContent = String(item.credits || 0);

      const classTd = document.createElement("td");
      classTd.className = "px-6 py-4 text-sm";
      classTd.textContent = formatClassCode(item.class_code);

      const teacherTd = document.createElement("td");
      teacherTd.className = "px-6 py-4 text-sm font-medium text-primary whitespace-nowrap";
      teacherTd.textContent = item.instructor_name || "--";

      const roomTd = document.createElement("td");
      roomTd.className = "px-6 py-4 text-sm whitespace-nowrap";
      roomTd.textContent = item.room || "--";

      const scheduleTd = document.createElement("td");
      scheduleTd.className = "px-6 py-4";
      const slots = Array.isArray(item.schedule_slot_texts) ? item.schedule_slot_texts : [];
      if (!slots.length) {
        const single = document.createElement("div");
        single.className = "text-xs font-medium text-slate-600 dark:text-slate-400";
        single.textContent = toTimeLabel(item.schedule_text || "--");
        scheduleTd.appendChild(single);
      } else {
        const wrap = document.createElement("div");
        wrap.className = "space-y-1";
        slots.forEach(function (slotText) {
          const row = document.createElement("div");
          row.className = "flex items-center gap-2 whitespace-nowrap text-xs font-medium text-slate-600 dark:text-slate-400";
          const badge = document.createElement("span");
          badge.className = "px-1.5 py-0.5 bg-slate-100 dark:bg-slate-700 rounded";

          const match = String(slotText || "").match(/^(Thứ\s*[2-7]|Chủ nhật)\s*\((.*)\)$/i);
          if (match) {
            badge.textContent = match[1];
            const period = document.createElement("span");
            period.textContent = toTimeLabel(match[2] || "--");
            row.appendChild(badge);
            row.appendChild(period);
          } else {
            badge.textContent = String(slotText || "--");
            row.appendChild(badge);
          }
          wrap.appendChild(row);
        });
        scheduleTd.appendChild(wrap);
      }

      tr.appendChild(codeTd);
      tr.appendChild(nameTd);
      tr.appendChild(creditTd);
      tr.appendChild(classTd);
      tr.appendChild(teacherTd);
      tr.appendChild(roomTd);
      tr.appendChild(scheduleTd);
      fragment.appendChild(tr);
    });

    tableBody.replaceChildren(fragment);
  }

  function renderFilterMenus(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};
    const years = Array.isArray(filters.years) ? filters.years : [];
    const semesters = Array.isArray(filters.semesters) ? filters.semesters : [];

    if (yearText) {
      yearText.innerHTML = `Năm Học: <span class="text-primary">${selected.academic_year || "--"}</span>`;
    }
    if (semesterText) {
      const selectedSemester = Number(selected.semester || 0);
      if (selectedSemester > 0) {
        semesterText.innerHTML = `<span class="text-primary font-semibold">Học kỳ ${selectedSemester}</span>`;
      } else {
        semesterText.textContent = "Học kỳ --";
      }
    }

    if (yearMenu) {
      const yearFragment = document.createDocumentFragment();
      if (!years.length) {
        yearFragment.appendChild(createMenuItem("--", function () {}));
      } else {
        years.forEach(function (yearValue) {
          const normalizedYear = String(yearValue || "");
          yearFragment.appendChild(
            createMenuItem(normalizedYear, function () {
              state.selectedYear = normalizedYear;
              state.selectedSemester = 0;
              loadDashboard();
            }, { selected: normalizedYear === String(selected.academic_year || "") })
          );
        });
      }
      yearMenu.replaceChildren(yearFragment);
    }

    if (semesterMenu) {
      const semesterFragment = document.createDocumentFragment();
      if (!semesters.length) {
        semesterFragment.appendChild(createMenuItem("--", function () {}));
      } else {
        semesters.forEach(function (semesterValue) {
          const normalizedSemester = Number(semesterValue || 0);
          semesterFragment.appendChild(
            createMenuItem(`Học kỳ ${normalizedSemester}`, function () {
              state.selectedSemester = normalizedSemester;
              loadDashboard();
            }, { selected: normalizedSemester === Number(selected.semester || 0) })
          );
        });
      }
      semesterMenu.replaceChildren(semesterFragment);
    }
  }

  function renderAll(payload) {
    state.payload = payload || {};
    const selected = (state.payload.filters && state.payload.filters.selected) || {};
    state.selectedYear = String(selected.academic_year || "");
    state.selectedSemester = Number(selected.semester || 0);

    requestAnimationFrame(function () {
      renderFilterMenus(state.payload);
      renderRows(state.payload);
    });
  }

  async function loadDashboard() {
    if (!dashboardApi || state.busy) return;
    setBusy(true);
    try {
      const params = new URLSearchParams();
      if (state.selectedYear) params.set("academic_year", state.selectedYear);
      if (Number(state.selectedSemester) > 0) params.set("semester", String(state.selectedSemester));

      const response = await fetch(`${dashboardApi}?${params.toString()}`, {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải lịch học học kỳ.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải lịch học học kỳ.");
    } finally {
      setBusy(false);
    }
  }

  if (yearBtn) {
    yearBtn.addEventListener("pointerdown", function (event) {
      event.preventDefault();
      event.stopPropagation();
      toggleMenu(yearMenu, yearArrow);
    });
  }

  if (semesterBtn) {
    semesterBtn.addEventListener("pointerdown", function (event) {
      event.preventDefault();
      event.stopPropagation();
      toggleMenu(semesterMenu, semesterArrow);
    });
  }

  document.addEventListener("click", function (event) {
    if (yearBtn && yearBtn.contains(event.target)) return;
    if (semesterBtn && semesterBtn.contains(event.target)) return;
    closeMenus();
  });

  const initialPayload = parseInitialPayload();
  if (initialPayload) {
    renderAll(initialPayload);
  } else {
    loadDashboard();
  }
});
