document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const FILTER_STORAGE_KEY = "open-course-management.filters:" + String(window.location.pathname || "");
  const DRAFT_STORAGE_KEY = "open-course-management.draft:" + String(window.location.pathname || "");
  const CREDIT_LIMIT_UI_STORAGE_KEY = "open-course-management.credit-limit-ui:" + String(window.location.pathname || "");
  const SHOULD_RESTORE_REPOSITORY_STATE = true;

  const endpoints = {
    dashboard: body.dataset.openCourseDashboardApi || "",
    academicYears: body.dataset.openCourseAcademicYearsApi || "",
    registrationLimit: body.dataset.openCourseRegistrationLimitApi || "",
    sections: body.dataset.openCourseSectionsApi || "",
    wishlistReview: body.dataset.openCourseWishlistReviewApi || "",
    sectionDetailBase: body.dataset.openCourseSectionDetailBase || "",
  };

  const el = {
    pageHeader: document.getElementById("openCoursePageHeader"),
    mainScrollArea: document.getElementById("mainScrollArea"),
    repositorySearch: document.getElementById("openCourseRepositorySearchInput"),
    repositoryMajor: document.getElementById("openCourseRepositoryMajorFilter"),
    repositoryCredits: document.getElementById("openCourseRepositoryCreditsFilter"),
    repositoryMajorDropdown: document.getElementById("openCourseRepositoryMajorDropdown"),
    repositoryMajorTrigger: document.getElementById("openCourseRepositoryMajorTrigger"),
    repositoryMajorTriggerLabel: document.getElementById("openCourseRepositoryMajorTriggerLabel"),
    repositoryMajorMenu: document.getElementById("openCourseRepositoryMajorMenu"),
    repositoryCreditsDropdown: document.getElementById("openCourseRepositoryCreditsDropdown"),
    repositoryCreditsTrigger: document.getElementById("openCourseRepositoryCreditsTrigger"),
    repositoryCreditsTriggerLabel: document.getElementById("openCourseRepositoryCreditsTriggerLabel"),
    repositoryCreditsMenu: document.getElementById("openCourseRepositoryCreditsMenu"),
    repositoryList: document.getElementById("openCourseRepositoryList"),
    academicYear: document.getElementById("openCourseAcademicYearFilter"),
    academicYearDropdown: document.getElementById("openCourseAcademicYearDropdown"),
    academicYearTrigger: document.getElementById("openCourseAcademicYearTrigger"),
    academicYearTriggerLabel: document.getElementById("openCourseAcademicYearTriggerLabel"),
    academicYearMenu: document.getElementById("openCourseAcademicYearMenu"),
    addAcademicYearBtn: document.getElementById("openCourseAddAcademicYearBtn"),
    semester: document.getElementById("openCourseSemesterFilter"),
    semesterDropdown: document.getElementById("openCourseSemesterDropdown"),
    semesterTrigger: document.getElementById("openCourseSemesterTrigger"),
    semesterTriggerLabel: document.getElementById("openCourseSemesterTriggerLabel"),
    semesterMenu: document.getElementById("openCourseSemesterMenu"),
    cohort: document.getElementById("openCourseClassCohortFilter"),
    cohortDropdown: document.getElementById("openCourseCohortDropdown"),
    cohortTrigger: document.getElementById("openCourseCohortTrigger"),
    cohortTriggerLabel: document.getElementById("openCourseCohortTriggerLabel"),
    cohortMenu: document.getElementById("openCourseCohortMenu"),
    minCreditsInput: document.getElementById("openCourseMinCreditsInput"),
    maxCreditsInput: document.getElementById("openCourseMaxCreditsInput"),
    saveMaxCreditsBtn: document.getElementById("openCourseSaveMaxCreditsBtn"),
    registrationStatusBadge: document.getElementById("openCourseRegistrationStatusBadge"),
    closeRegistrationBtn: document.getElementById("openCourseCloseRegistrationBtn"),
    tableBody: document.getElementById("openCourseTableBody"),
    rangeLabel: document.getElementById("openCourseRangeLabel"),
    totalLabel: document.getElementById("openCourseTotalLabel"),
    pageButtons: document.getElementById("openCoursePageButtons"),
    prevPageButton: document.getElementById("openCoursePrevPageButton"),
    nextPageButton: document.getElementById("openCourseNextPageButton"),
    totalSubjects: document.getElementById("openCourseTotalSubjectsStat"),
    totalEnrolled: document.getElementById("openCourseTotalEnrolledStat"),
    totalClasses: document.getElementById("openCourseTotalClassesStat"),
    totalCapacity: document.getElementById("openCourseTotalCapacityStat"),
    overlay: document.getElementById("openCourseDrawerOverlay"),
    drawer: document.getElementById("openCourseDrawer"),
    closeDrawerBtn: document.getElementById("closeOpenCourseDrawer"),
    cancelDrawerBtn: document.getElementById("cancelOpenCourseDrawer"),
    confirmOpenBtn: document.getElementById("confirmOpenCourseButton"),
    drawerCourseName: document.getElementById("drawerCourseName"),
    groupCountInput: document.getElementById("openCourseGroupCountInput"),
    groupDetails: document.getElementById("openCourseGroupDetails"),
    mainContent: document.getElementById("mainContent"),
    academicYearModal: document.getElementById("openCourseAcademicYearModal"),
    closeAcademicYearModalBtn: document.getElementById("closeOpenCourseAcademicYearModal"),
    cancelAcademicYearModalBtn: document.getElementById("cancelOpenCourseAcademicYearModal"),
    submitAcademicYearBtn: document.getElementById("submitOpenCourseAcademicYearButton"),
    academicYearInput: document.getElementById("openCourseAcademicYearCreateInput"),
    academicYearError: document.getElementById("openCourseAcademicYearCreateError"),
    registrationStudentsModal: document.getElementById("openCourseRegistrationStudentsModal"),
    closeRegistrationStudentsModalBtn: document.getElementById("closeOpenCourseRegistrationStudentsModal"),
    dismissRegistrationStudentsModalBtn: document.getElementById("dismissOpenCourseRegistrationStudentsModal"),
    registrationStudentsModalTitle: document.getElementById("openCourseRegistrationStudentsModalTitle"),
    registrationStudentsModalTerm: document.getElementById("openCourseRegistrationStudentsModalTerm"),
    registrationStudentsModalBody: document.getElementById("openCourseRegistrationStudentsModalBody"),
    publishDecisionModal: document.getElementById("openCoursePublishDecisionModal"),
    publishDecisionMessage: document.getElementById("openCoursePublishDecisionMessage"),
    cancelPublishDecisionBtn: document.getElementById("cancelOpenCoursePublishDecisionButton"),
    confirmPublishDecisionBtn: document.getElementById("confirmOpenCoursePublishDecisionButton"),
  };

  if (!endpoints.dashboard || !endpoints.sections || !el.repositoryList || !el.tableBody) {
    return;
  }

  if (el.drawerCourseName) {
    el.drawerCourseName.readOnly = true;
  }

  const state = {
    selectedSubjectId: null,
    payload: null,
    draft: null,
    initOptionsDone: false,
    autoAppliedDefaultFilters: false,
    persistedFilters: null,
    repositoryScrollTop: 0,
    repositoryScrollRestored: false,
    activeRequestId: 0,
    requestController: null,
    drawerMode: "create",
    editingSections: [],
    draftGroupDetails: [],
    currentPage: 1,
    tempSectionIdSeed: -1,
    draftRestoreAttempted: false,
  };
  const OPEN_COURSE_ROWS_PER_PAGE = 6;
  let hydrationReleased = false;
  let stickyObserver = null;

  function releaseHydration() {
    if (hydrationReleased) {
      return;
    }
    hydrationReleased = true;
    document.documentElement.classList.remove("open-course-hydrating");
    updateStickyOffsets();
  }

  function updateStickyOffsets() {
    const root = document.documentElement;
    if (!root) {
      return;
    }

    if (!el.pageHeader || !el.mainScrollArea) {
      root.style.setProperty("--open-course-header-height", "0px");
      root.style.setProperty("--open-course-sticky-top", "0px");
      root.style.setProperty("--open-course-sticky-max-height", "100vh");
      root.style.setProperty("--open-course-repository-max-height", "100vh");
      return;
    }

    const headerRect = el.pageHeader.getBoundingClientRect();
    const scrollRect = el.mainScrollArea.getBoundingClientRect();
    const scrollStyles = window.getComputedStyle(el.mainScrollArea);
    const scrollPaddingTop = Math.max(Number.parseFloat(scrollStyles.paddingTop) || 0, 0);
    const scrollPaddingBottom = Math.max(Number.parseFloat(scrollStyles.paddingBottom) || 0, 0);
    const headerHeight = Math.max(Math.round(el.pageHeader.offsetHeight || headerRect.height || 0), 0);
    const stickyTop = headerRect.bottom - scrollRect.top - scrollPaddingTop;
    const stickyMaxHeight = Math.max(window.innerHeight - headerRect.bottom, 0);
    const repositoryMaxHeight = Math.max(window.innerHeight - headerRect.bottom - scrollPaddingBottom, 0);
    root.style.setProperty("--open-course-header-height", headerHeight + "px");
    root.style.setProperty("--open-course-sticky-top", stickyTop + "px");
    root.style.setProperty("--open-course-sticky-max-height", stickyMaxHeight + "px");
    root.style.setProperty("--open-course-repository-max-height", repositoryMaxHeight + "px");
  }

  function bindStickyOffsetEvents() {
    updateStickyOffsets();
    window.addEventListener("resize", updateStickyOffsets);
    window.addEventListener("orientationchange", updateStickyOffsets);

    if (typeof ResizeObserver === "function") {
      stickyObserver = new ResizeObserver(function () {
        updateStickyOffsets();
      });
      if (el.pageHeader) {
        stickyObserver.observe(el.pageHeader);
      }
      if (el.mainScrollArea) {
        stickyObserver.observe(el.mainScrollArea);
      }
    }
  }

  function getCookie(name) {
    const cookieValue = document.cookie
      .split(";")
      .map(function (item) {
        return item.trim();
      })
      .find(function (cookie) {
        return cookie.startsWith(name + "=");
      });
    return cookieValue ? decodeURIComponent(cookieValue.split("=")[1]) : "";
  }

  function normalizeAcademicYearInput(value) {
    return String(value || "")
      .trim()
      .replace(/[–—]/g, "-")
      .replace(/\s*-\s*/g, "-");
  }

  function validateAcademicYearInput(value) {
    const normalized = normalizeAcademicYearInput(value);
    const match = normalized.match(/^(\d{4})-(\d{4})$/);
    if (!normalized) {
      return { ok: false, value: "", error: "Vui lòng nhập niên khóa." };
    }
    if (!match) {
      return { ok: false, value: normalized, error: "Niên khóa phải theo dạng YYYY-YYYY, ví dụ 2027-2028." };
    }
    const startYear = Number.parseInt(match[1], 10);
    const endYear = Number.parseInt(match[2], 10);
    if (endYear !== startYear + 1) {
      return { ok: false, value: normalized, error: "Niên khóa phải gồm 2 năm liên tiếp." };
    }
    return { ok: true, value: normalized, error: "" };
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }


  function readPersistedFilters() {
    try {
      const raw = window.localStorage.getItem(FILTER_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        return null;
      }
      return parsed;
    } catch (_error) {
      return null;
    }
  }

  function buildCreditLimitUiScopeKey(academicYear, semester, cohort) {
    const yearText = String(academicYear || "").trim();
    const semesterText = String(semester || "").trim();
    const cohortText = String(cohort || "").trim().toUpperCase();
    if (!yearText || !semesterText || !cohortText) {
      return "";
    }
    return [yearText, semesterText, cohortText].join("|");
  }

  function readPersistedCreditLimitUiMap() {
    try {
      const raw = window.localStorage.getItem(CREDIT_LIMIT_UI_STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        return {};
      }
      return parsed;
    } catch (_error) {
      return {};
    }
  }

  function writePersistedCreditLimitUiMap(mapValue) {
    try {
      window.localStorage.setItem(CREDIT_LIMIT_UI_STORAGE_KEY, JSON.stringify(mapValue || {}));
    } catch (_error) {}
  }

  function persistCurrentCreditLimitUi() {
    if (!el.minCreditsInput || !el.maxCreditsInput) {
      return;
    }
    const termContext = getSystemTermContext();
    const academicYear =
      String(el.academicYear ? el.academicYear.value : "").trim() ||
      String(termContext.academic_year || "").trim();
    const semester =
      String(parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester || "").trim();
    const cohort = String(el.cohort ? el.cohort.value : "").trim();
    const scopeKey = buildCreditLimitUiScopeKey(academicYear, semester, cohort);
    if (!scopeKey) {
      return;
    }

    const minCredits = Math.max(0, Number.parseInt(el.minCreditsInput.value, 10) || 0);
    const maxCredits = Math.max(1, Number.parseInt(el.maxCreditsInput.value, 10) || 1);
    const mapValue = readPersistedCreditLimitUiMap();
    mapValue[scopeKey] = {
      min_credits: minCredits,
      max_credits: maxCredits,
      updated_at: Date.now(),
    };
    writePersistedCreditLimitUiMap(mapValue);
  }

  function readPersistedCreditLimitUiForScope(academicYear, semester, cohort) {
    const scopeKey = buildCreditLimitUiScopeKey(academicYear, semester, cohort);
    if (!scopeKey) {
      return null;
    }
    const mapValue = readPersistedCreditLimitUiMap();
    const scoped = mapValue[scopeKey];
    if (!scoped || typeof scoped !== "object") {
      return null;
    }
    return scoped;
  }

  function persistFilters() {
    const termContext = getSystemTermContext();
    const isLocked = Boolean(((state.payload || {}).filters || {}).term_locked);
    const previous = state.persistedFilters || {};
    const selectedAcademicYear = String(el.academicYear ? el.academicYear.value : "").trim();
    const selectedSemester = String(el.semester ? el.semester.value : "").trim();
    const selectedCohort = String(el.cohort ? el.cohort.value : "").trim();
    const selectedRepositoryMajor = String(el.repositoryMajor ? el.repositoryMajor.value : "").trim();
    const selectedRepositoryCredits = String(el.repositoryCredits ? el.repositoryCredits.value : "").trim();
    const payload = {
      academic_year: isLocked
        ? String(termContext.academic_year || "").trim()
        : (selectedAcademicYear || String(previous.academic_year || "").trim()),
      semester: isLocked
        ? String(termContext.semester || "").trim()
        : (selectedSemester || String(previous.semester || "").trim()),
      cohort: selectedCohort || String(previous.cohort || "").trim(),
      repository_query: "",
      repository_major: selectedRepositoryMajor || String(previous.repository_major || "").trim(),
      repository_credits: selectedRepositoryCredits || String(previous.repository_credits || "").trim(),
      repository_scroll_top: Math.max(0, Number.parseInt(state.repositoryScrollTop, 10) || 0),
      current_page: Math.max(1, Number.parseInt(state.currentPage, 10) || 1),
    };
    state.persistedFilters = payload;
    try {
      window.localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function restoreCurrentPageFromPersistedFilters() {
    const persisted = state.persistedFilters || {};
    state.currentPage = Math.max(1, Number.parseInt(persisted.current_page, 10) || 1);
  }

  function setSelectValueIfExists(select, value) {
    if (!select) return false;
    const normalized = String(value || "").trim();
    if (!normalized) return false;
    const matched = Array.from(select.options).some(function (option) {
      return String(option.value || "").trim() === normalized;
    });
    if (!matched) return false;
    const changed = String(select.value || "").trim() !== normalized;
    select.value = normalized;
    if (select === el.cohort) {
      syncCohortDropdownUi();
    } else if (select === el.academicYear) {
      syncAcademicYearDropdownUi();
    } else if (select === el.semester) {
      syncSemesterDropdownUi();
    }
    return changed;
  }

  function applyPersistedFiltersToInputs() {
    const filters = state.persistedFilters;
    if (!filters) return false;
    const isLocked = Boolean(((state.payload || {}).filters || {}).term_locked);

    if (el.repositorySearch) {
      el.repositorySearch.value = "";
    }
    if (SHOULD_RESTORE_REPOSITORY_STATE && el.repositoryMajor && typeof filters.repository_major === "string") {
      setSelectValueIfExists(el.repositoryMajor, filters.repository_major);
    } else if (el.repositoryMajor) {
      el.repositoryMajor.value = "";
    }
    if (SHOULD_RESTORE_REPOSITORY_STATE && el.repositoryCredits && typeof filters.repository_credits === "string") {
      setSelectValueIfExists(el.repositoryCredits, filters.repository_credits);
    } else if (el.repositoryCredits) {
      el.repositoryCredits.value = "";
    }
    if (SHOULD_RESTORE_REPOSITORY_STATE) {
      state.repositoryScrollTop = Math.max(0, Number.parseInt(filters.repository_scroll_top, 10) || 0);
    } else {
      state.repositoryScrollTop = 0;
    }

    let changed = false;
    if (!isLocked) {
      changed = setSelectValueIfExists(el.academicYear, filters.academic_year) || changed;
      changed = setSelectValueIfExists(el.semester, filters.semester) || changed;
    }
    changed = setSelectValueIfExists(el.cohort, filters.cohort) || changed;
    return changed;
  }

  function persistRepositoryScrollTop() {
    if (!el.repositoryList) return;
    state.repositoryScrollTop = Math.max(0, Number.parseInt(el.repositoryList.scrollTop, 10) || 0);
    persistFilters();
  }

  function restoreRepositoryScrollTopIfNeeded() {
    if (!el.repositoryList || state.repositoryScrollRestored) return;
    state.repositoryScrollRestored = true;
    if (!SHOULD_RESTORE_REPOSITORY_STATE) {
      el.repositoryList.scrollTop = 0;
      state.repositoryScrollTop = 0;
      persistFilters();
      return;
    }
    if (state.repositoryScrollTop > 0) {
      window.requestAnimationFrame(function () {
        el.repositoryList.scrollTop = state.repositoryScrollTop;
      });
    }
  }

  function formatNumber(value) {
    const numberValue = Number(value || 0);
    if (!Number.isFinite(numberValue)) {
      return "0";
    }
    return numberValue.toLocaleString("vi-VN");
  }

  function resolveStudentCapacityState(currentStudents, maxStudents) {
    const current = Math.max(0, Number.parseInt(currentStudents, 10) || 0);
    const max = Math.max(0, Number.parseInt(maxStudents, 10) || 0);
    const percent = max > 0 ? Math.min(100, Math.round((current / max) * 100)) : 0;

    if (percent >= 100) {
      return {
        current: current,
        max: max,
        percent: 100,
        barClass: "bg-red-500",
        badgeClass: "bg-red-100 text-red-700",
        badgeLabel: "Mở",
        fullText: "",
      };
    }

    if (percent >= 70) {
      return {
        current: current,
        max: max,
        percent: percent,
        barClass: "bg-amber-400",
        badgeClass: "bg-amber-100 text-amber-700",
        badgeLabel: "Mở",
        fullText: "",
      };
    }

    return {
      current: current,
      max: max,
      percent: percent,
      barClass: "bg-emerald-500",
      badgeClass: "bg-green-100 text-green-700",
      badgeLabel: "Mở",
      fullText: "",
    };
  }

  function buildSectionDetailUrl(sectionId) {
    const normalized = Number.parseInt(sectionId, 10);
    if (!Number.isFinite(normalized) || normalized <= 0 || !endpoints.sectionDetailBase) {
      return "";
    }
    return endpoints.sectionDetailBase.replace(/\/0\/$/, "/" + normalized + "/");
  }

  function parseSemesterValue(rawValue) {
    const value = String(rawValue || "").trim();
    if (!value) {
      return 0;
    }
    const direct = Number.parseInt(value, 10);
    if (Number.isFinite(direct)) {
      return direct;
    }
    const match = value.match(/(\d+)/);
    return match ? Number.parseInt(match[1], 10) : 0;
  }

  function cloneJson(value) {
    try {
      return JSON.parse(JSON.stringify(value || null));
    } catch (_error) {
      return null;
    }
  }

  function clearPersistedDraft() {
    try {
      window.sessionStorage.removeItem(DRAFT_STORAGE_KEY);
    } catch (_error) {}
  }

  function getCurrentTermSnapshot() {
    const termContext = getSystemTermContext();
    return {
      academic_year: String(el.academicYear ? el.academicYear.value : "").trim() || String(termContext.academic_year || "").trim(),
      semester: String(parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester || "").trim(),
      cohort: String(el.cohort ? el.cohort.value : "").trim(),
    };
  }

  function persistDraftSnapshot() {
    try {
      if (!state.draft || !state.draft.dirty) {
        clearPersistedDraft();
        return;
      }
      const payload = {
        term: getCurrentTermSnapshot(),
        draft: {
          sections: cloneJson(state.draft.sections || []) || [],
          registration_limit: cloneJson(state.draft.registration_limit || {}) || {},
          dirty: true,
        },
        selected_subject_id: state.selectedSubjectId,
        current_page: Math.max(1, Number.parseInt(state.currentPage, 10) || 1),
        temp_section_id_seed: Number.parseInt(state.tempSectionIdSeed, 10) || -1,
      };
      window.sessionStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function restoreDraftSnapshotIfPossible() {
    if (state.draftRestoreAttempted) {
      return false;
    }
    state.draftRestoreAttempted = true;
    if (!SHOULD_RESTORE_REPOSITORY_STATE || !state.draft) {
      return false;
    }
    try {
      const raw = window.sessionStorage.getItem(DRAFT_STORAGE_KEY);
      if (!raw) {
        return false;
      }
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || !parsed.draft || typeof parsed.draft !== "object") {
        clearPersistedDraft();
        return false;
      }

      const currentTerm = getCurrentTermSnapshot();
      const snapshotTerm = parsed.term || {};
      const sameTerm = String(snapshotTerm.academic_year || "").trim() === currentTerm.academic_year
        && String(snapshotTerm.semester || "").trim() === currentTerm.semester
        && String(snapshotTerm.cohort || "").trim() === currentTerm.cohort;
      if (!sameTerm) {
        clearPersistedDraft();
        return false;
      }

      state.draft.sections = cloneJson(parsed.draft.sections || []) || [];
      state.draft.registration_limit = cloneJson(parsed.draft.registration_limit || {}) || {};
      state.draft.dirty = true;
      state.selectedSubjectId = parsed.selected_subject_id || state.selectedSubjectId || null;
      state.currentPage = Math.max(1, Number.parseInt(parsed.current_page, 10) || 1);
      state.tempSectionIdSeed = Number.parseInt(parsed.temp_section_id_seed, 10) || state.tempSectionIdSeed || -1;
      return true;
    } catch (_error) {
      clearPersistedDraft();
      return false;
    }
  }

  function initDraftFromPayload(payload) {
    const safePayload = payload || {};
    const sections = cloneJson(safePayload.sections || []) || [];
    const registrationLimit = cloneJson(safePayload.registration_limit || {}) || {};
    state.draft = {
      baseSections: cloneJson(sections) || [],
      sections: sections,
      registration_limit: registrationLimit,
      dirty: false,
    };
  }

  function markDraftDirty() {
    if (state.draft) {
      state.draft.dirty = true;
      persistDraftSnapshot();
      updatePublishButtonMode();
    }
  }

  function updatePublishButtonMode() {
    if (!el.saveMaxCreditsBtn) return;
    const lockState = getRegistrationActionLockState();
    const hasPendingChanges = hasPendingDraftChanges();
    const buttonLabel = hasPendingChanges ? "Công bố" : "Chỉnh sửa";
    el.saveMaxCreditsBtn.textContent = buttonLabel;
    el.saveMaxCreditsBtn.setAttribute("aria-label", buttonLabel);
    el.saveMaxCreditsBtn.disabled = Boolean(lockState.isLocked);
    el.saveMaxCreditsBtn.classList.toggle("opacity-70", Boolean(lockState.isLocked));
    el.saveMaxCreditsBtn.classList.toggle("cursor-not-allowed", Boolean(lockState.isLocked));
    if (lockState.isLocked) {
      el.saveMaxCreditsBtn.title = String(lockState.reason || "").trim();
      return;
    }
    el.saveMaxCreditsBtn.title = hasPendingChanges
      ? "Công bố các thay đổi hiện tại."
      : "Đang ở chế độ chỉnh sửa.";
  }

  function ensureDraftSections() {
    if (!state.draft) {
      state.draft = {
        baseSections: [],
        sections: [],
        registration_limit: {},
        dirty: false,
      };
    }
    if (!Array.isArray(state.draft.sections)) {
      state.draft.sections = cloneJson((state.payload && state.payload.sections) || []) || [];
    }
    if (!Array.isArray(state.draft.baseSections) || !state.draft.baseSections.length) {
      state.draft.baseSections = cloneJson((state.payload && state.payload.sections) || []) || [];
    }
    return state.draft.sections;
  }

  function buildDraftClassCode(subjectCode, sequence) {
    const safeCode = String(subjectCode || "MON").trim().toUpperCase() || "MON";
    return "TMP." + safeCode + "." + String(sequence || 1);
  }

  function getEffectiveSections() {
    if (state.draft && Array.isArray(state.draft.sections)) {
      return state.draft.sections;
    }
    return (state.payload && state.payload.sections) || [];
  }

  function getEffectiveRegistrationLimit() {
    if (state.draft && state.draft.registration_limit) {
      return state.draft.registration_limit;
    }
    return (state.payload && state.payload.registration_limit) || {};
  }

  function rebuildRowsFromSections(payload, sections) {
    const sourcePayload = payload || {};
    const sectionItems = Array.isArray(sections) ? sections : [];
    const baseRows = Array.isArray(sourcePayload.rows) ? sourcePayload.rows : [];
    const repositoryMap = new Map();
    (sourcePayload.repository_subjects || []).forEach(function (item) {
      const primaryId = Number.parseInt(item.id, 10) || 0;
      if (primaryId > 0) {
        repositoryMap.set(primaryId, item);
      }
    });
    const baseRowMap = new Map(
      baseRows.map(function (row) {
        return [Number.parseInt(row.subject_id, 10) || 0, row];
      })
    );

    const grouped = {};
    sectionItems.forEach(function (item) {
      const subjectId = Number.parseInt(item.subject_id, 10) || 0;
      if (!subjectId) return;
      if (!grouped[subjectId]) {
        grouped[subjectId] = [];
      }
      grouped[subjectId].push(item);
    });

    const rows = [];
    Object.keys(grouped).forEach(function (key) {
      const items = grouped[key] || [];
      if (!items.length) return;
      const firstItem = items[0] || {};
      const subjectId = Number.parseInt(firstItem.subject_id, 10) || 0;
      const baseRow = baseRowMap.get(subjectId) || {};
      const subject = repositoryMap.get(subjectId) || {};
      const baseSectionMap = new Map(
        (Array.isArray(baseRow.section_items) ? baseRow.section_items : []).map(function (sectionItem) {
          return [Number.parseInt(sectionItem.section_id, 10) || 0, sectionItem];
        })
      );
      const orderedItems = items.slice().sort(function (a, b) {
        return String(a.class_code || "").localeCompare(String(b.class_code || ""), "vi");
      });
      const totalCapacity = orderedItems.reduce(function (sum, item) {
        return sum + (Number.parseInt(item.capacity, 10) || 0);
      }, 0);
      const totalEnrolled = orderedItems.reduce(function (sum, item) {
        return sum + (Number.parseInt(item.enrolled_count, 10) || 0);
      }, 0);
      const schedulePreview = orderedItems.slice(0, 2).map(function (item) {
        const roomText = String(item.room || "").trim();
        const scheduleText = String(item.schedule_text || "").trim();
        return [roomText, scheduleText].filter(Boolean).join(" • ") || "-";
      }).join(" | ");
      const sectionItemsPayload = orderedItems.map(function (item) {
        const sectionId = Number.parseInt(item.id, 10) || 0;
        const baseSection = baseSectionMap.get(sectionId) || {};
        const students = Array.isArray(item.students)
          ? item.students
          : (Array.isArray(baseSection.students) ? baseSection.students : []);
        const registeredCount = Number.parseInt(item.registered_count, 10) || students.length;
        return {
          section_id: sectionId,
          class_code: String(item.class_code || "").trim(),
          room: String(item.room || "").trim(),
          schedule_text: String(item.schedule_text || "").trim(),
          registered_count: registeredCount,
          students: students,
        };
      });
      rows.push({
        subject_id: Number.parseInt(subject.id, 10) || subjectId,
        subject_code: String(subject.subject_code || baseRow.subject_code || "").trim(),
        subject_name: String(subject.subject_name || baseRow.subject_name || "").trim(),
        credits: Number.parseInt(subject.credits, 10) || Number.parseInt(baseRow.credits, 10) || 0,
        major: String(subject.major || baseRow.major || "").trim(),
        row_type: "opened_class",
        classes_count: orderedItems.length,
        total_capacity: totalCapacity,
        total_enrolled: totalEnrolled,
        schedule_preview: schedulePreview || "Chưa xếp lịch",
        status: totalCapacity > 0 ? "open" : "closed",
        section_items: sectionItemsPayload,
        wishlist_students: Array.isArray(baseRow.wishlist_students) ? baseRow.wishlist_students : [],
        registered_students_count: Number.parseInt(baseRow.registered_students_count, 10) || 0,
        wishlist_registered_count: Number.parseInt(baseRow.wishlist_registered_count, 10) || 0,
        wishlist_review_status: String(baseRow.wishlist_review_status || "").trim(),
        wishlist_review_status_label: String(baseRow.wishlist_review_status_label || "").trim(),
        wishlist_review_message: String(baseRow.wishlist_review_message || "").trim(),
      });
    });

    baseRows.forEach(function (row) {
      const subjectId = Number.parseInt(row.subject_id, 10) || 0;
      if (String(row.row_type || "") === "wishlist" && !grouped[subjectId]) {
        rows.push(cloneJson(row) || row);
      }
    });

    rows.sort(function (a, b) {
      const aType = String(a.row_type || "").trim().toLowerCase();
      const bType = String(b.row_type || "").trim().toLowerCase();
      const aReview = String(a.wishlist_review_status || "").trim().toLowerCase();
      const bReview = String(b.wishlist_review_status || "").trim().toLowerCase();
      const aCount = Number.parseInt(a.wishlist_registered_count, 10) || 0;
      const bCount = Number.parseInt(b.wishlist_registered_count, 10) || 0;

      function resolvePriority(type, review, count) {
        if (type === "wishlist") {
          return 0;
        }
        if (review === "opened" && count > 0) {
          return 1;
        }
        return 2;
      }

      const aPriority = resolvePriority(aType, aReview, aCount);
      const bPriority = resolvePriority(bType, bReview, bCount);
      if (aPriority !== bPriority) {
        return aPriority - bPriority;
      }

      if (aPriority === 0 || aPriority === 1) {
        if (aCount !== bCount) {
          return bCount - aCount;
        }
      }

      const codeCompare = String(a.subject_code || "").localeCompare(String(b.subject_code || ""), "vi");
      if (codeCompare !== 0) {
        return codeCompare;
      }
      return String(a.subject_name || "").localeCompare(String(b.subject_name || ""), "vi");
    });
    return rows;
  }

  function rebuildStatsFromSections(sections) {
    const sectionItems = Array.isArray(sections) ? sections : [];
    const subjectIds = new Set();
    let totalCapacity = 0;
    let totalEnrolled = 0;
    sectionItems.forEach(function (item) {
      const subjectId = Number.parseInt(item.subject_id, 10) || 0;
      if (subjectId > 0) {
        subjectIds.add(subjectId);
      }
      totalCapacity += Number.parseInt(item.capacity, 10) || 0;
      totalEnrolled += Number.parseInt(item.enrolled_count, 10) || 0;
    });
    return {
      total_open_subjects: subjectIds.size,
      total_enrolled: totalEnrolled,
      total_classes: sectionItems.length,
      total_capacity: totalCapacity,
    };
  }

  function getSelectedSubject() {
    return ((state.payload && state.payload.repository_subjects) || []).find(function (item) {
      return item.id === state.selectedSubjectId;
    });
  }

  function getSelectedSections() {
    const selectedSubject = getSelectedSubject();
    const subjectId = Number.parseInt(selectedSubject ? selectedSubject.id : 0, 10) || 0;
    if (!subjectId) {
      return [];
    }
    return getEffectiveSections()
      .filter(function (item) {
        return (Number.parseInt(item.subject_id, 10) || 0) === subjectId;
      })
      .sort(function (a, b) {
        return String(a.class_code || "").localeCompare(String(b.class_code || ""), "vi");
      });
  }

  function collectCurrentGroupValues() {
    if (!el.groupDetails) {
      return [];
    }

    const cards = Array.from(el.groupDetails.children || []);
    return cards.map(function (card) {
      const capacityInput = card.querySelector('[data-group-field="capacity"]');
      const roomInput = card.querySelector('[data-group-field="room"]');
      const scheduleInput = card.querySelector('[data-group-field="schedule_text"]');
      const sectionId = Number.parseInt(card.dataset.sectionId || "0", 10) || 0;
      return {
        section_id: sectionId > 0 ? sectionId : null,
        capacity: Math.max(1, Number.parseInt(capacityInput ? capacityInput.value : "40", 10) || 40),
        room: String(roomInput ? roomInput.value : "").trim(),
        schedule_text: String(scheduleInput ? scheduleInput.value : "").trim(),
      };
    });
  }

  function renderDrawerGroupDetails() {
    if (!el.groupDetails || !el.groupCountInput) {
      return;
    }

    const count = Math.max(1, Math.min(20, Number.parseInt(el.groupCountInput.value, 10) || 1));
    el.groupCountInput.value = String(count);

    const subject = getSelectedSubject();
    const subjectCode = subject && subject.subject_code ? subject.subject_code : "MON";
    const academicYear =
      String(el.academicYear ? el.academicYear.value : "").trim() ||
      String((state.payload && state.payload.filters && state.payload.filters.default_academic_year) || "").trim() ||
      "2025-2026";
    const classPrefix = academicYear.replace(/-/g, "");
    const editingBase = state.editingSections.map(function (item) {
      return {
        section_id: item.id,
        capacity: Math.max(1, Number.parseInt(item.capacity, 10) || 40),
        room: String(item.room || "").trim(),
        schedule_text: String(item.schedule_text || "").trim(),
      };
    });
    const sourceDetails = state.draftGroupDetails.length
      ? state.draftGroupDetails
      : state.drawerMode === "edit"
        ? editingBase
        : [];

    const html = Array.from({ length: count }, function (_, index) {
      const groupNumber = index + 1;
      const displayNumber = String(groupNumber).padStart(2, "0");
      const classCode = classPrefix + "." + subjectCode + "." + displayNumber;
      const detail = sourceDetails[index] || {};
      const defaultRoom = String(detail.room || "").trim();
      const defaultSchedule = String(detail.schedule_text || "").trim();
      const defaultCapacity = Math.max(1, Number.parseInt(detail.capacity, 10) || 40);
      const defaultCapacityDisplay = state.drawerMode === "edit" ? String(defaultCapacity) : "";
      const sectionId = Number.parseInt(detail.section_id, 10) || 0;

      return (
        '<div class="bg-white dark:bg-gray-900 rounded-xl border border-[#dbe0e6] dark:border-gray-700 overflow-hidden shadow-sm" data-section-id="' +
        (sectionId > 0 ? sectionId : "") +
        '">' +
        '<div class="bg-gray-50 dark:bg-gray-800 px-4 py-2 flex justify-between items-center">' +
        '<span class="text-[10px] font-bold uppercase tracking-widest text-primary">Nhóm lớp ' +
        displayNumber +
        "</span>" +
        '<span class="text-[10px] font-medium text-[#617289] dark:text-[#97a5b6]">Mã lớp: ' +
        escapeHtml(classCode) +
        "</span>" +
        "</div>" +
        '<div class="p-6 grid grid-cols-2 gap-4">' +
        '<div class="col-span-2">' +
        '<label class="block text-[10px] font-bold uppercase tracking-widest text-[#617289] dark:text-[#97a5b6] mb-2">Sức chứa tối đa</label>' +
        '<input data-group-field="capacity" class="w-full max-w-[180px] bg-gray-100 dark:bg-gray-800 border-none rounded-lg focus:ring-2 focus:ring-primary py-3 text-sm font-medium text-[#111418] dark:text-white" type="number" value="' +
        escapeHtml(defaultCapacityDisplay) +
        '" />' +
        "</div>" +
        '<div class="col-span-2 grid grid-cols-2 gap-4">' +
        '<div class="col-span-1">' +
        '<label class="block text-[10px] font-bold uppercase tracking-widest text-[#617289] dark:text-[#97a5b6] mb-2">Phòng học</label>' +
        '<div class="relative">' +
        '<span class="absolute left-3 top-3 material-symbols-outlined text-[#617289] dark:text-[#97a5b6] text-[18px]">meeting_room</span>' +
        '<input data-group-field="room" class="w-full pl-10 bg-gray-100 dark:bg-gray-800 border-none rounded-lg focus:ring-2 focus:ring-primary py-3 text-sm font-medium text-[#111418] dark:text-white" type="text" value="' +
        escapeHtml(defaultRoom) +
        '" />' +
        "</div>" +
        "</div>" +
        '<div class="col-span-1">' +
        '<label class="block text-[10px] font-bold uppercase tracking-widest text-[#617289] dark:text-[#97a5b6] mb-2">Thời gian (Thứ .. tiết ..)</label>' +
        '<div class="relative">' +
        '<span class="absolute left-3 top-3 material-symbols-outlined text-[#617289] dark:text-[#97a5b6] text-[18px]">schedule</span>' +
        '<input data-group-field="schedule_text" class="w-full pl-10 bg-gray-100 dark:bg-gray-800 border-none rounded-lg focus:ring-2 focus:ring-primary py-3 text-sm font-medium text-[#111418] dark:text-white" type="text" value="' +
        escapeHtml(defaultSchedule) +
        '" />' +
        "</div>" +
        "</div>" +
        "</div>" +
        "</div>" +
        "</div>"
      );
    }).join("");

    el.groupDetails.innerHTML = html;
  }

  function resetDrawerCreateMode() {
    state.drawerMode = "create";
    state.editingSections = [];
    state.draftGroupDetails = [];
    if (el.groupCountInput) {
      el.groupCountInput.value = "1";
    }
    updateDrawerConfirmLabel();
    renderDrawerGroupDetails();
  }

  function clearGroupValidationState() {
    if (!el.groupDetails) {
      return;
    }
    const inlineErrors = el.groupDetails.querySelectorAll("[data-inline-error='true']");
    inlineErrors.forEach(function (node) {
      node.remove();
    });
    const invalidFields = el.groupDetails.querySelectorAll("[data-invalid='true']");
    invalidFields.forEach(function (field) {
      field.removeAttribute("data-invalid");
      field.classList.remove("ring-2", "ring-red-400");
    });
  }

  function showInlineError(input, message) {
    if (!input || !message) {
      return;
    }
    const anchor =
      input.parentElement && input.parentElement.classList.contains("relative")
        ? input.parentElement
        : input;
    const error = document.createElement("p");
    error.setAttribute("data-inline-error", "true");
    error.className = "mt-1 text-xs text-red-500";
    error.textContent = message;
    anchor.insertAdjacentElement("afterend", error);
  }

  function markInvalidField(input, message) {
    if (!input) {
      return;
    }
    input.setAttribute("data-invalid", "true");
    input.classList.add("ring-2", "ring-red-400");
    showInlineError(input, message);
  }

  function normalizeInitialSelectValues() {
    if (el.semester) {
      Array.from(el.semester.options).forEach(function (option) {
        const parsed = parseSemesterValue(option.value || option.textContent);
        option.value = parsed > 0 ? String(parsed) : option.value;
      });
    }

    if (el.repositoryCredits) {
      Array.from(el.repositoryCredits.options).forEach(function (option, index) {
        if (index === 0) {
          option.value = "";
          return;
        }
        const parsed = Number.parseInt((option.textContent || "").replace(/\D+/g, ""), 10);
        option.value = Number.isFinite(parsed) && parsed > 0 ? String(parsed) : "";
      });
    }

    if (el.repositoryMajor) {
      const hasAll = Array.from(el.repositoryMajor.options).some(function (option) {
        return (option.value || "").trim() === "";
      });
      if (!hasAll) {
        const option = document.createElement("option");
        option.value = "";
        option.textContent = "Tất cả chuyên ngành";
        el.repositoryMajor.insertBefore(option, el.repositoryMajor.firstChild);
      }
      el.repositoryMajor.value = "";
    }
  }

  function setFilterDropdownOpen(dropdown, trigger, menu, isOpen) {
    if (!dropdown || !trigger || !menu) {
      return;
    }
    const open = Boolean(isOpen);
    dropdown.classList.toggle("is-open", open);
    trigger.setAttribute("aria-expanded", open ? "true" : "false");
    menu.classList.toggle("hidden", !open);
  }

  function closeFilterDropdown(dropdown, trigger, menu) {
    setFilterDropdownOpen(dropdown, trigger, menu, false);
  }

  function isRepositoryDefaultFilterLabel(select, labelText) {
    const normalizedLabel = String(labelText || "").trim().toLowerCase();
    if (select === el.repositoryMajor) {
      return normalizedLabel === "tất cả chuyên ngành";
    }
    if (select === el.repositoryCredits) {
      return normalizedLabel === "tín chỉ";
    }
    return false;
  }

  function syncFilterDropdownUi(select, triggerLabel, menu, optionClassName) {
    if (!select || !triggerLabel || !menu) {
      return;
    }
    const options = Array.from(select.options || []);
    const selectedValue = String(select.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    }) || options[0] || null;

    const labelText = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    triggerLabel.textContent = labelText;
    const shouldHighlightSelected =
      Boolean(selectedValue) || isRepositoryDefaultFilterLabel(select, labelText);
    triggerLabel.classList.toggle("is-selected", shouldHighlightSelected);

    menu.innerHTML = options.map(function (option) {
      const value = String(option.value || "");
      const label = String(option.textContent || "").trim();
      const active = value === selectedValue;
      return (
        '<button type="button" class="' +
        optionClassName +
        (active ? " is-active" : "") +
        '" role="option" aria-selected="' +
        (active ? "true" : "false") +
        '" data-value="' +
        escapeHtml(value) +
        '">' +
        escapeHtml(label) +
        "</button>"
      );
    }).join("");
  }

  function syncRepositoryMajorDropdownUi() {
    syncFilterDropdownUi(
      el.repositoryMajor,
      el.repositoryMajorTriggerLabel,
      el.repositoryMajorMenu,
      "open-course-filter-option"
    );
  }

  function syncRepositoryCreditsDropdownUi() {
    syncFilterDropdownUi(
      el.repositoryCredits,
      el.repositoryCreditsTriggerLabel,
      el.repositoryCreditsMenu,
      "open-course-filter-option"
    );
  }

  function syncAcademicYearDropdownUi() {
    syncFilterDropdownUi(
      el.academicYear,
      el.academicYearTriggerLabel,
      el.academicYearMenu,
      "open-course-filter-option"
    );
  }

  function syncSemesterDropdownUi() {
    syncFilterDropdownUi(
      el.semester,
      el.semesterTriggerLabel,
      el.semesterMenu,
      "open-course-filter-option"
    );
  }

  function setCohortDropdownOpen(isOpen) {
    if (!el.cohortDropdown || !el.cohortTrigger || !el.cohortMenu) {
      return;
    }
    const open = Boolean(isOpen);
    if (open) {
      // Auto flip menu upward when there is not enough space below.
      el.cohortDropdown.classList.remove("open-course-cohort-dropdown--up");
      el.cohortMenu.classList.remove("hidden");
      const triggerRect = el.cohortTrigger.getBoundingClientRect();
      const menuHeight = Math.min(el.cohortMenu.scrollHeight || 0, 232);
      const viewportHeight = window.innerHeight || document.documentElement.clientHeight || 0;
      const spaceBelow = viewportHeight - triggerRect.bottom;
      const spaceAbove = triggerRect.top;
      const required = menuHeight + 16;
      const shouldOpenUp = spaceBelow < required && spaceAbove > spaceBelow;
      el.cohortDropdown.classList.toggle("open-course-cohort-dropdown--up", shouldOpenUp);
    } else {
      el.cohortDropdown.classList.remove("open-course-cohort-dropdown--up");
    }
    el.cohortDropdown.classList.toggle("is-open", open);
    el.cohortTrigger.setAttribute("aria-expanded", open ? "true" : "false");
    el.cohortMenu.classList.toggle("hidden", !open);
  }

  function closeCohortDropdown() {
    setCohortDropdownOpen(false);
  }

  function syncCohortDropdownUi() {
    if (!el.cohort || !el.cohortMenu || !el.cohortTriggerLabel) {
      return;
    }

    const options = Array.from(el.cohort.options || []);
    const selectedValue = String(el.cohort.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    }) || options[0] || null;

    el.cohortTriggerLabel.textContent = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    el.cohortMenu.innerHTML = options.map(function (option) {
      const value = String(option.value || "");
      const label = String(option.textContent || "").trim();
      const active = value === selectedValue;
      return (
        '<button type="button" class="open-course-cohort-option' +
        (active ? " is-active" : "") +
        '" role="option" aria-selected="' +
        (active ? "true" : "false") +
        '" data-value="' +
        escapeHtml(value) +
        '">' +
        escapeHtml(label) +
        "</button>"
      );
    }).join("");
  }

  function setSelectOptions(select, values, keepValue, formatValue, includeAll) {
    if (!select) {
      return;
    }
    const current = keepValue ? select.value : "";
    const options = [];

    if (includeAll !== false) {
      const allLabel =
        select === el.repositoryMajor
          ? "Tất cả chuyên ngành"
          : select === el.cohort
            ? "Lớp/khoá"
            : select === el.academicYear
              ? "Chọn niên khóa"
              : select === el.semester
                ? "Chọn học kỳ"
          : "Tất cả";
      options.push({ value: "", label: allLabel });
    }

    values.forEach(function (value) {
      const val = String(value || "").trim();
      if (!val) return;
      options.push({
        value: val,
        label: typeof formatValue === "function" ? formatValue(val) : val,
      });
    });

    select.innerHTML = options
      .map(function (option) {
        return '<option value="' + escapeHtml(option.value) + '">' + escapeHtml(option.label) + "</option>";
      })
      .join("");

    if (keepValue && options.some(function (option) { return option.value === current; })) {
      select.value = current;
    } else if (options.length > 0) {
      select.value = options[0].value;
    } else {
      select.value = "";
    }

    if (select === el.cohort) {
      syncCohortDropdownUi();
    } else if (select === el.repositoryMajor) {
      syncRepositoryMajorDropdownUi();
    } else if (select === el.repositoryCredits) {
      syncRepositoryCreditsDropdownUi();
    } else if (select === el.academicYear) {
      syncAcademicYearDropdownUi();
    } else if (select === el.semester) {
      syncSemesterDropdownUi();
    }

  }

  function applySystemTermLock(filterSource) {
    const filters = filterSource || {};
    const defaultAcademicYear = String(filters.default_academic_year || "").trim();
    const defaultSemester = String(filters.default_semester || "").trim();

    if (el.academicYear) {
      if (defaultAcademicYear) {
        setSelectValueIfExists(el.academicYear, defaultAcademicYear);
      }
      el.academicYear.disabled = false;
      el.academicYear.setAttribute("aria-disabled", "false");
      el.academicYear.classList.remove("opacity-90", "cursor-not-allowed");
      el.academicYear.title = "Chọn năm học";
    }

    if (el.semester) {
      if (defaultSemester) {
        setSelectValueIfExists(el.semester, defaultSemester);
      }
      el.semester.disabled = false;
      el.semester.setAttribute("aria-disabled", "false");
      el.semester.classList.remove("opacity-90", "cursor-not-allowed");
      el.semester.title = "Chọn học kỳ";
    }

    if (el.addAcademicYearBtn) {
      el.addAcademicYearBtn.hidden = false;
      el.addAcademicYearBtn.disabled = false;
      el.addAcademicYearBtn.setAttribute("aria-hidden", "false");
      el.addAcademicYearBtn.classList.remove("hidden");
    }
  }

  function getSystemTermContext() {
    const payload = state.payload || {};
    const filters = payload.filters || {};
    const systemTerm = payload.system_term || {};
    return {
      academic_year: String(systemTerm.academic_year || filters.default_academic_year || "").trim(),
      semester: Number.parseInt(systemTerm.semester || filters.default_semester || 0, 10) || 0,
    };
  }

  function parseOpenCourseTermKey(academicYear, semester) {
    const yearText = String(academicYear || "").trim();
    const matched = yearText.match(/^(\d{4})-(\d{4})$/);
    const semesterValue = Number.parseInt(semester, 10) || 0;
    if (!matched || ![1, 2, 3].includes(semesterValue)) {
      return null;
    }
    return [
      Number.parseInt(matched[1], 10),
      Number.parseInt(matched[2], 10),
      semesterValue,
    ];
  }

  function isSelectedPastSystemTerm() {
    const persisted = state.persistedFilters || {};
    const selectedAcademicYear =
      String(el.academicYear ? el.academicYear.value : "").trim()
      || String(persisted.academic_year || "").trim();
    const selectedSemester =
      parseSemesterValue(el.semester ? el.semester.value : "")
      || parseSemesterValue(String(persisted.semester || "").trim());
    const selectedKey = parseOpenCourseTermKey(selectedAcademicYear, selectedSemester);
    if (!selectedKey) {
      return false;
    }

    const systemTerm = getSystemTermContext();
    const systemKey = parseOpenCourseTermKey(systemTerm.academic_year, systemTerm.semester);
    if (!systemKey) {
      return false;
    }

    for (let i = 0; i < 3; i += 1) {
      if (selectedKey[i] < systemKey[i]) return true;
      if (selectedKey[i] > systemKey[i]) return false;
    }
    return false;
  }

  function getTermReadOnlyState() {
    const limitInfo = getEffectiveRegistrationLimit();
    const isReadOnly = Boolean(limitInfo && limitInfo.term_read_only);
    const reason = String((limitInfo && limitInfo.term_read_only_reason) || "").trim();
    return {
      isReadOnly: isReadOnly,
      reason: reason || "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu.",
    };
  }

  function getRegistrationActionLockState() {
    const readOnlyState = getTermReadOnlyState();
    if (readOnlyState.isReadOnly) {
      return { isLocked: true, reason: readOnlyState.reason };
    }
    const limitInfo = getEffectiveRegistrationLimit();
    const statusValue = String((limitInfo && limitInfo.registration_status) || "open").trim().toLowerCase();
    const isClosedByStatus = Boolean(
      limitInfo
      && (
        Boolean(limitInfo.is_registration_closed)
        || statusValue === "closed"
      )
    );
    const isClosedByTime = Boolean(limitInfo && limitInfo.registration_closed_by_time);
    const isLocked = Boolean(isClosedByTime || isClosedByStatus);
    const reason = String((limitInfo && limitInfo.registration_close_reason) || "").trim()
      || (isClosedByTime
        ? "Hết thời hạn đăng ký. Chỉ cho phép xem dữ liệu."
        : "Đã chốt đăng ký. Chỉ cho phép xem dữ liệu.");
    return { isLocked: isLocked, reason: reason };
  }

  function applyDefaultTermSelection(payload) {
    if (!payload || !payload.filters) {
      return false;
    }

    const defaultAcademicYear = String(payload.filters.default_academic_year || "").trim();
    const defaultSemester = String(payload.filters.default_semester || "").trim();
    const defaultCohort = String(payload.filters.default_cohort || "").trim();
    let changed = false;

    if (el.academicYear && !String(el.academicYear.value || "").trim() && defaultAcademicYear) {
      const matched = Array.from(el.academicYear.options).some(function (option) {
        return String(option.value || "").trim() === defaultAcademicYear;
      });
      if (matched) {
        el.academicYear.value = defaultAcademicYear;
        changed = true;
      }
    }

    if (el.semester && !String(el.semester.value || "").trim() && defaultSemester) {
      const matched = Array.from(el.semester.options).some(function (option) {
        return String(option.value || "").trim() === defaultSemester;
      });
      if (matched) {
        el.semester.value = defaultSemester;
        changed = true;
      }
    }

    if (el.cohort && !String(el.cohort.value || "").trim() && defaultCohort) {
      const matched = Array.from(el.cohort.options).some(function (option) {
        return String(option.value || "").trim() === defaultCohort;
      });
      if (matched) {
        el.cohort.value = defaultCohort;
        changed = true;
      }
    }

    return changed;
  }

  function initDynamicFilters(payload) {
    if (!payload) {
      return;
    }

    const filterSource = payload.filters || {};
    const repositoryMajorsFromFilters = Array.isArray(filterSource.majors) ? filterSource.majors : [];
    const repositoryMajors = repositoryMajorsFromFilters.length
      ? repositoryMajorsFromFilters
      : Array.from(
          new Set(
            (payload.repository_subjects || [])
              .map(function (item) {
                return String(item.major || "").trim();
              })
              .filter(Boolean)
          )
        ).sort(function (a, b) {
          return a.localeCompare(b, "vi");
        });

    const academicYears = Array.isArray(filterSource.academic_years) ? filterSource.academic_years : [];
    const semesters = Array.isArray(filterSource.semesters) ? filterSource.semesters.map(String) : [];
    const cohorts = Array.isArray(filterSource.cohorts) ? filterSource.cohorts : [];

    setSelectOptions(el.cohort, cohorts, state.initOptionsDone, null, true);
    setSelectOptions(el.repositoryMajor, repositoryMajors, state.initOptionsDone, null, true);
    setSelectOptions(el.academicYear, academicYears, state.initOptionsDone, null, false);
    setSelectOptions(el.semester, semesters, state.initOptionsDone, function (value) {
      return "HK" + value;
    }, false);
    applySystemTermLock(filterSource);

    const changedFromPersisted = applyPersistedFiltersToInputs();
    const changedFromDefault = changedFromPersisted ? false : applyDefaultTermSelection(payload);
    const changed = changedFromPersisted || changedFromDefault;
    state.initOptionsDone = true;
    return changed;
  }

  function setPanelBusy(node, isBusy) {
    if (!node) {
      return;
    }
    node.classList.toggle("opacity-70", Boolean(isBusy));
    node.classList.toggle("transition-opacity", Boolean(isBusy));
    node.classList.toggle("duration-150", Boolean(isBusy));
    node.setAttribute("aria-busy", isBusy ? "true" : "false");
  }

  function renderStats(stats) {
    const safeStats = stats || {};
    if (el.totalSubjects) {
      el.totalSubjects.textContent = formatNumber(safeStats.total_open_subjects);
    }
    if (el.totalEnrolled) {
      el.totalEnrolled.textContent = formatNumber(safeStats.total_enrolled);
    }
    if (el.totalClasses) {
      el.totalClasses.textContent = formatNumber(safeStats.total_classes);
    }
    if (el.totalCapacity) {
      el.totalCapacity.textContent = formatNumber(safeStats.total_capacity);
    }
  }

  function renderRegistrationLimit(limitInfo) {
    if (!el.maxCreditsInput || !el.minCreditsInput) {
      return;
    }
    const termContext = getSystemTermContext();
    const persistedCreditLimitUi = readPersistedCreditLimitUiForScope(
      String((limitInfo && limitInfo.academic_year) || termContext.academic_year || "").trim(),
      String((limitInfo && limitInfo.semester) || termContext.semester || "").trim(),
      String((limitInfo && limitInfo.cohort) || (el.cohort ? el.cohort.value : "") || "").trim()
    );
    const rawMinValue = Number.parseInt(
      persistedCreditLimitUi && persistedCreditLimitUi.min_credits !== undefined
        ? persistedCreditLimitUi.min_credits
        : (limitInfo && limitInfo.min_credits),
      10
    );
    const rawValue = Number.parseInt(
      persistedCreditLimitUi && persistedCreditLimitUi.max_credits !== undefined
        ? persistedCreditLimitUi.max_credits
        : (limitInfo && limitInfo.max_credits),
      10
    );
    const safeMinValue = Number.isFinite(rawMinValue) && rawMinValue >= 0 ? rawMinValue : 0;
    const safeValue = Number.isFinite(rawValue) && rawValue > 0 ? rawValue : 19;
    el.minCreditsInput.value = String(Math.min(safeMinValue, safeValue));
    el.maxCreditsInput.value = String(safeValue);

    const statusValue = String((limitInfo && limitInfo.registration_status) || "open").trim().toLowerCase();
    const closedByTime = Boolean(limitInfo && limitInfo.registration_closed_by_time);
    const isClosed = Boolean((limitInfo && limitInfo.is_registration_closed) || statusValue === "closed" || closedByTime);
    const closeReason = String((limitInfo && limitInfo.registration_close_reason) || "").trim();
    const lockState = getRegistrationActionLockState();
    const actionLocked = Boolean(lockState.isLocked);
    if (el.registrationStatusBadge) {
      const statusLabel = isClosed ? "Đăng ký đã đóng" : "Đăng ký đang mở";
      const statusIcon = isClosed ? "lock" : "lock_open";
      el.registrationStatusBadge.innerHTML =
        '<span class="material-symbols-outlined" aria-hidden="true">' + statusIcon + "</span>";
      el.registrationStatusBadge.setAttribute("aria-label", statusLabel);
      el.registrationStatusBadge.title = statusLabel;
      el.registrationStatusBadge.classList.toggle("bg-rose-100", isClosed);
      el.registrationStatusBadge.classList.toggle("text-rose-700", isClosed);
      el.registrationStatusBadge.classList.toggle("bg-emerald-100", !isClosed);
      el.registrationStatusBadge.classList.toggle("text-emerald-700", !isClosed);
    }
    if (el.closeRegistrationBtn) {
      const allowReopen = isClosed && !closedByTime;
      const shouldDisable = Boolean((actionLocked && !allowReopen) || (isClosed && !allowReopen));
      el.closeRegistrationBtn.disabled = shouldDisable;
      el.closeRegistrationBtn.classList.toggle("opacity-60", shouldDisable);
      el.closeRegistrationBtn.classList.toggle("cursor-not-allowed", shouldDisable);
      el.closeRegistrationBtn.textContent = allowReopen ? "Mở lại đăng ký" : "Chốt đăng ký";
      el.closeRegistrationBtn.classList.toggle("bg-rose-600", !isClosed);
      el.closeRegistrationBtn.classList.toggle("bg-emerald-600", allowReopen);
      el.closeRegistrationBtn.classList.toggle("bg-slate-500", isClosed && !allowReopen);
      if (shouldDisable) {
        const disabledReason = actionLocked ? lockState.reason : (closeReason || "Đăng ký đã đóng.");
        el.closeRegistrationBtn.title = disabledReason;
        el.closeRegistrationBtn.setAttribute("aria-label", disabledReason);
      } else if (allowReopen) {
        el.closeRegistrationBtn.title = "Học kỳ hiện tại đã chốt. Bấm để mở lại đăng ký.";
        el.closeRegistrationBtn.setAttribute("aria-label", "Mở lại đăng ký");
      } else {
        el.closeRegistrationBtn.title = "Bấm để chốt đăng ký học kỳ hiện tại.";
        el.closeRegistrationBtn.setAttribute("aria-label", "Chốt đăng ký");
      }
    }
    if (el.maxCreditsInput) {
      el.maxCreditsInput.disabled = actionLocked;
      el.maxCreditsInput.classList.toggle("opacity-60", actionLocked);
      el.maxCreditsInput.classList.toggle("cursor-not-allowed", actionLocked);
      el.maxCreditsInput.title = actionLocked ? lockState.reason : "";
    }
    if (el.minCreditsInput) {
      el.minCreditsInput.disabled = actionLocked;
      el.minCreditsInput.classList.toggle("opacity-60", actionLocked);
      el.minCreditsInput.classList.toggle("cursor-not-allowed", actionLocked);
      el.minCreditsInput.title = actionLocked ? lockState.reason : "";
    }
    if (el.saveMaxCreditsBtn) {
      el.saveMaxCreditsBtn.disabled = actionLocked;
      el.saveMaxCreditsBtn.classList.toggle("opacity-70", actionLocked);
      el.saveMaxCreditsBtn.classList.toggle("cursor-not-allowed", actionLocked);
      el.saveMaxCreditsBtn.title = actionLocked ? lockState.reason : "";
    }
    updatePublishButtonMode();
  }

  function getOpenCourseRowBySubjectId(subjectId) {
    const normalized = Number.parseInt(subjectId, 10) || 0;
    if (normalized <= 0) {
      return null;
    }
    return rebuildRowsFromSections(state.payload || {}, getEffectiveSections()).find(function (row) {
      return (Number.parseInt(row.subject_id, 10) || 0) === normalized;
    }) || null;
  }

  function getRegistrationStatusBadgeClass(statusValue) {
    const normalized = String(statusValue || "").trim();
    if (normalized === "confirmed" || normalized === "approved") {
      return "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300";
    }
    if (normalized === "pending" || normalized === "pending_review") {
      return "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300";
    }
    if (normalized === "rejected" || normalized === "cancelled") {
      return "bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300";
    }
    return "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300";
  }

  function formatRegistrationStudentsScheduleText(rawText) {
    const text = String(rawText || "").trim();
    if (!text) {
      return "";
    }

    const pattern = /Thứ\s+(\d+)\s*-\s*Tiết\s*(\d+)\s*-\s*(\d+)\s*(\(\+\d+\s+buổi\))?/gi;
    const periodSlots = [
      ["07:00", "07:45"],
      ["07:50", "08:35"],
      ["08:55", "09:40"],
      ["09:45", "10:30"],
      ["10:35", "11:20"],
      ["13:00", "13:45"],
      ["13:50", "14:35"],
      ["14:55", "15:40"],
      ["15:45", "16:30"],
      ["16:35", "17:20"],
    ];

    return text.replace(pattern, function (_full, dayText, startText, endText, suffixText) {
      const periodStart = Number.parseInt(startText, 10) || 0;
      const periodEnd = Number.parseInt(endText, 10) || 0;
      if (
        periodStart <= 0 ||
        periodEnd < periodStart ||
        periodStart > periodSlots.length ||
        periodEnd > periodSlots.length
      ) {
        return _full;
      }
      const startTime = periodSlots[periodStart - 1][0];
      const endTime = periodSlots[periodEnd - 1][1];
      const suffix = String(suffixText || "").trim();
      return "Thứ " + dayText + " (" + startTime + "-" + endTime + ")" + (suffix ? " " + suffix : "");
    });
  }

  function closeRegistrationStudentsModal() {
    if (!el.registrationStudentsModal) {
      return;
    }
    el.registrationStudentsModal.classList.add("hidden");
    el.registrationStudentsModal.classList.remove("flex");
  }

  function showPublishDecisionModal(createdCount, updatedCount, deletedCount) {
    const message =
      "Đã lưu cấu hình mở đăng ký.\n" +
      "Tạo mới: " +
      String(createdCount) +
      "\n" +
      "Cập nhật: " +
      String(updatedCount) +
      "\n" +
      "Xóa: " +
      String(deletedCount) +
      "\n\n" +
      "Bạn có muốn công bố cấu hình này không?";

    if (
      !el.publishDecisionModal ||
      !el.publishDecisionMessage ||
      !el.cancelPublishDecisionBtn ||
      !el.confirmPublishDecisionBtn
    ) {
      return Promise.resolve(
        window.confirm(
          "Đã lưu cấu hình mở đăng ký.\nTạo mới: " +
            String(createdCount) +
            "\nCập nhật: " +
            String(updatedCount) +
            "\nXóa: " +
            String(deletedCount) +
            "\n\nBạn có muốn công bố cấu hình này không?"
        )
      );
    }

    el.publishDecisionMessage.textContent = message;
    el.publishDecisionModal.classList.remove("hidden");
    el.publishDecisionModal.classList.add("flex");

    return new Promise(function (resolve) {
      let done = false;

      function cleanup() {
        el.publishDecisionModal.classList.remove("flex");
        el.publishDecisionModal.classList.add("hidden");
        el.cancelPublishDecisionBtn.removeEventListener("click", onCancel);
        el.confirmPublishDecisionBtn.removeEventListener("click", onConfirm);
        el.publishDecisionModal.removeEventListener("click", onBackdropClick);
      }

      function finish(value) {
        if (done) return;
        done = true;
        cleanup();
        resolve(value);
      }

      function onCancel() {
        finish(false);
      }

      function onConfirm() {
        finish(true);
      }

      function onBackdropClick(event) {
        if (event.target === el.publishDecisionModal) {
          finish(false);
        }
      }

      el.cancelPublishDecisionBtn.addEventListener("click", onCancel);
      el.confirmPublishDecisionBtn.addEventListener("click", onConfirm);
      el.publishDecisionModal.addEventListener("click", onBackdropClick);
    });
  }

  function openRegistrationStudentsModal(row) {
    if (!row || !el.registrationStudentsModal || !el.registrationStudentsModalBody) {
      return;
    }

    const subjectCode = String(row.subject_code || "").trim();
    const subjectName = String(row.subject_name || "").trim();
    const rowType = String(row.row_type || "").trim();
    const sectionItems = Array.isArray(row.section_items) ? row.section_items : [];
    const wishlistStudents = Array.isArray(row.wishlist_students) ? row.wishlist_students : [];
    const limitInfo = getEffectiveRegistrationLimit();
    const academicYear = String(limitInfo.academic_year || "").trim();
    const semester = Number.parseInt(limitInfo.semester, 10) || 0;

    if (el.registrationStudentsModalTitle) {
      el.registrationStudentsModalTitle.textContent =
        "Danh sách sinh viên đăng ký - " +
        (subjectCode ? subjectCode + " - " : "") +
        (subjectName || "Môn học");
    }
    if (el.registrationStudentsModalTerm) {
      const termBits = [];
      if (academicYear) {
        termBits.push("Năm học " + academicYear);
      }
      if (semester > 0) {
        termBits.push("Học kỳ " + semester);
      }
      el.registrationStudentsModalTerm.textContent = termBits.length
        ? termBits.join(" • ")
        : "Học kỳ hiện tại";
    }

    if (rowType === "wishlist") {
      if (!wishlistStudents.length) {
        el.registrationStudentsModalBody.innerHTML =
          '<div class="rounded-xl border border-dashed border-[#dbe0e6] dark:border-gray-700 px-4 py-6 text-sm text-[#617289] dark:text-[#97a5b6]">Chưa có sinh viên đăng ký nguyện vọng cho môn này.</div>';
      } else {
        el.registrationStudentsModalBody.innerHTML =
          '<section class="rounded-xl border border-[#dbe0e6] dark:border-gray-700 overflow-hidden">' +
          '<div class="px-4 py-3 bg-[#f8fafc] dark:bg-gray-800/60">' +
          '<p class="text-sm font-bold text-[#111418] dark:text-white">Danh sách sinh viên đăng ký nguyện vọng</p>' +
          "</div>" +
          '<div class="px-3 py-3 overflow-x-auto">' +
          '<table class="w-full min-w-[520px] text-sm">' +
          '<thead><tr class="text-[11px] uppercase text-[#617289] dark:text-[#97a5b6]">' +
          '<th class="px-3 py-2 text-left">MSSV</th>' +
          '<th class="px-3 py-2 text-left">Họ tên</th>' +
          '<th class="px-3 py-2 text-left">Trạng thái</th>' +
          "</tr></thead>" +
          '<tbody class="divide-y divide-[#f0f2f4] dark:divide-gray-800">' +
          wishlistStudents.map(function (studentItem) {
            const badgeClass = getRegistrationStatusBadgeClass(studentItem.registration_status);
            return (
              "<tr>" +
              '<td class="px-3 py-2 font-semibold text-primary">' +
              escapeHtml(studentItem.student_code || "--") +
              "</td>" +
              '<td class="px-3 py-2">' +
              escapeHtml(studentItem.full_name || "--") +
              "</td>" +
              '<td class="px-3 py-2">' +
              '<span class="' +
              badgeClass +
              ' inline-flex rounded-full px-2 py-1 text-[10px] font-bold tracking-wide">' +
              escapeHtml(studentItem.registration_status_label || "Chờ xét duyệt") +
              "</span>" +
              "</td>" +
              "</tr>"
            );
          }).join("") +
          "</tbody>" +
          "</table>" +
          "</div>" +
          "</section>";
      }
    } else if (!sectionItems.length) {
      el.registrationStudentsModalBody.innerHTML =
        '<div class="rounded-xl border border-dashed border-[#dbe0e6] dark:border-gray-700 px-4 py-6 text-sm text-[#617289] dark:text-[#97a5b6]">Môn học này chưa có lớp học phần trong phạm vi hiện tại.</div>';
    } else {
      el.registrationStudentsModalBody.innerHTML = sectionItems
        .map(function (sectionItem) {
          const classCode = String(sectionItem.class_code || "").trim() || "--";
          const roomText = String(sectionItem.room || "").trim();
          const scheduleText = formatRegistrationStudentsScheduleText(sectionItem.schedule_text);
          const students = Array.isArray(sectionItem.students) ? sectionItem.students : [];
          const detailParts = [];
          if (roomText) {
            detailParts.push(roomText);
          }
          if (scheduleText) {
            detailParts.push(scheduleText);
          }

          const studentsHtml = students.length
            ? (
              '<div class="overflow-x-auto">' +
              '<table class="w-full min-w-[520px] text-sm">' +
              '<thead><tr class="text-[11px] uppercase text-[#617289] dark:text-[#97a5b6]">' +
              '<th class="px-3 py-2 text-left">MSSV</th>' +
              '<th class="px-3 py-2 text-left">Họ tên</th>' +
              '<th class="px-3 py-2 text-left">Trạng thái</th>' +
              "</tr></thead>" +
              '<tbody class="divide-y divide-[#f0f2f4] dark:divide-gray-800">' +
              students.map(function (studentItem) {
                const badgeClass = getRegistrationStatusBadgeClass(studentItem.registration_status);
                return (
                  "<tr>" +
                  '<td class="px-3 py-2 font-semibold text-primary">' +
                  escapeHtml(studentItem.student_code || "--") +
                  "</td>" +
                  '<td class="px-3 py-2">' +
                  escapeHtml(studentItem.full_name || "--") +
                  "</td>" +
                  '<td class="px-3 py-2">' +
                  '<span class="' +
                  badgeClass +
                  ' inline-flex rounded-full px-2 py-1 text-[10px] font-bold tracking-wide">' +
                  escapeHtml(studentItem.registration_status_label || "Đang đăng ký") +
                  "</span>" +
                  "</td>" +
                  "</tr>"
                );
              }).join("") +
              "</tbody>" +
              "</table>" +
              "</div>"
            )
            : '<div class="rounded-lg bg-[#f8fafc] dark:bg-gray-800/60 px-3 py-3 text-sm text-[#617289] dark:text-[#97a5b6]">Chưa có sinh viên đăng ký ở lớp học phần này.</div>';

          return (
            '<section class="rounded-xl border border-[#dbe0e6] dark:border-gray-700 overflow-hidden">' +
            '<div class="px-4 py-3 bg-[#f8fafc] dark:bg-gray-800/60 flex flex-wrap items-center justify-between gap-2">' +
            '<div class="flex items-center gap-2">' +
            '<p class="text-sm font-bold text-[#111418] dark:text-white">' +
            escapeHtml(classCode) +
            "</p>" +
            "</div>" +
            '<p class="text-xs text-[#617289] dark:text-[#97a5b6]">' +
            escapeHtml(detailParts.join(" • ") || "Chưa có thông tin phòng/lịch") +
            "</p>" +
            "</div>" +
            '<div class="px-3 py-3">' +
            studentsHtml +
            "</div>" +
            "</section>"
          );
        })
        .join("");
    }

    el.registrationStudentsModal.classList.remove("hidden");
    el.registrationStudentsModal.classList.add("flex");
  }

  function getKnowledgeClass(knowledgeBlock) {
    if (knowledgeBlock === "chuyen_nganh") {
      return "bg-orange-100 text-orange-600 dark:bg-orange-900/30 dark:text-orange-400";
    }
    if (knowledgeBlock === "co_so_nganh") {
      return "bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400";
    }
    return "bg-blue-100 text-blue-600 dark:bg-blue-900/30 dark:text-blue-400";
  }

  function getCurrentRepositoryFilters() {
    return {
      query: String(el.repositorySearch ? el.repositorySearch.value : "").trim().toLowerCase(),
      major: String(el.repositoryMajor ? el.repositoryMajor.value : "").trim().toLowerCase(),
      credits: Number.parseInt(el.repositoryCredits ? el.repositoryCredits.value : "", 10) || 0,
    };
  }

  function getRepositorySubjects() {
    const subjects = (state.payload && state.payload.repository_subjects) || [];
    const filters = getCurrentRepositoryFilters();
    return subjects.filter(function (item) {
      const code = String(item.subject_code || "").toLowerCase();
      const name = String(item.subject_name || "").toLowerCase();
      const major = String(item.major || "").toLowerCase();
      const majors = Array.isArray(item.majors)
        ? item.majors.map(function (value) { return String(value || "").toLowerCase(); })
        : [];
      const credits = Number.parseInt(item.credits, 10) || 0;

      if (filters.query && code.indexOf(filters.query) === -1 && name.indexOf(filters.query) === -1) {
        return false;
      }
      if (filters.major && major !== filters.major && majors.indexOf(filters.major) === -1) {
        return false;
      }
      if (filters.credits > 0 && credits !== filters.credits) {
        return false;
      }
      return true;
    });
  }

  function renderRepository(subjects) {
    if (!el.repositoryList) {
      return;
    }

    if (!subjects.length) {
      el.repositoryList.innerHTML =
        '<div class="p-4 rounded-lg border border-dashed border-[#dbe0e6] text-xs text-[#617289]">Không có môn học phù hợp.</div>';
      restoreRepositoryScrollTopIfNeeded();
      return;
    }

    const lockState = getRegistrationActionLockState();
    const actionLocked = Boolean(lockState.isLocked);
    const html = subjects
      .map(function (item) {
        const selected = state.selectedSubjectId === item.id;
        const baseClass =
          "course-item group flex items-start gap-2.5 p-3 rounded-lg border bg-white dark:bg-gray-800 cursor-pointer hover:border-primary/50 hover:shadow-md transition-all";
        const borderClass = selected
          ? "border-primary shadow-sm ring-1 ring-primary/30"
          : "border-[#dbe0e6] dark:border-gray-700";

        const majorList = Array.isArray(item.majors_display)
          ? item.majors_display
              .map(function (value) {
                return String(value || "").trim();
              })
              .filter(Boolean)
          : [];
        const fallbackMajorList = Array.isArray(item.majors)
          ? item.majors
              .map(function (value) {
                return String(value || "").trim();
              })
              .filter(Boolean)
          : [];
        const fallbackMajor = String(item.major || "").trim();
        const normalizedMajors = majorList.length
          ? majorList
          : (fallbackMajorList.length
            ? fallbackMajorList
            : (fallbackMajor ? fallbackMajor.split(",").map(function (value) { return String(value || "").trim(); }).filter(Boolean) : []));
        const majorsHtml = normalizedMajors.length
          ? normalizedMajors.map(function (value) { return escapeHtml(value); }).join("<br>")
          : "";
        const metaHtml = majorsHtml
          ? (
            '<p class="text-xs text-[#617289] flex items-start gap-1">' +
              '<span class="shrink-0">' + escapeHtml(item.credits) + " tín chỉ - " + "</span>" +
              '<span>' + majorsHtml + "</span>" +
            "</p>"
          )
          : (
            '<p class="text-xs text-[#617289]">' +
              escapeHtml(item.credits) +
              " tín chỉ" +
            "</p>"
          );

        return (
          '<div class="' +
          baseClass +
          " " +
          borderClass +
          '" data-subject-id="' +
          escapeHtml(item.id) +
          '">' +
          '<div class="text-gray-400"><span class="material-symbols-outlined">drag_indicator</span></div>' +
          '<div class="flex-1 min-w-0">' +
          '<div class="flex items-center gap-2">' +
          '<p class="text-xs font-bold text-primary">' +
          escapeHtml(item.subject_code) +
          "</p>" +
          '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ' +
          getKnowledgeClass(item.knowledge_block) +
          '">' +
          escapeHtml(item.knowledge_block_display || "") +
          "</span>" +
          "</div>" +
          '<p class="text-sm font-semibold">' +
          escapeHtml(item.subject_name) +
          "</p>" +
          metaHtml +
          "</div>" +
          '<button type="button" class="open-course-drawer-btn mt-0.5 h-7 w-7 shrink-0 flex items-center justify-center text-primary hover:bg-primary/10 rounded transition ' +
          (actionLocked ? "opacity-50 cursor-not-allowed" : "") +
          '" aria-label="Mở học phần" ' +
          (actionLocked ? 'disabled title="' + escapeHtml(lockState.reason) + '"' : "") +
          ">" +
          '<span class="material-symbols-outlined text-[22px] leading-none">add_circle</span>' +
          "</button>" +
          "</div>"
        );
      })
      .join("");

    el.repositoryList.innerHTML = html;
    restoreRepositoryScrollTopIfNeeded();
  }

  function createOpenCoursePaginationButton(label, page, isActive, rows) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = isActive
      ? "size-8 flex items-center justify-center rounded bg-primary text-white text-sm font-bold shadow-sm"
      : "size-8 flex items-center justify-center rounded border border-transparent text-[#617289] hover:bg-white dark:hover:bg-gray-800 text-sm font-bold transition-colors";
    button.textContent = String(label);
    button.addEventListener("click", function () {
      state.currentPage = page;
      persistFilters();
      renderTable(rows || []);
    });
    return button;
  }

  function createOpenCoursePaginationEllipsis() {
    const span = document.createElement("span");
    span.className = "px-2 text-[#617289]";
    span.textContent = "...";
    return span;
  }

  function renderTablePagination(totalPages, rows) {
    if (!el.pageButtons || !el.prevPageButton || !el.nextPageButton) {
      return;
    }

    el.pageButtons.replaceChildren();

    el.prevPageButton.disabled = state.currentPage <= 1;
    el.prevPageButton.classList.toggle("opacity-50", state.currentPage <= 1);
    el.nextPageButton.disabled = state.currentPage >= totalPages;
    el.nextPageButton.classList.toggle("opacity-50", state.currentPage >= totalPages);

    if (totalPages <= 0) {
      return;
    }

    const pages = [];
    if (totalPages <= 5) {
      for (let page = 1; page <= totalPages; page += 1) {
        pages.push(page);
      }
    } else {
      pages.push(1);
      const start = Math.max(2, state.currentPage - 1);
      const end = Math.min(totalPages - 1, state.currentPage + 1);

      if (start > 2) {
        pages.push("ellipsis-start");
      }

      for (let page = start; page <= end; page += 1) {
        pages.push(page);
      }

      if (end < totalPages - 1) {
        pages.push("ellipsis-end");
      }

      pages.push(totalPages);
    }

    pages.forEach(function (item) {
      if (typeof item === "number") {
        el.pageButtons.appendChild(
          createOpenCoursePaginationButton(item, item, item === state.currentPage, rows)
        );
      } else {
        el.pageButtons.appendChild(createOpenCoursePaginationEllipsis());
      }
    });
  }

  function renderTable(rows) {
    if (!el.tableBody) {
      return;
    }

    const sourceRows = Array.isArray(rows) ? rows : [];
    const total = sourceRows.length;
    const totalPages = Math.max(1, Math.ceil(total / OPEN_COURSE_ROWS_PER_PAGE));
    if (state.currentPage > totalPages) {
      state.currentPage = totalPages;
    }
    if (state.currentPage < 1) {
      state.currentPage = 1;
    }
    const startIndex = (state.currentPage - 1) * OPEN_COURSE_ROWS_PER_PAGE;
    const endIndex = startIndex + OPEN_COURSE_ROWS_PER_PAGE;
    const visibleRows = sourceRows.slice(startIndex, endIndex);

    if (!visibleRows.length) {
      el.tableBody.innerHTML =
        '<tr><td colspan="8" class="px-5 py-8 text-center text-sm text-[#617289]">Chưa có dữ liệu mở môn cho bộ lọc hiện tại.</td></tr>';
    } else {
      const limitInfo = getEffectiveRegistrationLimit();
      const registrationClosed = Boolean(
        limitInfo.is_registration_closed ||
        String(limitInfo.registration_status || "").trim().toLowerCase() === "closed" ||
        Boolean(limitInfo.registration_closed_by_time)
      );
      const registrationCloseReason = String(limitInfo.registration_close_reason || "").trim();
      const lockState = getRegistrationActionLockState();
      const actionLocked = Boolean(lockState.isLocked);
      const html = visibleRows
        .map(function (row) {
          const rowType = String(row.row_type || "opened_class").trim();
          const totalCapacity = Number.parseInt(row.total_capacity, 10) || 0;
          const totalEnrolled = Number.parseInt(row.total_enrolled, 10) || 0;
          const wishlistCount = Number.parseInt(row.wishlist_registered_count, 10) || 0;
          const classesCount = Number.parseInt(row.classes_count, 10) || 0;

          let statusClass = "bg-slate-200 text-slate-700";
          let statusLabel = "";
          let statusTitle = "";
          let statusMessage = "";
          let statusStackClass = "open-course-status-stack flex items-center gap-2";
          let statusBadgeTextClass = "uppercase tracking-wider";
          let statusMessageClass =
            "open-course-status-message m-0 inline-flex items-center text-[11px] leading-5 text-[#617289] dark:text-[#97a5b6]";
          let classesText = "";
          let quantityCellHtml = "";
          let scheduleText = "";
          let actionsHtml = "";

          if (rowType === "wishlist") {
            classesText = "--";
            statusClass = "bg-amber-100 text-amber-700";
            statusLabel =
              '<span class="material-symbols-outlined" aria-hidden="true">hourglass_empty</span>';
            statusTitle = "Môn sinh viên gửi nguyện vọng mở lớp";
            statusMessage = "";
            statusStackClass = "open-course-status-stack flex flex-col items-start gap-1";
            statusBadgeTextClass = "tracking-normal";
            statusMessageClass =
              "open-course-status-message m-0 text-[11px] leading-4 text-[#617289] dark:text-[#97a5b6]";
            quantityCellHtml =
              '<p class="text-xs font-bold mt-1.5">' +
              formatNumber(wishlistCount) +
              " SV" +
              "</p>";
            scheduleText = "Chưa xếp lịch";

            const canApprove = !actionLocked;
            actionsHtml =
              '<button type="button" class="open-course-students-btn p-1 text-[#617289] hover:text-primary transition-colors" data-subject-id="' +
              escapeHtml(row.subject_id) +
              '" aria-label="Xem danh sách sinh viên đăng ký nguyện vọng">' +
              '<span class="material-symbols-outlined text-[18px]">group</span>' +
              "</button>" +
              (canApprove
                ? '<button type="button" class="open-course-reject-wishlist-btn p-1 text-[#617289] hover:text-red-500 transition-colors" data-subject-id="' +
                  escapeHtml(row.subject_id) +
                  '" aria-label="Không mở lớp">' +
                  '<span class="material-symbols-outlined text-[18px]">delete</span>' +
                  "</button>" +
                  '<button type="button" class="open-course-approve-wishlist-btn inline-flex items-center gap-1 rounded-md bg-amber-200 px-2 py-0.5 text-[10px] font-semibold text-amber-900 hover:opacity-90 transition-opacity" data-subject-id="' +
                  escapeHtml(row.subject_id) +
                  '" aria-label="Duyệt mở lớp">' +
                  '<span class="material-symbols-outlined text-[15px]">how_to_reg</span>' +
                  "Duyệt" +
                  "</button>"
                : "");
          } else {
            classesText = formatNumber(classesCount);
            const currentStudents = Number.parseInt(row.current_students, 10) || totalEnrolled;
            const maxStudents = Number.parseInt(row.max_students, 10) || totalCapacity;
            const capacityState = resolveStudentCapacityState(currentStudents, maxStudents);
            const sectionStatus = String(row.status || "").trim().toLowerCase();
            if (sectionStatus === "closed") {
              statusClass = "bg-slate-300 text-slate-700";
              statusLabel =
                '<span class="material-symbols-outlined" aria-hidden="true">lock</span>';
              statusMessage = "";
            } else {
              statusClass = capacityState.badgeClass;
              statusLabel =
                '<span class="material-symbols-outlined" aria-hidden="true">lock_open</span>';
              statusMessage = capacityState.fullText || "";
            }
            quantityCellHtml =
              '<div class="w-full bg-slate-100 h-1.5 rounded-full overflow-hidden mt-1 max-w-[120px]">' +
              '<div class="' +
              capacityState.barClass +
              ' h-full rounded-full" style="width: ' +
              capacityState.percent +
              '%"></div>' +
              "</div>" +
              '<p class="text-xs font-bold mt-1.5">' +
              formatNumber(capacityState.current) +
              " / " +
              formatNumber(capacityState.max) +
              "</p>";
            if (capacityState.fullText) {
              quantityCellHtml +=
                '<p class="text-[11px] font-semibold text-red-600 dark:text-red-400 mt-1">' +
                capacityState.fullText +
                "</p>";
            }
            scheduleText = formatRegistrationStudentsScheduleText(row.schedule_preview) || "Chưa xếp lịch";
            actionsHtml =
              '<button type="button" class="open-course-students-btn p-1 text-[#617289] hover:text-primary transition-colors" data-subject-id="' +
              escapeHtml(row.subject_id) +
              '" aria-label="Xem danh sách sinh viên đăng ký">' +
              '<span class="material-symbols-outlined text-[18px]">group</span>' +
              "</button>";
            const actionAttrs = actionLocked
              ? ' disabled title="' + escapeHtml(lockState.reason) + '" aria-disabled="true"'
              : "";
            const actionClass = actionLocked ? " opacity-50 cursor-not-allowed" : "";
            actionsHtml +=
              '<button type="button" class="open-course-edit-btn p-1 text-[#617289] hover:text-primary transition-colors' + actionClass + '" data-subject-id="' +
              escapeHtml(row.subject_id) +
              '" aria-label="Chỉnh sửa mở lớp"' + actionAttrs + ">" +
              '<span class="material-symbols-outlined text-[18px]">edit_square</span>' +
              "</button>" +
              '<button type="button" class="open-course-delete-btn p-1 text-[#617289] hover:text-red-500 transition-colors' + actionClass + '" data-subject-id="' +
              escapeHtml(row.subject_id) +
              '" aria-label="Xóa lớp mở"' + actionAttrs + ">" +
              '<span class="material-symbols-outlined text-[18px]">delete</span>' +
              "</button>";
          }

          if (registrationClosed && rowType !== "wishlist") {
            statusClass = "bg-slate-300 text-slate-700";
            statusLabel =
              '<span class="material-symbols-outlined" aria-hidden="true">lock</span>';
            statusMessage = "";
          }

          return (
            '<tr class="' +
            (rowType === "wishlist"
              ? "open-course-row-wishlist hover:bg-gray-50 dark:hover:bg-gray-800 transition"
              : "hover:bg-gray-50 dark:hover:bg-gray-800 transition") +
            '">' +
            '<td class="px-5 py-4 font-semibold text-primary">' +
            escapeHtml(row.subject_code) +
            "</td>" +
            '<td class="px-5 py-4">' +
            escapeHtml(row.subject_name) +
            "</td>" +
            '<td class="px-5 py-4 text-center">' +
            escapeHtml(row.credits) +
            "</td>" +
            '<td class="px-5 py-4 text-center">' +
            classesText +
            "</td>" +
            '<td class="px-8 py-5">' +
            quantityCellHtml +
            "</td>" +
            '<td class="px-4 py-4 text-xs">' +
            escapeHtml(scheduleText) +
            "</td>" +
            '<td class="px-5 py-4 align-middle">' +
            '<div class="' +
            statusStackClass +
            '">' +
            '<span class="' +
            statusClass +
            " " +
            statusBadgeTextClass +
            ' open-course-status-badge inline-flex h-6 items-center justify-center rounded-full px-3 text-[10px] font-bold leading-none"' +
            (statusTitle ? ' title="' + escapeHtml(statusTitle) + '"' : "") +
            ">" +
            statusLabel +
            "</span>" +
            (statusMessage
              ? '<p class="' +
                statusMessageClass +
                '">' +
                escapeHtml(statusMessage) +
                "</p>"
              : "") +
            "</div>" +
            "</td>" +
            '<td class="px-5 py-4 text-right">' +
            '<div class="flex justify-end items-center gap-1.5">' +
            actionsHtml +
            "</div>" +
            "</td>" +
            "</tr>"
          );
        })
        .join("");
      el.tableBody.innerHTML = html;
    }

    const visibleCount = visibleRows.length;
    const startLabel = visibleCount ? startIndex + 1 : 0;
    const endLabel = visibleCount ? startIndex + visibleCount : 0;
    if (el.rangeLabel) {
      el.rangeLabel.textContent = visibleCount ? startLabel + " - " + endLabel : "0 - 0";
    }
    if (el.totalLabel) {
      el.totalLabel.textContent = String(total);
    }
    renderTablePagination(totalPages, sourceRows);
  }

  function resetDashboardUiToEmptyState() {
    renderStats({
      total_open_subjects: 0,
      total_enrolled: 0,
      total_classes: 0,
      total_capacity: 0,
    });
    state.currentPage = 1;
    renderRepository([]);
    renderTable([]);
  }

  function renderFromState() {
    if (!state.payload) {
      return;
    }

    const effectiveSections = getEffectiveSections();
    const effectiveRows = rebuildRowsFromSections(state.payload || {}, effectiveSections);
    const effectiveStats = rebuildStatsFromSections(effectiveSections);
    const effectiveLimit = getEffectiveRegistrationLimit();

    renderStats(effectiveStats);
    renderRegistrationLimit(effectiveLimit);
    const filteredSubjects = getRepositorySubjects();
    renderRepository(filteredSubjects);
    renderTable(effectiveRows);

    if (state.selectedSubjectId) {
      const stillExists = (state.payload.repository_subjects || []).some(function (subject) {
        return subject.id === state.selectedSubjectId;
      });
      if (!stillExists) {
        state.selectedSubjectId = null;
        state.drawerMode = "create";
        state.editingSections = [];
        state.draftGroupDetails = [];
        if (el.drawerCourseName) {
          el.drawerCourseName.value = "";
        }
      }
    }

    renderDrawerGroupDetails();
    releaseHydration();
  }

  function setSelectedSubject(subjectId) {
    state.selectedSubjectId = Number.parseInt(subjectId, 10) || null;

    const selectedSubject = getSelectedSubject();

    if (el.drawerCourseName) {
      if (selectedSubject) {
        el.drawerCourseName.value =
          String(selectedSubject.subject_code || "") + " - " + String(selectedSubject.subject_name || "");
      } else {
        el.drawerCourseName.value = "";
      }
    }

    renderRepository(getRepositorySubjects());
    renderDrawerGroupDetails();
  }

  function updateDrawerConfirmLabel() {
    if (!el.confirmOpenBtn) {
      return;
    }
    if (state.drawerMode === "approve_wishlist") {
      el.confirmOpenBtn.textContent = "Duyệt mở lớp";
      return;
    }
    if (state.drawerMode === "edit") {
      el.confirmOpenBtn.textContent = "Lưu thay đổi";
      return;
    }
    el.confirmOpenBtn.textContent = "Xác nhận mở môn";
  }

  function openDrawer() {
    if (!el.overlay || !el.drawer) {
      return;
    }
    updateDrawerConfirmLabel();
    el.overlay.classList.remove("opacity-0", "invisible");
    el.overlay.classList.add("opacity-100", "visible");
    el.drawer.classList.remove("translate-x-full");
    el.drawer.classList.add("translate-x-0");
    document.body.classList.add("overflow-hidden");
    if (el.mainContent) {
      el.mainContent.setAttribute("aria-hidden", "true");
    }
  }

  function closeDrawer() {
    if (!el.overlay || !el.drawer) {
      return;
    }
    el.overlay.classList.remove("opacity-100", "visible");
    el.overlay.classList.add("opacity-0", "invisible");
    el.drawer.classList.remove("translate-x-0");
    el.drawer.classList.add("translate-x-full");
    document.body.classList.remove("overflow-hidden");
    if (el.mainContent) {
      el.mainContent.removeAttribute("aria-hidden");
    }
  }

  function clearAcademicYearError() {
    if (!el.academicYearError) {
      return;
    }
    el.academicYearError.textContent = "";
    el.academicYearError.classList.add("hidden");
    if (el.academicYearInput) {
      el.academicYearInput.classList.remove("ring-2", "ring-red-400");
    }
  }

  function showAcademicYearError(message) {
    if (el.academicYearError) {
      el.academicYearError.textContent = message || "Niên khóa không hợp lệ.";
      el.academicYearError.classList.remove("hidden");
    }
    if (el.academicYearInput) {
      el.academicYearInput.classList.add("ring-2", "ring-red-400");
      el.academicYearInput.focus();
    }
  }

  function openAcademicYearModal() {
    if (!el.academicYearModal) {
      return;
    }
    clearAcademicYearError();
    const selectedValue = String(el.academicYear ? el.academicYear.value : "").trim();
    const currentValue = selectedValue || String((state.payload && state.payload.filters && state.payload.filters.default_academic_year) || "").trim();
    if (el.academicYearInput) {
      el.academicYearInput.value = currentValue;
    }
    el.academicYearModal.classList.remove("hidden");
    el.academicYearModal.classList.add("flex");
    document.body.classList.add("overflow-hidden");
    window.setTimeout(function () {
      if (el.academicYearInput) {
        el.academicYearInput.focus();
        el.academicYearInput.select();
      }
    }, 0);
  }

  function closeAcademicYearModal() {
    if (!el.academicYearModal) {
      return;
    }
    el.academicYearModal.classList.add("hidden");
    el.academicYearModal.classList.remove("flex");
    document.body.classList.remove("overflow-hidden");
    clearAcademicYearError();
  }

  function buildDashboardUrl() {
    const url = new URL(endpoints.dashboard, window.location.origin);

    const persisted = state.persistedFilters || {};
    const termContext = getSystemTermContext();
    const academicYear =
      String(el.academicYear ? el.academicYear.value : "").trim() ||
      String(persisted.academic_year || "").trim() ||
      termContext.academic_year;
    const semester =
      parseSemesterValue(el.semester ? el.semester.value : "") ||
      parseSemesterValue(String(persisted.semester || "").trim()) ||
      termContext.semester;
    const cohort =
      String(el.cohort ? el.cohort.value : "").trim() ||
      String(persisted.cohort || "").trim();

    if (academicYear) {
      url.searchParams.set("academic_year", academicYear);
    }
    if (semester > 0) {
      url.searchParams.set("semester", String(semester));
    }
    if (cohort) {
      url.searchParams.set("cohort", cohort);
    }

    persistFilters();
    return url.toString();
  }

  async function fetchDashboard() {
    if (state.requestController) {
      state.requestController.abort();
    }

    state.requestController = new AbortController();
    state.activeRequestId += 1;
    const requestId = state.activeRequestId;

    setPanelBusy(el.repositoryList, true);
    setPanelBusy(el.tableBody, true);

    try {
      const response = await fetch(buildDashboardUrl(), {
        method: "GET",
        credentials: "same-origin",
        signal: state.requestController.signal,
        headers: {
          Accept: "application/json",
        },
      });

      if (!response.ok) {
        throw new Error("HTTP " + response.status);
      }

      const payload = await response.json();
      if (requestId !== state.activeRequestId) {
        return;
      }

      state.payload = payload;
      initDraftFromPayload(payload);
      const changedFilters = initDynamicFilters(payload);
      if (changedFilters && !state.autoAppliedDefaultFilters) {
        state.autoAppliedDefaultFilters = true;
        fetchDashboard();
        return;
      }
      const restoredDraft = restoreDraftSnapshotIfPossible();
      renderFromState();
      if (restoredDraft && state.draft && !hasPendingDraftChanges()) {
        state.draft.dirty = false;
        clearPersistedDraft();
      }
    } catch (error) {
      if (error.name === "AbortError") {
        return;
      }
      console.error("Không thể tải bảng điều khiển mở môn học", error);
    } finally {
      if (requestId === state.activeRequestId) {
        setPanelBusy(el.repositoryList, false);
        setPanelBusy(el.tableBody, false);
        releaseHydration();
      }
    }
  }

  async function createAcademicYear() {
    if (!endpoints.academicYears) {
      return;
    }

    const validation = validateAcademicYearInput(el.academicYearInput ? el.academicYearInput.value : "");
    if (!validation.ok) {
      showAcademicYearError(validation.error);
      return;
    }

    clearAcademicYearError();
    if (el.submitAcademicYearBtn) {
      el.submitAcademicYearBtn.disabled = true;
      el.submitAcademicYearBtn.classList.add("opacity-70", "cursor-not-allowed");
    }

    try {
      const response = await fetch(endpoints.academicYears, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify({ academic_year: validation.value }),
      });
      const data = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        throw new Error(data.error || "Không thể lưu niên khóa.");
      }

      closeAcademicYearModal();
      if (el.academicYear) {
        el.academicYear.value = validation.value;
      }
      state.autoAppliedDefaultFilters = true;
      await fetchDashboard();
      if (el.academicYear) {
        el.academicYear.value = validation.value;
      }
    } catch (error) {
      showAcademicYearError(error.message || "Không thể lưu niên khóa.");
    } finally {
      if (el.submitAcademicYearBtn) {
        el.submitAcademicYearBtn.disabled = false;
        el.submitAcademicYearBtn.classList.remove("opacity-70", "cursor-not-allowed");
      }
    }
  }

  function ensureDraftRegistrationLimit() {
    if (!state.draft) {
      state.draft = {
        baseSections: [],
        sections: [],
        registration_limit: {},
        dirty: false,
      };
    }
    if (!state.draft.registration_limit) {
      state.draft.registration_limit = cloneJson((state.payload && state.payload.registration_limit) || {}) || {};
    }
    return state.draft.registration_limit;
  }

  async function saveRegistrationLimit() {
    const termContext = getSystemTermContext();
    const academicYear = String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
    const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester;
    const cohort = String(el.cohort ? el.cohort.value : "").trim();
    const minCredits = Number.parseInt(el.minCreditsInput ? el.minCreditsInput.value : "", 10);
    const maxCredits = Number.parseInt(el.maxCreditsInput ? el.maxCreditsInput.value : "", 10) || 0;

    if (!academicYear) {
      window.alert("Chưa xác định được niên khóa hệ thống.");
      return;
    }
    if (semester <= 0) {
      window.alert("Chưa xác định được học kỳ hệ thống.");
      return;
    }
    if (!cohort) {
      window.alert("Vui lòng chọn lớp/khóa trước khi lưu cấu hình tín chỉ.");
      return;
    }
    if (!Number.isFinite(minCredits) || minCredits < 0) {
      window.alert("Số tín chỉ tối thiểu không được âm.");
      if (el.minCreditsInput && typeof el.minCreditsInput.focus === "function") {
        el.minCreditsInput.focus();
      }
      return;
    }
    if (maxCredits <= 0) {
      window.alert("Số tín chỉ tối đa phải lớn hơn 0.");
      if (el.maxCreditsInput && typeof el.maxCreditsInput.focus === "function") {
        el.maxCreditsInput.focus();
      }
      return;
    }
    if (maxCredits > 60) {
      window.alert("Số tín chỉ tối đa không được vượt quá 60.");
      if (el.maxCreditsInput && typeof el.maxCreditsInput.focus === "function") {
        el.maxCreditsInput.focus();
      }
      return;
    }
    if (minCredits > maxCredits) {
      window.alert("Số tín chỉ tối thiểu không được lớn hơn tối đa.");
      if (el.minCreditsInput && typeof el.minCreditsInput.focus === "function") {
        el.minCreditsInput.focus();
      }
      return;
    }

    const draftLimit = ensureDraftRegistrationLimit();
    draftLimit.academic_year = academicYear;
    draftLimit.semester = semester;
    draftLimit.cohort = cohort;
    draftLimit.min_credits = minCredits;
    draftLimit.max_credits = maxCredits;
    if (!String(draftLimit.registration_status || "").trim()) {
      draftLimit.registration_status = "open";
    }
    markDraftDirty();
    renderFromState();
    window.alert("Đã lưu tạm trên giao diện. Bấm Lưu để áp dụng cho sinh viên.");
  }

  async function toggleRegistrationStatusForCurrentTerm() {
    const limitInfo = getEffectiveRegistrationLimit();
    const alreadyClosed = Boolean(
      limitInfo.is_registration_closed ||
      String(limitInfo.registration_status || "").trim().toLowerCase() === "closed"
    );
    const closedByTime = Boolean(limitInfo.registration_closed_by_time);
    if (closedByTime) {
      window.alert(String(limitInfo.registration_close_reason || "Đăng ký đã đóng."));
      return;
    }
    if (!endpoints.registrationLimit) {
      window.alert("Không tìm thấy endpoint cập nhật trạng thái đăng ký.");
      return;
    }

    const termContext = getSystemTermContext();
    const academicYear = String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
    const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester;
    const cohort = String(el.cohort ? el.cohort.value : "").trim();
    if (!academicYear || semester <= 0 || !cohort) {
      window.alert("Vui lòng chọn đầy đủ năm học, học kỳ và lớp/khóa.");
      return;
    }

    const action = alreadyClosed ? "reopen_registration" : "close_registration";
    if (el.closeRegistrationBtn) {
      el.closeRegistrationBtn.disabled = true;
      el.closeRegistrationBtn.classList.add("opacity-60", "cursor-not-allowed");
    }
    try {
      const response = await fetch(endpoints.registrationLimit, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify({
          action: action,
          academic_year: academicYear,
          semester: semester,
          cohort: cohort,
        }),
      });
      const data = await response.json().catch(function () { return {}; });
      if (!response.ok) {
        throw new Error(data.error || "Không thể cập nhật trạng thái đăng ký.");
      }

      const savedLimit = (data && data.registration_limit) || {};
      if (state.payload) {
        state.payload.registration_limit = cloneJson(savedLimit) || {};
      }
      const draftLimit = ensureDraftRegistrationLimit();
      draftLimit.academic_year = String(savedLimit.academic_year || academicYear);
      draftLimit.semester = Number.parseInt(savedLimit.semester, 10) || semester;
      draftLimit.cohort = String(savedLimit.cohort || cohort);
      draftLimit.min_credits = Math.max(0, Number.parseInt(savedLimit.min_credits, 10) || Number.parseInt(draftLimit.min_credits, 10) || 0);
      draftLimit.max_credits = Number.parseInt(savedLimit.max_credits, 10) || Number.parseInt(draftLimit.max_credits, 10) || 19;
      draftLimit.registration_status = String(savedLimit.registration_status || (action === "close_registration" ? "closed" : "open")).trim().toLowerCase();
      draftLimit.is_registration_closed = Boolean(savedLimit.is_registration_closed || draftLimit.registration_status === "closed");
      draftLimit.registration_closed_by_time = Boolean(savedLimit.registration_closed_by_time);
      draftLimit.registration_close_reason = String(savedLimit.registration_close_reason || "");

      if (state.draft && !state.draft.dirty) {
        clearPersistedDraft();
      } else {
        persistDraftSnapshot();
      }

      renderFromState();
    } catch (error) {
      window.alert(error.message || "Không thể cập nhật trạng thái đăng ký.");
    } finally {
      if (el.closeRegistrationBtn) {
        el.closeRegistrationBtn.disabled = false;
        el.closeRegistrationBtn.classList.remove("opacity-60", "cursor-not-allowed");
      }
    }
  }

  function isSectionChanged(baseSection, draftSection) {
    if (!baseSection || !draftSection) return false;
    const compareKeys = ["capacity", "room", "schedule_text", "status", "instructor_name"];
    return compareKeys.some(function (key) {
      return String(baseSection[key] || "") !== String(draftSection[key] || "");
    });
  }

  function hasPendingDraftChanges() {
    if (!state.draft) {
      return false;
    }

    const baseSections = Array.isArray(state.draft.baseSections) ? state.draft.baseSections : [];
    const draftSections = Array.isArray(state.draft.sections) ? state.draft.sections : [];
    const baseById = new Map(
      baseSections
        .map(function (item) {
          return [Number.parseInt(item.id, 10) || 0, item];
        })
        .filter(function (item) {
          return item[0] > 0;
        })
    );
    const draftPersistedIds = new Set();
    let hasCreates = false;
    let hasUpdates = false;

    draftSections.forEach(function (item) {
      const id = Number.parseInt(item.id, 10) || 0;
      if (id > 0) {
        draftPersistedIds.add(id);
        const baseItem = baseById.get(id);
        if (baseItem && isSectionChanged(baseItem, item)) {
          hasUpdates = true;
        }
      } else {
        hasCreates = true;
      }
    });

    let hasDeletes = false;
    baseById.forEach(function (_item, id) {
      if (!draftPersistedIds.has(id)) {
        hasDeletes = true;
      }
    });

    const currentLimit = ((state.payload || {}).registration_limit || {});
    const currentMinCredits = Number.parseInt(currentLimit.min_credits, 10) || 0;
    const currentMaxCredits = Number.parseInt(currentLimit.max_credits, 10) || 0;
    const inputMinCredits = Number.parseInt(el.minCreditsInput ? el.minCreditsInput.value : "", 10);
    const inputMaxCredits = Number.parseInt(el.maxCreditsInput ? el.maxCreditsInput.value : "", 10) || 0;
    const normalizedInputMinCredits = Number.isFinite(inputMinCredits) ? Math.max(0, inputMinCredits) : currentMinCredits;
    const hasLimitCreditChange = (
      (inputMaxCredits > 0 && inputMaxCredits !== currentMaxCredits)
      || normalizedInputMinCredits !== currentMinCredits
    );

    const draftLimit = ensureDraftRegistrationLimit();
    const currentStatus = String(currentLimit.registration_status || "open").trim().toLowerCase();
    const draftStatus = String(draftLimit.registration_status || "open").trim().toLowerCase();
    const hasLimitStatusChange = draftStatus !== currentStatus;

    return Boolean(hasCreates || hasUpdates || hasDeletes || hasLimitCreditChange || hasLimitStatusChange);
  }

  async function commitDraftChanges() {
    const readOnlyState = getTermReadOnlyState();
    if (readOnlyState.isReadOnly) {
      window.alert(readOnlyState.reason);
      return;
    }
    if (!hasPendingDraftChanges()) {
      window.alert("Đang ở chế độ chỉnh sửa. Hãy thay đổi dữ liệu trước khi công bố.");
      return;
    }
    if (state.draft && !state.draft.dirty) {
      markDraftDirty();
    }
    if (!endpoints.sections || !endpoints.registrationLimit) {
      window.alert("Không tìm thấy endpoint để lưu cấu hình.");
      return;
    }

    const termContext = getSystemTermContext();
    const academicYear = String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
    const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester;
    const cohort = String(el.cohort ? el.cohort.value : "").trim();
    const minCredits = Number.parseInt(el.minCreditsInput ? el.minCreditsInput.value : "", 10);
    const maxCredits = Number.parseInt(el.maxCreditsInput ? el.maxCreditsInput.value : "", 10) || 0;
    if (!academicYear || semester <= 0 || !cohort) {
      window.alert("Vui lòng chọn đầy đủ năm học, học kỳ và lớp/khóa.");
      return;
    }
    if (!Number.isFinite(minCredits) || minCredits < 0 || minCredits > 60) {
      window.alert("Tín chỉ tối thiểu phải trong khoảng 0-60.");
      return;
    }
    if (maxCredits <= 0 || maxCredits > 60) {
      window.alert("Tín chỉ tối đa phải trong khoảng 1-60.");
      return;
    }
    if (minCredits > maxCredits) {
      window.alert("Tín chỉ tối thiểu không được lớn hơn tín chỉ tối đa.");
      return;
    }

    const draftLimit = ensureDraftRegistrationLimit();
    draftLimit.min_credits = minCredits;
    draftLimit.max_credits = maxCredits;
    draftLimit.registration_status = String(draftLimit.registration_status || "open").trim().toLowerCase() === "closed"
      ? "closed"
      : "open";

    if (el.saveMaxCreditsBtn) {
      el.saveMaxCreditsBtn.disabled = true;
      el.saveMaxCreditsBtn.classList.add("opacity-70", "cursor-not-allowed");
    }

    try {
      const csrfToken = getCookie("csrftoken");
      const baseSections = Array.isArray(state.draft.baseSections) ? state.draft.baseSections : [];
      const draftSections = Array.isArray(state.draft.sections) ? state.draft.sections : [];
      const baseById = new Map(
        baseSections
          .map(function (item) {
            return [Number.parseInt(item.id, 10) || 0, item];
          })
          .filter(function (item) {
            return item[0] > 0;
          })
      );
      const draftPersistedIds = new Set();
      const toCreate = [];
      const toUpdate = [];

      draftSections.forEach(function (item) {
        const id = Number.parseInt(item.id, 10) || 0;
        if (id > 0) {
          draftPersistedIds.add(id);
          const baseItem = baseById.get(id);
          if (baseItem && isSectionChanged(baseItem, item)) {
            toUpdate.push(item);
          }
          return;
        }
        toCreate.push(item);
      });

      const toDelete = [];
      baseById.forEach(function (_item, id) {
        if (!draftPersistedIds.has(id)) {
          toDelete.push(id);
        }
      });
      const previewCreatedCount = toCreate.length;
      const previewUpdatedCount = toUpdate.length;
      const previewDeletedCount = toDelete.length;
      const shouldPublish = await showPublishDecisionModal(
        previewCreatedCount,
        previewUpdatedCount,
        previewDeletedCount
      );
      if (!shouldPublish) {
        initDraftFromPayload(state.payload || {});
        clearPersistedDraft();
        renderFromState();
        updatePublishButtonMode();
        return;
      }

      let updatedCount = 0;
      let createdCount = 0;
      let deletedCount = 0;

      for (const item of toUpdate) {
        const updateUrl = buildSectionDetailUrl(item.id);
        if (!updateUrl) continue;
        const response = await fetch(updateUrl, {
          method: "PUT",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
            Accept: "application/json",
          },
          body: JSON.stringify({
            capacity: Math.max(1, Number.parseInt(item.capacity, 10) || 40),
            room: String(item.room || "").trim(),
            schedule_text: String(item.schedule_text || "").trim(),
            status: String(item.status || "open").trim().toLowerCase() === "closed" ? "closed" : "open",
          }),
        });
        if (!response.ok) {
          const data = await response.json().catch(function () { return {}; });
          throw new Error(data.error || "Không thể cập nhật lớp mở.");
        }
        updatedCount += 1;
      }

      for (const item of toCreate) {
        const response = await fetch(endpoints.sections, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
            Accept: "application/json",
          },
          body: JSON.stringify({
            subject_id: Number.parseInt(item.subject_id, 10) || 0,
            academic_year: academicYear,
            semester: semester,
            cohort: cohort,
            group_count: 1,
            capacity: Math.max(1, Number.parseInt(item.capacity, 10) || 40),
            room: String(item.room || "").trim(),
            schedule_text: String(item.schedule_text || "").trim(),
            status: "open",
          }),
        });
        if (!response.ok) {
          const data = await response.json().catch(function () { return {}; });
          throw new Error(data.error || "Không thể tạo lớp mở mới.");
        }
        const data = await response.json().catch(function () { return {}; });
        if (data && data.created === false) {
          // Đã có lớp dùng chung theo mã môn trong kỳ/lớp hiện tại.
          continue;
        }
        createdCount += 1;
      }

      for (const sectionId of toDelete) {
        const deleteUrl = buildSectionDetailUrl(sectionId);
        if (!deleteUrl) continue;
        const response = await fetch(deleteUrl, {
          method: "DELETE",
          credentials: "same-origin",
          headers: {
            "X-CSRFToken": csrfToken,
            Accept: "application/json",
          },
        });
        if (!response.ok) {
          const data = await response.json().catch(function () { return {}; });
          throw new Error(data.error || "Không thể xóa lớp mở.");
        }
        deletedCount += 1;
      }

      const saveLimitResponse = await fetch(endpoints.registrationLimit, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          Accept: "application/json",
        },
        body: JSON.stringify({
          academic_year: academicYear,
          semester: semester,
          cohort: cohort,
          min_credits: minCredits,
          max_credits: maxCredits,
        }),
      });
      if (!saveLimitResponse.ok) {
        const data = await saveLimitResponse.json().catch(function () { return {}; });
        throw new Error(data.error || "Không thể lưu giới hạn tín chỉ.");
      }

      const currentStatus = String(((state.payload || {}).registration_limit || {}).registration_status || "open")
        .trim()
        .toLowerCase();
      if (draftLimit.registration_status !== currentStatus) {
        const response = await fetch(endpoints.registrationLimit, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
            Accept: "application/json",
          },
          body: JSON.stringify({
            action: draftLimit.registration_status === "closed" ? "close_registration" : "reopen_registration",
            academic_year: academicYear,
            semester: semester,
            cohort: cohort,
          }),
        });
        if (!response.ok) {
          const data = await response.json().catch(function () { return {}; });
          throw new Error(data.error || "Không thể cập nhật trạng thái đăng ký.");
        }
      }

      clearPersistedDraft();
      await fetchDashboard();
      try {
        window.localStorage.setItem("subjectRegistrationSyncSignal", String(Date.now()));
      } catch (_error) {
        // Bỏ qua lỗi storage để không ảnh hưởng flow lưu.
      }
    } catch (error) {
      window.alert(error.message || "Không thể lưu cấu hình.");
    } finally {
      if (el.saveMaxCreditsBtn) {
        el.saveMaxCreditsBtn.disabled = false;
        el.saveMaxCreditsBtn.classList.remove("opacity-70", "cursor-not-allowed");
      }
    }
  }

  async function reviewWishlist(subjectId, action, options) {
    const readOnlyState = getTermReadOnlyState();
    if (readOnlyState.isReadOnly) {
      throw new Error(readOnlyState.reason);
    }
    const normalizedSubjectId = Number.parseInt(subjectId, 10) || 0;
    if (normalizedSubjectId <= 0 || !endpoints.wishlistReview) {
      throw new Error("Không thể xử lý xét duyệt nguyện vọng.");
    }

    const termContext = getSystemTermContext();
    const academicYear =
      String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
    const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester;
    const cohort = String(el.cohort ? el.cohort.value : "").trim();
    if (!academicYear || semester <= 0 || !cohort) {
      throw new Error("Vui lòng chọn đầy đủ năm học, học kỳ và lớp/khóa.");
    }

    const payload = {
      subject_id: normalizedSubjectId,
      action: action,
      academic_year: academicYear,
      semester: semester,
      cohort: cohort,
    };

    if (options && Array.isArray(options.group_details) && options.group_details.length) {
      payload.group_details = options.group_details;
      payload.group_count = options.group_details.length;
    }

    const response = await fetch(endpoints.wishlistReview, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
    });
    const data = await response.json().catch(function () { return {}; });
    if (!response.ok) {
      throw new Error(data.error || "Xét duyệt nguyện vọng thất bại.");
    }
    return data;
  }

  async function createOpenCourseSections() {
    const readOnlyState = getTermReadOnlyState();
    if (readOnlyState.isReadOnly) {
      window.alert(readOnlyState.reason);
      return;
    }
    if (!state.selectedSubjectId) {
      window.alert("Vui lòng chọn môn học trong kho trước khi mở lớp.");
      return;
    }

    const groupCount = Math.max(1, Math.min(20, Number.parseInt(el.groupCountInput ? el.groupCountInput.value : "1", 10) || 1));
    if (el.groupCountInput) {
      el.groupCountInput.value = String(groupCount);
    }

    const groupDetails = [];
    clearGroupValidationState();

    if (el.groupDetails) {
      const cards = el.groupDetails.children;
      let hasValidationError = false;

      for (let i = 0; i < cards.length; i += 1) {
        const card = cards[i];
        const capacityInput = card.querySelector('[data-group-field="capacity"]');
        const roomInput = card.querySelector('[data-group-field="room"]');
        const scheduleInput = card.querySelector('[data-group-field="schedule_text"]');

        const capacityValue = Number.parseInt(capacityInput ? capacityInput.value : "0", 10) || 0;
        const roomValue = String(roomInput ? roomInput.value : "").trim();
        const scheduleValue = String(scheduleInput ? scheduleInput.value : "").trim();

        if (capacityValue <= 0) {
          markInvalidField(capacityInput, "Sức chứa phải lớn hơn 0.");
          hasValidationError = true;
        }
        // Room/schedule are optional at open step; admins may complete them later.

        groupDetails.push({
          section_id: Number.parseInt(card.dataset.sectionId || "0", 10) || null,
          capacity: Math.max(1, capacityValue || 40),
          room: roomValue,
          schedule_text: scheduleValue,
        });
      }

      if (hasValidationError) {
        const firstInvalid = el.groupDetails.querySelector("[data-invalid='true']");
        if (firstInvalid && typeof firstInvalid.focus === "function") {
          firstInvalid.focus();
        }
        return;
      }
    }

    if (state.drawerMode === "approve_wishlist") {
      if (el.confirmOpenBtn) {
        el.confirmOpenBtn.disabled = true;
        el.confirmOpenBtn.classList.add("opacity-70", "cursor-not-allowed");
      }
      try {
        const normalizedGroupDetails = groupDetails.slice(0, groupCount).map(function (item) {
          return {
            capacity: Math.max(1, Number.parseInt(item.capacity, 10) || 40),
            room: String(item.room || "").trim(),
            schedule_text: String(item.schedule_text || "").trim(),
          };
        });
        const result = await reviewWishlist(state.selectedSubjectId, "approve_open", {
          group_details: normalizedGroupDetails,
        });
        await fetchDashboard();
        try {
          window.localStorage.setItem("subjectRegistrationSyncSignal", String(Date.now()));
        } catch (_error) {
          // Bỏ qua lỗi storage để không ảnh hưởng flow duyệt.
        }
        closeDrawer();
        resetDrawerCreateMode();
        window.alert(String((result && result.message) || "Đã duyệt mở lớp thành công."));
      } catch (error) {
        window.alert(error.message || "Không thể duyệt mở lớp lúc này.");
      } finally {
        if (el.confirmOpenBtn) {
          el.confirmOpenBtn.disabled = false;
          el.confirmOpenBtn.classList.remove("opacity-70", "cursor-not-allowed");
        }
      }
      return;
    }

    if (state.drawerMode === "edit") {
      function buildEditChangeSummary(existingSections, nextGroupDetails) {
        const changed = {
          groupCount: false,
          capacity: false,
          room: false,
          schedule: false,
        };

        const existingById = new Map();
        existingSections.forEach(function (item) {
          const id = Number.parseInt(item && item.id, 10) || 0;
          if (id !== 0) {
            existingById.set(id, item || {});
          }
        });

        const existingCount = existingSections.length;
        const nextCount = nextGroupDetails.length;
        if (existingCount !== nextCount) {
          changed.groupCount = true;
        }

        nextGroupDetails.forEach(function (detail) {
          const sectionId = Number.parseInt(detail && detail.section_id, 10) || 0;
          if (sectionId === 0) {
            changed.groupCount = true;
            return;
          }
          const prev = existingById.get(sectionId);
          if (!prev) {
            changed.groupCount = true;
            return;
          }

          const prevCapacity = Math.max(1, Number.parseInt(prev.capacity, 10) || 40);
          const nextCapacity = Math.max(1, Number.parseInt(detail.capacity, 10) || 40);
          if (prevCapacity !== nextCapacity) {
            changed.capacity = true;
          }

          const prevRoom = String(prev.room || "").trim();
          const nextRoom = String(detail.room || "").trim();
          if (prevRoom !== nextRoom) {
            changed.room = true;
          }

          const prevSchedule = String(prev.schedule_text || "").trim();
          const nextSchedule = String(detail.schedule_text || "").trim();
          if (prevSchedule !== nextSchedule) {
            changed.schedule = true;
          }
        });

        return changed;
      }

      const existingSectionIds = new Set(
        state.editingSections
          .map(function (item) {
            return Number.parseInt(item.id, 10) || 0;
          })
          .filter(function (value) {
            return value !== 0;
          })
      );
      const keptSectionIds = new Set(
        groupDetails
          .map(function (item) {
            return Number.parseInt(item.section_id, 10) || 0;
          })
          .filter(function (value) {
            return value !== 0;
          })
      );

      const toDelete = [];
      existingSectionIds.forEach(function (sectionId) {
        if (!keptSectionIds.has(sectionId)) {
          toDelete.push(sectionId);
        }
      });

      if (el.confirmOpenBtn) {
        el.confirmOpenBtn.disabled = true;
        el.confirmOpenBtn.classList.add("opacity-70", "cursor-not-allowed");
      }

      try {
        const draftSections = ensureDraftSections();
        const currentSubjectId = Number.parseInt(state.selectedSubjectId, 10) || 0;
        const termContext = getSystemTermContext();
        const academicYear =
          String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
        const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester || 1;
        const selectedSubject = getSelectedSubject() || {};
        let tempSequence = 1;

        for (const detail of groupDetails) {
          const sectionId = Number.parseInt(detail.section_id, 10) || 0;
          if (sectionId !== 0) {
            const target = draftSections.find(function (item) {
              return Number.parseInt(item.id, 10) === sectionId;
            });
            if (target) {
              target.capacity = Math.max(1, Number.parseInt(detail.capacity, 10) || 40);
              target.room = String(detail.room || "").trim();
              target.schedule_text = String(detail.schedule_text || "").trim();
              target.status = "open";
              continue;
            }
          }
          draftSections.push({
            id: state.tempSectionIdSeed--,
            subject_id: currentSubjectId,
            subject_code: String(selectedSubject.subject_code || "").trim(),
            subject_name: String(selectedSubject.subject_name || "").trim(),
            credits: Number.parseInt(selectedSubject.credits, 10) || 0,
            major: String(selectedSubject.major || "").trim(),
            academic_year: academicYear,
            semester: semester,
            class_code: buildDraftClassCode(selectedSubject.subject_code, tempSequence++),
            instructor_name: "",
            capacity: Math.max(1, Number.parseInt(detail.capacity, 10) || 40),
            enrolled_count: 0,
            room: String(detail.room || "").trim(),
            schedule_text: String(detail.schedule_text || "").trim(),
            status: "open",
            registered_count: 0,
            students: [],
          });
        }

        if (toDelete.length) {
          state.draft.sections = draftSections.filter(function (item) {
            const id = Number.parseInt(item.id, 10) || 0;
            return !toDelete.includes(id);
          });
        }

        markDraftDirty();
        renderFromState();

        closeDrawer();
        state.drawerMode = "create";
        state.editingSections = [];
        state.draftGroupDetails = [];
      } catch (error) {
        window.alert(error.message || "Không thể cập nhật lớp mở lúc này.");
      } finally {
        if (el.confirmOpenBtn) {
          el.confirmOpenBtn.disabled = false;
          el.confirmOpenBtn.classList.remove("opacity-70", "cursor-not-allowed");
        }
      }
      return;
    }

    if (el.confirmOpenBtn) {
      el.confirmOpenBtn.disabled = true;
      el.confirmOpenBtn.classList.add("opacity-70", "cursor-not-allowed");
    }

    try {
      const draftSections = ensureDraftSections();
      const subject = getSelectedSubject() || {};
      const termContext = getSystemTermContext();
      const academicYear =
        String(el.academicYear ? el.academicYear.value : "").trim() || termContext.academic_year;
      const semester = parseSemesterValue(el.semester ? el.semester.value : "") || termContext.semester || 1;

      for (let i = 0; i < groupCount; i += 1) {
        const detail = groupDetails[i] || {};
        draftSections.push({
          id: state.tempSectionIdSeed--,
          subject_id: Number.parseInt(state.selectedSubjectId, 10) || 0,
          subject_code: String(subject.subject_code || "").trim(),
          subject_name: String(subject.subject_name || "").trim(),
          credits: Number.parseInt(subject.credits, 10) || 0,
          major: String(subject.major || "").trim(),
          academic_year: academicYear,
          semester: semester,
          class_code: buildDraftClassCode(subject.subject_code, i + 1),
          instructor_name: "",
          capacity: Math.max(1, Number.parseInt(detail.capacity, 10) || 40),
          enrolled_count: 0,
          room: String(detail.room || "").trim(),
          schedule_text: String(detail.schedule_text || "").trim(),
          status: "open",
          registered_count: 0,
          students: [],
        });
      }
      markDraftDirty();
      renderFromState();

      closeDrawer();
    } catch (error) {
      window.alert(error.message || "Không thể mở học phần lúc này.");
    } finally {
      if (el.confirmOpenBtn) {
        el.confirmOpenBtn.disabled = false;
        el.confirmOpenBtn.classList.remove("opacity-70", "cursor-not-allowed");
      }
    }
  }

  async function deleteOpenCourseBySubjectId(subjectId) {
    const readOnlyState = getTermReadOnlyState();
    if (readOnlyState.isReadOnly) {
      window.alert(readOnlyState.reason);
      return;
    }
    const normalizedSubjectId = Number.parseInt(subjectId, 10) || 0;
    if (!normalizedSubjectId) {
      return;
    }

    const sections = getEffectiveSections().filter(function (section) {
      return (Number.parseInt(section.subject_id, 10) || 0) === normalizedSubjectId;
    });

    if (!sections.length) {
      window.alert("Môn này chưa có lớp mở để xóa.");
      return;
    }

    const confirmed = window.confirm("Bạn có chắc muốn xóa tất cả lớp mở của môn này?");
    if (!confirmed) {
      return;
    }

    const draftSections = ensureDraftSections();
    state.draft.sections = draftSections.filter(function (section) {
      return (Number.parseInt(section.subject_id, 10) || 0) !== normalizedSubjectId;
    });
    markDraftDirty();
    renderFromState();
  }

  function debounce(fn, waitMs) {
    let timer = null;
    return function () {
      const args = arguments;
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        fn.apply(null, args);
      }, waitMs);
    };
  }

  function bindEvents() {
    const debouncedRepositoryRender = debounce(function () {
      renderRepository(getRepositorySubjects());
    }, 150);

    if (el.repositorySearch) {
      el.repositorySearch.addEventListener("input", function () {
        persistFilters();
        debouncedRepositoryRender();
      });
    }

    [el.repositoryMajor, el.repositoryCredits].forEach(function (node) {
      if (node) {
        node.addEventListener("change", function () {
          persistFilters();
          renderRepository(getRepositorySubjects());
        });
      }
    });

    [el.minCreditsInput, el.maxCreditsInput].forEach(function (node) {
      if (node) {
        node.addEventListener("input", function () {
          persistCurrentCreditLimitUi();
        });
        node.addEventListener("change", function () {
          persistCurrentCreditLimitUi();
        });
      }
    });

    if (el.repositoryMajorDropdown && el.repositoryMajorTrigger && el.repositoryMajorMenu && el.repositoryMajor) {
      el.repositoryMajorTrigger.addEventListener("click", function () {
        const isOpen = el.repositoryMajorDropdown.classList.contains("is-open");
        setFilterDropdownOpen(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu, !isOpen);
      });

      el.repositoryMajorMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".open-course-filter-option");
        if (!option) return;
        const nextValue = String(option.dataset.value || "");
        if (String(el.repositoryMajor.value || "") !== nextValue) {
          el.repositoryMajor.value = nextValue;
          el.repositoryMajor.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncRepositoryMajorDropdownUi();
        }
        closeFilterDropdown(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu);
      });

      el.repositoryMajor.addEventListener("change", function () {
        syncRepositoryMajorDropdownUi();
      });
    }

    if (el.repositoryCreditsDropdown && el.repositoryCreditsTrigger && el.repositoryCreditsMenu && el.repositoryCredits) {
      el.repositoryCreditsTrigger.addEventListener("click", function () {
        const isOpen = el.repositoryCreditsDropdown.classList.contains("is-open");
        setFilterDropdownOpen(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu, !isOpen);
      });

      el.repositoryCreditsMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".open-course-filter-option");
        if (!option) return;
        const nextValue = String(option.dataset.value || "");
        if (String(el.repositoryCredits.value || "") !== nextValue) {
          el.repositoryCredits.value = nextValue;
          el.repositoryCredits.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncRepositoryCreditsDropdownUi();
        }
        closeFilterDropdown(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu);
      });

      el.repositoryCredits.addEventListener("change", function () {
        syncRepositoryCreditsDropdownUi();
      });
    }

    if (el.academicYearDropdown && el.academicYearTrigger && el.academicYearMenu && el.academicYear) {
      el.academicYearTrigger.addEventListener("click", function () {
        const isOpen = el.academicYearDropdown.classList.contains("is-open");
        setFilterDropdownOpen(el.academicYearDropdown, el.academicYearTrigger, el.academicYearMenu, !isOpen);
      });

      el.academicYearMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".open-course-filter-option");
        if (!option) return;
        const nextValue = String(option.dataset.value || "");
        if (String(el.academicYear.value || "") !== nextValue) {
          el.academicYear.value = nextValue;
          el.academicYear.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncAcademicYearDropdownUi();
        }
        closeFilterDropdown(el.academicYearDropdown, el.academicYearTrigger, el.academicYearMenu);
      });

      el.academicYear.addEventListener("change", function () {
        syncAcademicYearDropdownUi();
      });
    }

    if (el.semesterDropdown && el.semesterTrigger && el.semesterMenu && el.semester) {
      el.semesterTrigger.addEventListener("click", function () {
        const isOpen = el.semesterDropdown.classList.contains("is-open");
        setFilterDropdownOpen(el.semesterDropdown, el.semesterTrigger, el.semesterMenu, !isOpen);
      });

      el.semesterMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".open-course-filter-option");
        if (!option) return;
        const nextValue = String(option.dataset.value || "");
        if (String(el.semester.value || "") !== nextValue) {
          el.semester.value = nextValue;
          el.semester.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncSemesterDropdownUi();
        }
        closeFilterDropdown(el.semesterDropdown, el.semesterTrigger, el.semesterMenu);
      });

      el.semester.addEventListener("change", function () {
        syncSemesterDropdownUi();
      });
    }

    [el.academicYear, el.semester, el.cohort].forEach(function (node) {
      if (node) {
        node.addEventListener("change", function () {
          state.currentPage = 1;
          persistFilters();
          fetchDashboard();
        });
      }
    });

    if (el.cohortDropdown && el.cohortTrigger && el.cohortMenu && el.cohort) {
      el.cohortTrigger.addEventListener("click", function () {
        const isOpen = el.cohortDropdown.classList.contains("is-open");
        setCohortDropdownOpen(!isOpen);
      });

      el.cohortMenu.addEventListener("click", function (event) {
        const option = event.target.closest(".open-course-cohort-option");
        if (!option) {
          return;
        }
        const nextValue = String(option.dataset.value || "");
        if (String(el.cohort.value || "") !== nextValue) {
          el.cohort.value = nextValue;
          el.cohort.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncCohortDropdownUi();
        }
        closeCohortDropdown();
      });

      el.cohort.addEventListener("change", function () {
        syncCohortDropdownUi();
      });

      document.addEventListener("click", function (event) {
        if (!el.cohortDropdown.contains(event.target)) {
          closeCohortDropdown();
        }
      });
    }

    if (el.prevPageButton) {
      el.prevPageButton.addEventListener("click", function () {
        if (state.currentPage <= 1) {
          return;
        }
        state.currentPage -= 1;
        persistFilters();
        renderTable(rebuildRowsFromSections(state.payload || {}, getEffectiveSections()));
      });
    }

    if (el.nextPageButton) {
      el.nextPageButton.addEventListener("click", function () {
        const rows = rebuildRowsFromSections(state.payload || {}, getEffectiveSections());
        const totalPages = Math.max(1, Math.ceil(rows.length / OPEN_COURSE_ROWS_PER_PAGE));
        if (state.currentPage >= totalPages) {
          return;
        }
        state.currentPage += 1;
        persistFilters();
        renderTable(rows);
      });
    }

    if (el.saveMaxCreditsBtn) {
      el.saveMaxCreditsBtn.addEventListener("click", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        commitDraftChanges();
      });
    }

    if (el.closeRegistrationBtn) {
      el.closeRegistrationBtn.addEventListener("click", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        toggleRegistrationStatusForCurrentTerm();
      });
    }

    if (el.maxCreditsInput) {
      el.maxCreditsInput.addEventListener("input", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        updatePublishButtonMode();
      });
      el.maxCreditsInput.addEventListener("change", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        updatePublishButtonMode();
      });
      el.maxCreditsInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          if (getTermReadOnlyState().isReadOnly) return;
          commitDraftChanges();
        }
      });
    }
    if (el.minCreditsInput) {
      el.minCreditsInput.addEventListener("input", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        updatePublishButtonMode();
      });
      el.minCreditsInput.addEventListener("change", function () {
        if (getTermReadOnlyState().isReadOnly) return;
        updatePublishButtonMode();
      });
      el.minCreditsInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          if (getTermReadOnlyState().isReadOnly) return;
          commitDraftChanges();
        }
      });
    }

    if (el.repositoryList) {
      el.repositoryList.addEventListener("scroll", function () {
        persistRepositoryScrollTop();
      });
      el.repositoryList.addEventListener("click", function (event) {
        const item = event.target.closest(".course-item");
        if (!item) {
          return;
        }

        const subjectId = item.dataset.subjectId;
        if (!subjectId) {
          return;
        }

        if (!event.target.closest(".open-course-drawer-btn")) {
          state.draftGroupDetails = collectCurrentGroupValues();
        }
        setSelectedSubject(subjectId);

        const openButton = event.target.closest(".open-course-drawer-btn");
        if (openButton) {
          const lockState = getRegistrationActionLockState();
          if (lockState.isLocked) {
            window.alert(lockState.reason);
            return;
          }
          resetDrawerCreateMode();
          setSelectedSubject(subjectId);
          openDrawer();
        }
      });
    }

    if (el.tableBody) {
      el.tableBody.addEventListener("click", function (event) {
        const studentsButton = event.target.closest(".open-course-students-btn");
        if (studentsButton) {
          const row = getOpenCourseRowBySubjectId(studentsButton.dataset.subjectId);
          if (!row) {
            window.alert("Không tìm thấy dữ liệu đăng ký cho môn học này.");
            return;
          }
          openRegistrationStudentsModal(row);
          return;
        }
        const lockState = getRegistrationActionLockState();
        if (lockState.isLocked) {
          window.alert(lockState.reason);
          return;
        }

        const editButton = event.target.closest(".open-course-edit-btn");
        if (editButton) {
          const lockState = getRegistrationActionLockState();
          if (lockState.isLocked) {
            window.alert(lockState.reason);
            return;
          }
          const subjectId = Number.parseInt(editButton.dataset.subjectId, 10) || 0;
          if (!subjectId) {
            return;
          }
          const repositorySubject = ((state.payload && state.payload.repository_subjects) || []).find(function (item) {
            return (Number.parseInt(item.id, 10) || 0) === subjectId;
          }) || null;
          if (!repositorySubject || !repositorySubject.id) {
            window.alert("Không tìm thấy môn học trong kho để chỉnh sửa.");
            return;
          }
          state.drawerMode = "edit";
          state.editingSections = getEffectiveSections()
            .filter(function (item) {
              return (Number.parseInt(item.subject_id, 10) || 0) === subjectId;
            })
            .sort(function (a, b) {
              return String(a.class_code || "").localeCompare(String(b.class_code || ""), "vi");
            });
          state.draftGroupDetails = state.editingSections.map(function (item) {
            return {
              section_id: item.id,
              capacity: Math.max(1, Number.parseInt(item.capacity, 10) || 40),
              room: String(item.room || "").trim(),
              schedule_text: String(item.schedule_text || "").trim(),
            };
          });
          if (el.groupCountInput) {
            el.groupCountInput.value = String(Math.max(1, state.editingSections.length || 1));
          }
          setSelectedSubject(repositorySubject.id);
          openDrawer();
          return;
        }

        const approveWishlistButton = event.target.closest(".open-course-approve-wishlist-btn");
        if (approveWishlistButton) {
          const subjectId = approveWishlistButton.dataset.subjectId;
          if (!subjectId) {
            return;
          }
          state.drawerMode = "approve_wishlist";
          state.editingSections = [];
          state.draftGroupDetails = [];
          if (el.groupCountInput) {
            el.groupCountInput.value = "1";
          }
          setSelectedSubject(subjectId);
          openDrawer();
          return;
        }

        const rejectWishlistButton = event.target.closest(".open-course-reject-wishlist-btn");
        if (rejectWishlistButton) {
          const subjectId = rejectWishlistButton.dataset.subjectId;
          if (!subjectId) {
            return;
          }
          const confirmed = window.confirm("Xác nhận không mở lớp cho môn này và hủy các nguyện vọng liên quan?");
          if (!confirmed) {
            return;
          }
          reviewWishlist(subjectId, "reject_not_open")
            .then(function () {
              return fetchDashboard();
            })
            .catch(function (error) {
              window.alert(error.message || "Không thể cập nhật trạng thái không mở lớp.");
            });
          return;
        }

        const reopenWishlistButton = event.target.closest(".open-course-reopen-wishlist-btn");
        if (reopenWishlistButton) {
          const subjectId = reopenWishlistButton.dataset.subjectId;
          if (!subjectId) {
            return;
          }
          const confirmed = window.confirm("Xác nhận mở lại nguyện vọng cho môn đang ở trạng thái Không mở lớp?");
          if (!confirmed) {
            return;
          }
          reviewWishlist(subjectId, "reopen_wishlist")
            .then(function () {
              return fetchDashboard();
            })
            .catch(function (error) {
              window.alert(error.message || "Không thể mở lại nguyện vọng lúc này.");
            });
          return;
        }

        const deleteButton = event.target.closest(".open-course-delete-btn");
        if (deleteButton) {
          const subjectId = deleteButton.dataset.subjectId;
          if (!subjectId) {
            return;
          }
          deleteOpenCourseBySubjectId(subjectId)
            .catch(function (error) {
              window.alert(error.message || "Không thể xóa lớp mở lúc này.");
            });
        }
      });
    }

    if (el.confirmOpenBtn) {
      el.confirmOpenBtn.addEventListener("click", function (event) {
        event.preventDefault();
        const lockState = getRegistrationActionLockState();
        if (lockState.isLocked) {
          window.alert(lockState.reason);
          return;
        }
        createOpenCourseSections();
      });
    }

    const groupControl = el.groupCountInput ? el.groupCountInput.parentElement : null;
    if (groupControl) {
      const buttons = groupControl.querySelectorAll("button");
      if (buttons[0]) {
        buttons[0].addEventListener("click", function () {
          state.draftGroupDetails = collectCurrentGroupValues();
          const next = Math.max(1, (Number.parseInt(el.groupCountInput.value, 10) || 1) - 1);
          el.groupCountInput.value = String(next);
          renderDrawerGroupDetails();
        });
      }
      if (buttons[1]) {
        buttons[1].addEventListener("click", function () {
          state.draftGroupDetails = collectCurrentGroupValues();
          const next = Math.min(20, (Number.parseInt(el.groupCountInput.value, 10) || 1) + 1);
          el.groupCountInput.value = String(next);
          renderDrawerGroupDetails();
        });
      }
    }

    if (el.groupCountInput) {
      el.groupCountInput.addEventListener("change", function () {
        state.draftGroupDetails = collectCurrentGroupValues();
        const next = Math.max(1, Math.min(20, Number.parseInt(el.groupCountInput.value, 10) || 1));
        el.groupCountInput.value = String(next);
        renderDrawerGroupDetails();
      });
    }

    if (el.closeDrawerBtn) {
      el.closeDrawerBtn.addEventListener("click", function () {
        closeDrawer();
        resetDrawerCreateMode();
      });
    }

    if (el.cancelDrawerBtn) {
      el.cancelDrawerBtn.addEventListener("click", function () {
        closeDrawer();
        resetDrawerCreateMode();
      });
    }

    if (el.overlay) {
      el.overlay.addEventListener("click", function (event) {
        if (event.target === el.overlay) {
          closeDrawer();
          resetDrawerCreateMode();
        }
      });
    }

    if (el.addAcademicYearBtn) {
      el.addAcademicYearBtn.addEventListener("click", function () {
        openAcademicYearModal();
      });
    }

    if (el.closeAcademicYearModalBtn) {
      el.closeAcademicYearModalBtn.addEventListener("click", function () {
        closeAcademicYearModal();
      });
    }

    if (el.cancelAcademicYearModalBtn) {
      el.cancelAcademicYearModalBtn.addEventListener("click", function () {
        closeAcademicYearModal();
      });
    }

    if (el.academicYearModal) {
      el.academicYearModal.addEventListener("click", function (event) {
        if (event.target === el.academicYearModal) {
          closeAcademicYearModal();
        }
      });
    }

    if (el.closeRegistrationStudentsModalBtn) {
      el.closeRegistrationStudentsModalBtn.addEventListener("click", function () {
        closeRegistrationStudentsModal();
      });
    }

    if (el.dismissRegistrationStudentsModalBtn) {
      el.dismissRegistrationStudentsModalBtn.addEventListener("click", function () {
        closeRegistrationStudentsModal();
      });
    }

    if (el.registrationStudentsModal) {
      el.registrationStudentsModal.addEventListener("click", function (event) {
        if (event.target === el.registrationStudentsModal) {
          closeRegistrationStudentsModal();
        }
      });
    }

    if (el.submitAcademicYearBtn) {
      el.submitAcademicYearBtn.addEventListener("click", function () {
        createAcademicYear();
      });
    }

    if (el.academicYearInput) {
      el.academicYearInput.addEventListener("input", function () {
        clearAcademicYearError();
      });
      el.academicYearInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          createAcademicYear();
        }
      });
    }

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closeFilterDropdown(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu);
        closeFilterDropdown(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu);
        closeFilterDropdown(el.academicYearDropdown, el.academicYearTrigger, el.academicYearMenu);
        closeFilterDropdown(el.semesterDropdown, el.semesterTrigger, el.semesterMenu);
        closeCohortDropdown();
        closeAcademicYearModal();
        closeRegistrationStudentsModal();
        closeDrawer();
        resetDrawerCreateMode();
      }
    });

    document.addEventListener("click", function (event) {
      if (
        el.repositoryMajorDropdown &&
        !el.repositoryMajorDropdown.contains(event.target)
      ) {
        closeFilterDropdown(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu);
      }
      if (
        el.repositoryCreditsDropdown &&
        !el.repositoryCreditsDropdown.contains(event.target)
      ) {
        closeFilterDropdown(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu);
      }
      if (
        el.academicYearDropdown &&
        !el.academicYearDropdown.contains(event.target)
      ) {
        closeFilterDropdown(el.academicYearDropdown, el.academicYearTrigger, el.academicYearMenu);
      }
      if (
        el.semesterDropdown &&
        !el.semesterDropdown.contains(event.target)
      ) {
        closeFilterDropdown(el.semesterDropdown, el.semesterTrigger, el.semesterMenu);
      }
    });

    window.addEventListener("beforeunload", function () {
      persistDraftSnapshot();
    });

    window.addEventListener("pagehide", function () {
      persistDraftSnapshot();
    });

  }

  if (!SHOULD_RESTORE_REPOSITORY_STATE) {
    clearPersistedDraft();
  }
  state.persistedFilters = readPersistedFilters();
  normalizeInitialSelectValues();
  applyPersistedFiltersToInputs();
  syncRepositoryMajorDropdownUi();
  syncRepositoryCreditsDropdownUi();
  syncAcademicYearDropdownUi();
  syncSemesterDropdownUi();
  syncCohortDropdownUi();
  closeFilterDropdown(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu);
  closeFilterDropdown(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu);
  closeFilterDropdown(el.academicYearDropdown, el.academicYearTrigger, el.academicYearMenu);
  closeFilterDropdown(el.semesterDropdown, el.semesterTrigger, el.semesterMenu);
  closeCohortDropdown();
  bindStickyOffsetEvents();
  bindEvents();
  resetDashboardUiToEmptyState();
  restoreCurrentPageFromPersistedFilters();
  renderDrawerGroupDetails();
  fetchDashboard();

  window.addEventListener("pageshow", function (event) {
    if (!event.persisted || SHOULD_RESTORE_REPOSITORY_STATE) {
      return;
    }
    if (el.repositorySearch) el.repositorySearch.value = "";
    if (el.repositoryMajor) el.repositoryMajor.value = "";
    if (el.repositoryCredits) el.repositoryCredits.value = "";
    syncRepositoryMajorDropdownUi();
    syncRepositoryCreditsDropdownUi();
    closeFilterDropdown(el.repositoryMajorDropdown, el.repositoryMajorTrigger, el.repositoryMajorMenu);
    closeFilterDropdown(el.repositoryCreditsDropdown, el.repositoryCreditsTrigger, el.repositoryCreditsMenu);
    if (el.repositoryList) el.repositoryList.scrollTop = 0;
    state.repositoryScrollTop = 0;
    state.repositoryScrollRestored = true;
    persistFilters();
    renderRepository(getRepositorySubjects());
  });
});












