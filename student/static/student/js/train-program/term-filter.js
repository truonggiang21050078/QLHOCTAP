document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const endpoint = body.dataset.termFilterDashboardApi || "";
  const pageStorageKey = "student-train-program-term-filter-v1";

  const el = {
    studentName: document.getElementById("trainProgramStudentName"),
    studentCode: document.getElementById("trainProgramStudentCode"),
    metaLabel: document.getElementById("trainProgramMetaLabel"),
    completedCredits: document.getElementById("trainProgramCompletedCredits"),
    requiredCredits: document.getElementById("trainProgramRequiredCredits"),
    progressBar: document.getElementById("trainProgramProgressBar"),
    progressText: document.getElementById("trainProgramProgressText"),
    remainingText: document.getElementById("trainProgramRemainingText"),
    sectionsWrap: document.getElementById("trainProgramSections"),
    footerHeadline: document.getElementById("footerRemainingHeadline"),
    footerDescription: document.getElementById("footerRemainingDescription"),
    filterBtn: document.getElementById("filterBtn"),
    filterDropdown: document.getElementById("filterDropdown"),
    filterArrow: document.getElementById("filterArrow"),
    academicYearSelect: document.getElementById("termAcademicYearSelect"),
    semesterSelect: document.getElementById("termSemesterSelect"),
    academicYearTrigger: document.getElementById("termAcademicYearTrigger"),
    semesterTrigger: document.getElementById("termSemesterTrigger"),
    academicYearText: document.getElementById("termAcademicYearText"),
    semesterText: document.getElementById("termSemesterText"),
    academicYearMenu: document.getElementById("termAcademicYearMenu"),
    semesterMenu: document.getElementById("termSemesterMenu"),
    sectionSubtitleDaiCuong: document.getElementById("sectionSubtitleDaiCuong"),
    sectionSubtitleCoSoNganh: document.getElementById("sectionSubtitleCoSoNganh"),
    sectionSubtitleChuyenNganh: document.getElementById("sectionSubtitleChuyenNganh"),
    sectionBadgeDaiCuong: document.getElementById("sectionBadgeDaiCuong"),
    sectionBadgeCoSoNganh: document.getElementById("sectionBadgeCoSoNganh"),
    sectionBadgeChuyenNganh: document.getElementById("sectionBadgeChuyenNganh"),
    sectionCoursesDaiCuong: document.getElementById("sectionCoursesDaiCuong"),
    sectionCoursesCoSoNganh: document.getElementById("sectionCoursesCoSoNganh"),
    sectionCoursesChuyenNganh: document.getElementById("sectionCoursesChuyenNganh"),
    sectionToggleDaiCuong: document.getElementById("sectionToggleDaiCuong"),
    sectionToggleCoSoNganh: document.getElementById("sectionToggleCoSoNganh"),
    sectionToggleChuyenNganh: document.getElementById("sectionToggleChuyenNganh"),
    sectionToggleIconDaiCuong: document.getElementById("sectionToggleIconDaiCuong"),
    sectionToggleIconCoSoNganh: document.getElementById("sectionToggleIconCoSoNganh"),
    sectionToggleIconChuyenNganh: document.getElementById("sectionToggleIconChuyenNganh"),
  };

  const state = {
    requestId: 0,
    controller: null,
    hydrated: false,
    selectedAcademicYear: "",
    selectedSemester: "",
    collapsedSections: {
      dai_cuong: false,
      co_so_nganh: false,
      chuyen_nganh: false,
    },
    openTermMenu: "",
  };

  function readPersistedState() {
    try {
      const raw = window.sessionStorage.getItem(pageStorageKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_error) {
      return null;
    }
  }

  function persistState() {
    try {
      window.sessionStorage.setItem(
        pageStorageKey,
        JSON.stringify({
          selectedAcademicYear: String(state.selectedAcademicYear || ""),
          selectedSemester: String(state.selectedSemester || ""),
        }),
      );
    } catch (_error) {}
  }

  function applySectionCollapseState() {
    if (el.sectionCoursesDaiCuong) {
      el.sectionCoursesDaiCuong.classList.toggle("hidden", Boolean(state.collapsedSections.dai_cuong));
    }
    if (el.sectionCoursesCoSoNganh) {
      el.sectionCoursesCoSoNganh.classList.toggle("hidden", Boolean(state.collapsedSections.co_so_nganh));
    }
    if (el.sectionCoursesChuyenNganh) {
      el.sectionCoursesChuyenNganh.classList.toggle("hidden", Boolean(state.collapsedSections.chuyen_nganh));
    }
    if (el.sectionToggleIconDaiCuong) {
      el.sectionToggleIconDaiCuong.classList.toggle("rotate-180", !state.collapsedSections.dai_cuong);
    }
    if (el.sectionToggleIconCoSoNganh) {
      el.sectionToggleIconCoSoNganh.classList.toggle("rotate-180", !state.collapsedSections.co_so_nganh);
    }
    if (el.sectionToggleIconChuyenNganh) {
      el.sectionToggleIconChuyenNganh.classList.toggle("rotate-180", !state.collapsedSections.chuyen_nganh);
    }
  }

  function releaseHydration() {
    if (state.hydrated) return;
    state.hydrated = true;
    document.documentElement.classList.remove("credits-hydrating");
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
    return text.replace(/[â€“â€”]/g, "-").replace(/\s*-\s*/g, " - ");
  }

  function setBusy(isBusy) {
    if (el.sectionsWrap) {
      el.sectionsWrap.dataset.busy = isBusy ? "true" : "false";
    }
    if (el.academicYearSelect) el.academicYearSelect.disabled = Boolean(isBusy);
    if (el.semesterSelect) el.semesterSelect.disabled = Boolean(isBusy);
    if (el.academicYearTrigger) el.academicYearTrigger.disabled = Boolean(isBusy);
    if (el.semesterTrigger) el.semesterTrigger.disabled = Boolean(isBusy);
  }

  function buildDashboardUrl() {
    const url = new URL(endpoint, window.location.origin);
    if (state.selectedAcademicYear) {
      url.searchParams.set("academic_year", state.selectedAcademicYear);
    }
    if (state.selectedSemester) {
      url.searchParams.set("semester", state.selectedSemester);
    }
    return url.toString();
  }

  function renderProfile(payload) {
    const profile = (payload && payload.profile) || {};
    if (el.studentName) el.studentName.textContent = String(profile.full_name || "Sinh viên");
    if (el.studentCode) el.studentCode.textContent = "MSSV: " + String(profile.student_code || "--");
  }

  function renderMeta(payload) {
    const program = (payload && payload.program) || {};
    if (!el.metaLabel) return;
    const academicYear = formatAcademicYear(program.academic_year || "");
    el.metaLabel.textContent =
      "Chuyên ngành: " +
      String(program.major || "--") +
      " | Lớp/khóa: " +
      String(program.cohort || "--") +
      " • Niên khóa: " +
      academicYear;
  }

  function renderProgress(payload) {
    const progress = (payload && payload.progress) || {};
    const completed = Number(progress.completed_credits || 0);
    const required = Number(progress.required_credits || 0);
    const percent = Math.max(0, Math.min(Number(progress.percent || 0), 100));
    const remaining = Number(progress.remaining_credits || 0);

    if (el.completedCredits) el.completedCredits.textContent = String(completed);
    if (el.requiredCredits) el.requiredCredits.textContent = String(required);
    if (el.progressBar) el.progressBar.style.width = percent.toFixed(1) + "%";
    if (el.progressText) el.progressText.textContent = "Tiến độ: " + percent.toFixed(1) + "%";
    if (el.remainingText) el.remainingText.textContent = "Còn lại " + remaining + " tín chỉ";
    if (el.footerHeadline) {
      el.footerHeadline.textContent = "Bạn còn " + remaining + " tín chỉ để hoàn thành chương trình";
    }
    if (el.footerDescription) {
      el.footerDescription.textContent = remaining <= 0
        ? "Bạn đã hoàn thành đủ số tín chỉ theo khung chương trình. Tiếp tục theo dõi điều kiện tốt nghiệp để hoàn tất hồ sơ đúng hạn."
        : "Hãy kiểm tra các môn học bắt buộc còn thiếu và xây dựng kế hoạch học kỳ tiếp theo để đảm bảo tiến độ tốt nghiệp đúng hạn.";
    }
  }

  function statusView(status) {
    if (status === "completed") {
      return {
        wrapperExtra: "",
        iconWrap: "bg-green-100 dark:bg-green-900/30 text-green-600",
        icon: "check_circle",
        badge: "bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400",
      };
    }
    if (status === "studying") {
      return {
        wrapperExtra: "",
        iconWrap: "bg-primary/10 text-primary",
        icon: "pending",
        badge: "bg-primary/10 text-primary",
      };
    }
    if (status === "debt") {
      return {
        wrapperExtra: "",
        iconWrap: "bg-red-100 dark:bg-red-900/30 text-red-600",
        icon: "report",
        badge: "bg-red-100 dark:bg-red-900/30 text-red-700 dark:text-red-400",
      };
    }
    return {
      wrapperExtra: "opacity-60",
      iconWrap: "bg-gray-100 dark:bg-[#2d3748] text-gray-400",
      icon: "lock",
      badge: "bg-gray-100 dark:bg-[#2d3748] text-gray-500",
    };
  }

  function courseItemHtml(course, sectionKey) {
    const view = statusView(course.status);
    return (
      '<div class="course-item flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 p-4 bg-white dark:bg-[#1a202c] rounded-xl border border-[#f0f2f4] dark:border-[#2d3748] hover:shadow-md transition-shadow ' +
      view.wrapperExtra +
      '" data-status="' +
      escapeHtml(course.status) +
      '" data-credits="' +
      escapeHtml(course.credits) +
      '" data-group="' +
      escapeHtml(sectionKey) +
      '">' +
      '<div class="flex items-center gap-4">' +
      '<div class="size-10 flex items-center justify-center rounded-lg ' +
      view.iconWrap +
      '">' +
      '<span class="material-symbols-outlined">' +
      view.icon +
      "</span></div>" +
      '<div class="flex flex-col">' +
      '<p class="text-xs font-bold text-primary uppercase">' +
      escapeHtml(course.subject_code) +
      "</p>" +
      '<p class="text-sm font-bold">' +
      escapeHtml(course.subject_name) +
      "</p>" +
      "</div></div>" +
      '<div class="flex items-center justify-between sm:justify-end gap-4 sm:gap-8 w-full sm:w-auto">' +
      '<div class="flex flex-col items-end">' +
      '<p class="text-xs text-[#617289]">Số tín chỉ</p>' +
      '<p class="text-sm font-bold">' +
      escapeHtml(course.credits) +
      "</p>" +
      "</div>" +
      '<div class="sm:w-32 text-right">' +
      '<span class="inline-flex items-center px-2.5 py-1 rounded-md text-xs font-bold ' +
      view.badge +
      '">' +
      escapeHtml(course.status_label) +
      "</span>" +
      "</div></div></div>"
    );
  }

  function buildTermLabel() {
    if (state.selectedAcademicYear && state.selectedSemester) {
      return "Năm học " + formatAcademicYear(state.selectedAcademicYear) + " • Học kỳ " + state.selectedSemester;
    }
    if (state.selectedAcademicYear) {
      return "Năm học " + formatAcademicYear(state.selectedAcademicYear);
    }
    if (state.selectedSemester) {
      return "Học kỳ " + state.selectedSemester;
    }
    return "Hiển thị tất cả môn học";
  }

  function renderSectionBlock(section, subtitleEl, badgeEl, coursesEl) {
    if (!section || !subtitleEl || !badgeEl || !coursesEl) return;
    badgeEl.textContent = String(section.completed_credits || 0) + "/" + String(section.total_credits || 0) + " TC";
    subtitleEl.textContent = buildTermLabel();
    const courses = Array.isArray(section.courses) ? section.courses : [];
    if (!courses.length) {
      coursesEl.innerHTML = '<div class="train-program-empty">Chưa có môn học trong nhóm này.</div>';
      return;
    }
    coursesEl.innerHTML = courses.map(function (course) {
      return courseItemHtml(course, section.key || "");
    }).join("");
  }

  function renderSections(payload) {
    const sections = Array.isArray(payload && payload.sections) ? payload.sections : [];
    const mapByKey = {};
    sections.forEach(function (item) {
      mapByKey[String(item.key || "")] = item;
    });
    renderSectionBlock(
      mapByKey.dai_cuong || { key: "dai_cuong", completed_credits: 0, total_credits: 0, courses: [] },
      el.sectionSubtitleDaiCuong,
      el.sectionBadgeDaiCuong,
      el.sectionCoursesDaiCuong,
    );
    renderSectionBlock(
      mapByKey.co_so_nganh || { key: "co_so_nganh", completed_credits: 0, total_credits: 0, courses: [] },
      el.sectionSubtitleCoSoNganh,
      el.sectionBadgeCoSoNganh,
      el.sectionCoursesCoSoNganh,
    );
    renderSectionBlock(
      mapByKey.chuyen_nganh || { key: "chuyen_nganh", completed_credits: 0, total_credits: 0, courses: [] },
      el.sectionSubtitleChuyenNganh,
      el.sectionBadgeChuyenNganh,
      el.sectionCoursesChuyenNganh,
    );
  }

  function syncSelectOptions(select, items, placeholder, formatter, includePlaceholder) {
    if (!select) return;
    const normalizedItems = Array.isArray(items) ? items : [];
    const currentValue = String(select.value || "");
    const optionItems = normalizedItems.map(function (item) {
      const rawValue = String(item || "").trim();
      return '<option value="' + escapeHtml(rawValue) + '">' + escapeHtml(formatter(rawValue)) + "</option>";
    });
    if (includePlaceholder !== false) {
      optionItems.unshift('<option value="">' + escapeHtml(placeholder) + "</option>");
    }
    select.innerHTML = optionItems.join("");
    if (normalizedItems.some(function (item) { return String(item || "").trim() === currentValue; })) {
      select.value = currentValue;
    }
  }

  function closeAllTermMenus() {
    state.openTermMenu = "";
    const wraps = document.querySelectorAll(".term-filter-select-wrap");
    wraps.forEach(function (wrap) {
      wrap.classList.remove("is-open");
    });
    if (el.academicYearMenu) el.academicYearMenu.classList.add("hidden");
    if (el.semesterMenu) el.semesterMenu.classList.add("hidden");
  }

  function toggleTermMenu(menuKey) {
    const nextKey = state.openTermMenu === menuKey ? "" : menuKey;
    closeAllTermMenus();
    if (!nextKey) return;

    if (nextKey === "academic_year" && el.academicYearMenu && el.academicYearTrigger) {
      state.openTermMenu = nextKey;
      el.academicYearMenu.classList.remove("hidden");
      const wrap = el.academicYearTrigger.closest(".term-filter-select-wrap");
      if (wrap) wrap.classList.add("is-open");
    }

    if (nextKey === "semester" && el.semesterMenu && el.semesterTrigger) {
      state.openTermMenu = nextKey;
      el.semesterMenu.classList.remove("hidden");
      const wrap = el.semesterTrigger.closest(".term-filter-select-wrap");
      if (wrap) wrap.classList.add("is-open");
    }
  }

  function renderCustomTermMenu(select, menuEl, triggerTextEl, triggerEl, emptyLabel) {
    if (!select || !menuEl || !triggerTextEl || !triggerEl) return;
    const options = Array.from(select.options || []);
    const selectedValue = String(select.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    }) || options[0] || null;

    const selectedText = String(
      (selectedOption && selectedOption.textContent) || emptyLabel || ""
    ).trim();
    triggerTextEl.textContent = selectedText || emptyLabel;
    triggerEl.classList.toggle("is-selected", Boolean(selectedText));

    const menuHtml = options.map(function (option) {
      const value = String(option.value || "");
      const label = String(option.textContent || "").trim();
      const selected = value === selectedValue;
      return (
        '<button type="button" class="term-filter-dropdown-item' +
        (selected ? " is-selected" : "") +
        '" data-value="' +
        escapeHtml(value) +
        '">' +
        escapeHtml(label) +
        "</button>"
      );
    }).join("");

    menuEl.innerHTML = menuHtml;
    menuEl.querySelectorAll(".term-filter-dropdown-item").forEach(function (button) {
      button.addEventListener("click", function () {
        const nextValue = String(button.dataset.value || "");
        if (String(select.value || "") !== nextValue) {
          select.value = nextValue;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        }
        closeAllTermMenus();
      });
    });
  }

  function renderCustomTermDropdowns() {
    renderCustomTermMenu(
      el.academicYearSelect,
      el.academicYearMenu,
      el.academicYearText,
      el.academicYearTrigger,
      "Tất cả năm học",
    );
    renderCustomTermMenu(
      el.semesterSelect,
      el.semesterMenu,
      el.semesterText,
      el.semesterTrigger,
      "Tất cả học kỳ",
    );
  }

  function renderTermFilters(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};
    const semesters = Array.isArray(filters.semesters) ? filters.semesters : [];
    state.selectedAcademicYear = String(selected.academic_year || state.selectedAcademicYear || "");
    state.selectedSemester = String(selected.semester || state.selectedSemester || "");

    syncSelectOptions(el.academicYearSelect, filters.academic_years || [], "Tất cả năm học", function (value) {
      return formatAcademicYear(value);
    });
    syncSelectOptions(el.semesterSelect, filters.semesters || [], "Tất cả học kỳ", function (value) {
      return "Học kỳ " + value;
    });

    if (el.academicYearSelect) el.academicYearSelect.value = state.selectedAcademicYear;
    if (el.semesterSelect) el.semesterSelect.value = state.selectedSemester;
    renderCustomTermDropdowns();
  }

  function renderPayload(payload) {
    renderProfile(payload);
    renderMeta(payload);
    renderTermFilters(payload);
    renderProgress(payload);
    renderSections(payload);
    applySectionCollapseState();
    persistState();
  }

  function renderFetchError() {
    if (el.sectionCoursesDaiCuong) {
      el.sectionCoursesDaiCuong.innerHTML = '<div class="train-program-empty">Không thể tải dữ liệu chương trình đào tạo lúc này.</div>';
    }
    if (el.sectionCoursesCoSoNganh) {
      el.sectionCoursesCoSoNganh.innerHTML = '<div class="train-program-empty">Vui lòng thử lại sau.</div>';
    }
    if (el.sectionCoursesChuyenNganh) {
      el.sectionCoursesChuyenNganh.innerHTML = '<div class="train-program-empty">Vui lòng thử lại sau.</div>';
    }
  }

  async function fetchDashboard() {
    if (!endpoint) {
      releaseHydration();
      return;
    }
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
        renderFetchError();
      }
    } finally {
      if (requestId === state.requestId) {
        setBusy(false);
        releaseHydration();
      }
    }
  }

  function initFilterDropdown() {
    if (!el.filterDropdown || !el.filterBtn || !el.filterArrow) return;
    el.filterBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      el.filterDropdown.classList.toggle("hidden");
      el.filterArrow.classList.toggle("rotate-180");
    });
    document.addEventListener("click", function (event) {
      if (!el.filterDropdown.contains(event.target) && !el.filterBtn.contains(event.target)) {
        el.filterDropdown.classList.add("hidden");
        el.filterArrow.classList.remove("rotate-180");
      }
    });
  }

  function initTermSelectors() {
    if (el.academicYearTrigger) {
      el.academicYearTrigger.addEventListener("click", function (event) {
        event.stopPropagation();
        toggleTermMenu("academic_year");
      });
    }
    if (el.semesterTrigger) {
      el.semesterTrigger.addEventListener("click", function (event) {
        event.stopPropagation();
        toggleTermMenu("semester");
      });
    }
    document.addEventListener("click", function (event) {
      const target = event.target;
      const inWrap = target && typeof target.closest === "function"
        ? target.closest(".term-filter-select-wrap")
        : null;
      if (!inWrap) closeAllTermMenus();
    });

    if (el.academicYearSelect) {
      el.academicYearSelect.addEventListener("change", function () {
        state.selectedAcademicYear = String(el.academicYearSelect.value || "");
        renderCustomTermDropdowns();
        persistState();
        fetchDashboard();
      });
    }
    if (el.semesterSelect) {
      el.semesterSelect.addEventListener("change", function () {
        state.selectedSemester = String(el.semesterSelect.value || "");
        renderCustomTermDropdowns();
        persistState();
        fetchDashboard();
      });
    }
  }

  function initSectionToggles() {
    if (el.sectionToggleDaiCuong) {
      el.sectionToggleDaiCuong.addEventListener("click", function () {
        state.collapsedSections.dai_cuong = !state.collapsedSections.dai_cuong;
        applySectionCollapseState();
      });
    }
    if (el.sectionToggleCoSoNganh) {
      el.sectionToggleCoSoNganh.addEventListener("click", function () {
        state.collapsedSections.co_so_nganh = !state.collapsedSections.co_so_nganh;
        applySectionCollapseState();
      });
    }
    if (el.sectionToggleChuyenNganh) {
      el.sectionToggleChuyenNganh.addEventListener("click", function () {
        state.collapsedSections.chuyen_nganh = !state.collapsedSections.chuyen_nganh;
        applySectionCollapseState();
      });
    }
    applySectionCollapseState();
  }

  initFilterDropdown();
  initTermSelectors();
  initSectionToggles();

  const persistedState = readPersistedState();
  if (persistedState) {
    state.selectedAcademicYear = String(persistedState.selectedAcademicYear || "");
    state.selectedSemester = String(persistedState.selectedSemester || "");
  }
  fetchDashboard();
});

