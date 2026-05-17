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
  const urlParams = new URLSearchParams(window.location.search);
  const initialProgramId = Number.parseInt(urlParams.get("program_id") || "0", 10) || 0;
  const initialRestoredFlag = urlParams.get("restored") === "1";
  const pageStateStorageKey = "training-management-page-state-v1";
  const forceSetupStateStorageKey = "training-management-force-setup-state-v1";
  const navigationType = (function () {
    try {
      const entries = window.performance && window.performance.getEntriesByType
        ? window.performance.getEntriesByType("navigation")
        : [];
      if (entries && entries.length > 0 && entries[0] && entries[0].type) {
        return String(entries[0].type);
      }
      if (window.performance && window.performance.navigation) {
        const legacyType = Number(window.performance.navigation.type);
        if (legacyType === 1) return "reload";
        if (legacyType === 2) return "back_forward";
      }
    } catch (_error) {}
    return "navigate";
  })();
  // Giữ nguyên state bộ lọc/vị trí kho môn học cho mọi lần quay lại trang hoặc tải lại.
  const shouldRestoreRepositoryState = true;
  const body = document.body;
  const programsApiUrl = body.dataset.trainingProgramsApi;
  const programDetailBaseUrl = body.dataset.trainingProgramDetailBase;
  const programCoursesBaseUrl = body.dataset.trainingProgramCoursesBase;
  const programElectiveGroupsBaseUrl = body.dataset.trainingProgramElectiveGroupsBase;
  const programMandatoryGroupsBaseUrl = body.dataset.trainingProgramMandatoryGroupsBase;
  const programCourseDetailBaseUrl = body.dataset.trainingProgramCourseDetailBase;
  const programElectiveGroupDetailBaseUrl = body.dataset.trainingProgramElectiveGroupDetailBase;
  const programMandatoryGroupDetailBaseUrl = body.dataset.trainingProgramMandatoryGroupDetailBase;
  const programPublishBaseUrl = body.dataset.trainingProgramPublishBase;

  const programSelect = document.getElementById("trainingProgramSelect");
  const majorSelect = document.getElementById("trainingMajorSelect");
  const cohortSelect = document.getElementById("trainingCohortSelect");
  const repositorySearchInput = document.getElementById("trainingRepositorySearchInput");
  const repositoryMajorFilter = document.getElementById("trainingRepositoryMajorFilter");
  const repositoryCreditsFilter = document.getElementById("trainingRepositoryCreditsFilter");
  const repositoryMajorDropdown = document.getElementById("trainingRepositoryMajorDropdown");
  const repositoryMajorTrigger = document.getElementById("trainingRepositoryMajorTrigger");
  const repositoryMajorTriggerLabel = document.getElementById("trainingRepositoryMajorTriggerLabel");
  const repositoryMajorMenu = document.getElementById("trainingRepositoryMajorMenu");
  const repositoryCreditsDropdown = document.getElementById("trainingRepositoryCreditsDropdown");
  const repositoryCreditsTrigger = document.getElementById("trainingRepositoryCreditsTrigger");
  const repositoryCreditsTriggerLabel = document.getElementById("trainingRepositoryCreditsTriggerLabel");
  const repositoryCreditsMenu = document.getElementById("trainingRepositoryCreditsMenu");
  const repositoryList = document.getElementById("trainingRepositoryList");
  const mandatoryList = document.getElementById("trainingMandatoryList");
  const electiveList = document.getElementById("trainingElectiveList");
  const mandatoryToggleButton = document.getElementById("trainingMandatoryToggleButton");
  const electiveToggleButton = document.getElementById("trainingElectiveToggleButton");
  const mandatoryToggleIcon = document.getElementById("trainingMandatoryToggleIcon");
  const electiveToggleIcon = document.getElementById("trainingElectiveToggleIcon");
  const mandatorySummary = document.getElementById("trainingMandatorySummary");
  const electiveSummary = document.getElementById("trainingElectiveSummary");
  const requiredCreditsInput = document.getElementById("trainingRequiredCreditsInput");
  const mandatoryCreditsInput = document.getElementById("trainingMandatoryCreditsInput");
  const electiveCreditsInput = document.getElementById("trainingElectiveCreditsInput");
  const plannedSemestersInput = document.getElementById("trainingPlannedSemestersInput");
  const programConfigSaveButton = document.getElementById("trainingProgramConfigSaveButton");
  const addElectiveGroupButton = document.getElementById("trainingAddElectiveGroupButton");
  const addMandatoryGroupButton = document.getElementById("trainingAddMandatoryGroupButton");
  const createProgramButton = document.getElementById("trainingCreateProgramButton");
  const createProgramDrawerOverlay = document.getElementById("trainingCreateProgramDrawerOverlay");
  const createProgramDrawer = document.getElementById("trainingCreateProgramDrawer");
  const closeCreateProgramDrawerButton = document.getElementById("closeTrainingCreateProgramDrawer");
  const cancelCreateProgramDrawerButton = document.getElementById("cancelTrainingCreateProgramDrawer");
  const confirmCreateProgramButton = document.getElementById("confirmTrainingCreateProgramButton");
  const editProgramConfigButton = document.getElementById("trainingEditProgramConfigButton");
  const backToProgramSetupButton = document.getElementById("trainingBackToProgramSetupButton");
  const createProgramDrawerTitle = document.getElementById("trainingCreateProgramDrawerTitle");
  const createProgramDrawerDescription = document.getElementById("trainingCreateProgramDrawerDescription");
  const createProgramInlineButton = document.getElementById("trainingCreateProgramInlineButton");
  const createMajorSelect = document.getElementById("trainingCreateMajorSelect");
  const createMajorDropdown = document.getElementById("trainingCreateMajorDropdown");
  const createMajorTrigger = document.getElementById("trainingCreateMajorTrigger");
  const createMajorTriggerLabel = document.getElementById("trainingCreateMajorTriggerLabel");
  const createMajorArrow = document.getElementById("trainingCreateMajorArrow");
  const createMajorMenu = document.getElementById("trainingCreateMajorMenu");
  const createCohortInput = document.getElementById("trainingCreateCohortInput");
  const createAcademicYearInput = document.getElementById("trainingCreateAcademicYearInput");
  const createRequiredCreditsInput = document.getElementById("trainingCreateRequiredCreditsInput");
  const createMandatoryCreditsInput = document.getElementById("trainingCreateMandatoryCreditsInput");
  const createElectiveCreditsInput = document.getElementById("trainingCreateElectiveCreditsInput");
  const createPlannedSemestersInput = document.getElementById("trainingCreatePlannedSemestersInput");
  const electiveGroupModalOverlay = document.getElementById("trainingElectiveGroupModalOverlay");
  const electiveGroupModal = document.getElementById("trainingElectiveGroupModal");
  const electiveGroupModalTitle = document.getElementById("trainingElectiveGroupModalTitle");
  const electiveGroupModalCourseHint = document.getElementById("trainingElectiveGroupModalCourseHint");
  const electiveGroupForm = document.getElementById("trainingElectiveGroupForm");
  const electiveGroupCodeInput = document.getElementById("trainingElectiveGroupCodeInput");
  const electiveGroupRequiredCreditsInput = document.getElementById(
    "trainingElectiveGroupRequiredCreditsInput",
  );
  const closeElectiveGroupModalButton = document.getElementById("closeTrainingElectiveGroupModal");
  const cancelElectiveGroupModalButton = document.getElementById("cancelTrainingElectiveGroupModal");
  const confirmElectiveGroupModalButton = document.getElementById("confirmTrainingElectiveGroupModal");
  const publishConfirmModalOverlay = document.getElementById("trainingPublishConfirmModalOverlay");
  const publishConfirmModal = document.getElementById("trainingPublishConfirmModal");
  const closePublishConfirmModalButton = document.getElementById("closeTrainingPublishConfirmModal");
  const cancelPublishConfirmModalButton = document.getElementById("cancelTrainingPublishConfirmModal");
  const confirmPublishConfirmModalButton = document.getElementById("confirmTrainingPublishConfirmModal");

  const requiredCreditsStat = document.getElementById("trainingRequiredCreditsStat");
  const mandatoryCreditsStat = document.getElementById("trainingMandatoryCreditsStat");
  const electiveCreditsStat = document.getElementById("trainingElectiveCreditsStat");
  const plannedSemestersStat = document.getElementById("trainingPlannedSemestersStat");
  const totalCoursesFooter = document.getElementById("trainingTotalCoursesFooter");
  const totalCreditsFooter = document.getElementById("trainingTotalCreditsFooter");
  const validityBadge = document.getElementById("trainingValidityBadge");
  const publishButton = document.getElementById("trainingPublishButton");
  const currentProgramLabel = document.getElementById("trainingCurrentProgramLabel");
  const programSetupState = document.getElementById("trainingProgramSetupState");
  const setupLastPublishedLabel = document.getElementById("trainingProgramSetupLastPublished");
  const knowledgeBlocks = document.getElementById("trainingKnowledgeBlocks");

  let programs = [];
  let selectedProgram = null;
  let stats = null;
  let repositorySubjects = [];
  let mandatoryCourses = [];
  let mandatoryGroups = [];
  let ungroupedMandatoryCourses = [];
  let electiveCourses = [];
  let electiveGroups = [];
  let ungroupedElectiveCourses = [];
  let activeMandatoryGroupId = 0;
  let activeElectiveGroupId = 0;
  let collapsedMandatoryGroupIds = new Set();
  let activeLoadRequestId = 0;
  let hasHydratedOnce = false;
  let isSyncing = false;
  let pendingElectiveGroupContext = null;
  let isMandatoryCollapsed = false;
  let isElectiveCollapsed = false;
  let isUngroupedMandatoryCollapsed = false;
  let collapsedElectiveGroupIds = new Set();
  let persistedPageState = null;
  let repositoryScrollTop = 0;
  let repositoryScrollRestored = false;
  let hasAppliedPersistedUiState = false;
  let createProgramDrawerMode = "create";
  let draggingRepositorySubjectId = 0;
  const publishButtonBaseClasses = [
    "px-6",
    "py-2",
    "rounded-lg",
    "font-bold",
    "transition-colors",
  ];
  const publishButtonDefaultClasses = [
    "bg-primary",
    "hover:bg-blue-600",
    "text-white",
  ];
  const publishButtonRestoredClasses = [
    "bg-amber-500",
    "hover:bg-amber-600",
    "text-slate-950",
  ];
  const TRAINING_MAJOR_ORDER = [
    "Robotics & Trí tuệ nhân tạo",
    "Khoa học dữ liệu",
    "Kỹ thuật phần mềm",
    "Thiết kế đồ họa",
    "Mạng máy tính & An toàn thông tin",
    "Hệ thống thông tin",
  ];
  const TRAINING_MAJOR_KEY_MAP = new Map([
    ["robotics & tri tue nhan tao", "Robotics & Trí tuệ nhân tạo"],
    ["khoa hoc du lieu", "Khoa học dữ liệu"],
    ["ky thuat phan mem", "Kỹ thuật phần mềm"],
    ["ki thuat phan mem", "Kỹ thuật phần mềm"],
    ["thiet ke do hoa", "Thiết kế đồ họa"],
    ["mang may tinh & an toan thong tin", "Mạng máy tính & An toàn thông tin"],
    ["mang may tinh va an toan thong tin", "Mạng máy tính & An toàn thông tin"],
    ["he thong thong tin", "Hệ thống thông tin"],
  ]);
  const TRAINING_COMMON_MAJOR_KEYS = new Set([
    "mon hoc chung",
    "chuong trinh chung",
    "chung",
  ]);
  const REPOSITORY_DRAG_MIME = "application/x-training-repository-subject-id";
  const REPOSITORY_DRAG_TEXT_PREFIX = "training-subject:";

  function shouldForceSetupState() {
    try {
      return window.sessionStorage.getItem(forceSetupStateStorageKey) === "1";
    } catch (_error) {
      return false;
    }
  }

  function setForceSetupState(enabled) {
    try {
      if (enabled) {
        window.sessionStorage.setItem(forceSetupStateStorageKey, "1");
      } else {
        window.sessionStorage.removeItem(forceSetupStateStorageKey);
      }
    } catch (_error) {}
  }

  function readPersistedPageState() {
    try {
      const rawValue = window.sessionStorage.getItem(pageStateStorageKey);
      if (!rawValue) return null;
      const parsedValue = JSON.parse(rawValue);
      if (!parsedValue || typeof parsedValue !== "object") return null;
      return parsedValue;
    } catch (_error) {
      return null;
    }
  }

  function setSelectValueIfExists(select, nextValue) {
    if (!select) return;
    const value = String(nextValue || "").trim();
    if (!value) return;
    const matchedOption = Array.from(select.options || []).some(function (option) {
      return String(option.value || "").trim() === value;
    });
    if (matchedOption) {
      select.value = value;
    }
  }

  function persistPageState() {
    try {
      const forceSetupActive = shouldForceSetupState();
      const payload = {
        // Khi đang ở chế độ "tạo chương trình", luôn lưu programId=0
        // để reload/back không tự bật lại chương trình cũ.
        programId: forceSetupActive
          ? 0
          : Number(
              (selectedProgram && selectedProgram.id) || (programSelect ? Number(programSelect.value || 0) : 0) || 0,
            ),
        major: majorSelect ? String(majorSelect.value || "").trim() : "",
        cohort: cohortSelect ? String(cohortSelect.value || "").trim() : "",
        repositorySearch: repositorySearchInput ? String(repositorySearchInput.value || "") : "",
        repositoryMajor: repositoryMajorFilter ? String(repositoryMajorFilter.value || "").trim() : "",
        repositoryCredits: repositoryCreditsFilter ? String(repositoryCreditsFilter.value || "").trim() : "",
        repositoryScrollTop: Math.max(0, Number.parseInt(repositoryScrollTop, 10) || 0),
        isMandatoryCollapsed: Boolean(isMandatoryCollapsed),
        isElectiveCollapsed: Boolean(isElectiveCollapsed),
        activeMandatoryGroupId: Number(activeMandatoryGroupId || 0),
        activeElectiveGroupId: Number(activeElectiveGroupId || 0),
        collapsedMandatoryGroupIds: Array.from(collapsedMandatoryGroupIds),
        collapsedElectiveGroupIds: Array.from(collapsedElectiveGroupIds),
        isUngroupedMandatoryCollapsed: Boolean(isUngroupedMandatoryCollapsed),
      };
      window.sessionStorage.setItem(pageStateStorageKey, JSON.stringify(payload));
    } catch (_error) {}
  }

  function applyPersistedUiStateOnce() {
    if (hasAppliedPersistedUiState) return;
    hasAppliedPersistedUiState = true;
    if (!persistedPageState) return;

    if (shouldRestoreRepositoryState) {
      if (repositorySearchInput) {
        repositorySearchInput.value = String(persistedPageState.repositorySearch || "");
      }
      setSelectValueIfExists(repositoryMajorFilter, persistedPageState.repositoryMajor);
      setSelectValueIfExists(repositoryCreditsFilter, persistedPageState.repositoryCredits);
      repositoryScrollTop = Math.max(0, Number.parseInt(persistedPageState.repositoryScrollTop, 10) || 0);
    } else {
      if (repositorySearchInput) {
        repositorySearchInput.value = "";
      }
      if (repositoryMajorFilter) {
        repositoryMajorFilter.value = "";
      }
      if (repositoryCreditsFilter) {
        repositoryCreditsFilter.value = "";
      }
      repositoryScrollTop = 0;
    }
    syncRepositoryMajorDropdownUi();
    syncRepositoryCreditsDropdownUi();

    if (typeof persistedPageState.isMandatoryCollapsed === "boolean") {
      isMandatoryCollapsed = persistedPageState.isMandatoryCollapsed;
    }
    if (typeof persistedPageState.isElectiveCollapsed === "boolean") {
      isElectiveCollapsed = persistedPageState.isElectiveCollapsed;
    }
    if (Array.isArray(persistedPageState.collapsedMandatoryGroupIds)) {
      collapsedMandatoryGroupIds = new Set(
        persistedPageState.collapsedMandatoryGroupIds
          .map(function (id) {
            return Number(id || 0);
          })
          .filter(function (id) {
            return id > 0;
          }),
      );
    }
    if (Array.isArray(persistedPageState.collapsedElectiveGroupIds)) {
      collapsedElectiveGroupIds = new Set(
        persistedPageState.collapsedElectiveGroupIds
          .map(function (id) {
            return Number(id || 0);
          })
          .filter(function (id) {
            return id > 0;
          }),
      );
    }
    if (typeof persistedPageState.isUngroupedMandatoryCollapsed === "boolean") {
      isUngroupedMandatoryCollapsed = persistedPageState.isUngroupedMandatoryCollapsed;
    }
    if (Number(persistedPageState.activeElectiveGroupId || 0) > 0) {
      activeElectiveGroupId = Number(persistedPageState.activeElectiveGroupId);
    }
    if (Number(persistedPageState.activeMandatoryGroupId || 0) > 0) {
      activeMandatoryGroupId = Number(persistedPageState.activeMandatoryGroupId);
    }
    renderKnowledgeBlockToggleState();
  }

  function persistRepositoryScrollTop() {
    if (!repositoryList) return;
    repositoryScrollTop = Math.max(0, Number.parseInt(repositoryList.scrollTop, 10) || 0);
    persistPageState();
  }

  function restoreRepositoryScrollTopIfNeeded() {
    if (!repositoryList || repositoryScrollRestored) return;
    repositoryScrollRestored = true;
    if (!shouldRestoreRepositoryState) {
      repositoryList.scrollTop = 0;
      repositoryScrollTop = 0;
      return;
    }
    repositoryList.scrollTop = Math.max(0, Number.parseInt(repositoryScrollTop, 10) || 0);
  }

  function resetRepositoryStateToDefault(options) {
    const keepCurrentView = options && options.keepCurrentView === true;
    if (!keepCurrentView) {
      if (repositorySearchInput) repositorySearchInput.value = "";
      if (repositoryMajorFilter) repositoryMajorFilter.value = "";
      if (repositoryCreditsFilter) repositoryCreditsFilter.value = "";
      repositoryScrollTop = 0;
      repositoryScrollRestored = false;
      syncRepositoryMajorDropdownUi();
      syncRepositoryCreditsDropdownUi();
      renderRepository();
      if (repositoryList) repositoryList.scrollTop = 0;
    }
    persistPageState();
  }

  function renderKnowledgeBlockToggleState() {
    if (mandatoryList) {
      mandatoryList.classList.toggle("hidden", isMandatoryCollapsed);
    }
    if (electiveList) {
      electiveList.classList.toggle("hidden", isElectiveCollapsed);
    }
    if (mandatoryToggleIcon) {
      mandatoryToggleIcon.textContent = "keyboard_arrow_down";
      mandatoryToggleIcon.classList.toggle("rotate-180", !isMandatoryCollapsed);
    }
    if (electiveToggleIcon) {
      electiveToggleIcon.textContent = "keyboard_arrow_down";
      electiveToggleIcon.classList.toggle("rotate-180", !isElectiveCollapsed);
    }
  }

  function getCsrfToken() {
    const csrfInput = document.querySelector("input[name='csrfmiddlewaretoken']");
    if (csrfInput && csrfInput.value) return csrfInput.value;

    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim();
      if (cookie.startsWith("csrftoken=")) {
        return decodeURIComponent(cookie.slice("csrftoken=".length));
      }
    }
    return "";
  }

  async function readJsonSafe(response) {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  }

  function buildProgramCoursesUrl(programId) {
    return programCoursesBaseUrl.replace("/0/", `/${programId}/`);
  }

  function buildProgramElectiveGroupsUrl(programId) {
    return programElectiveGroupsBaseUrl.replace("/0/", `/${programId}/`);
  }

  function buildProgramMandatoryGroupsUrl(programId) {
    return programMandatoryGroupsBaseUrl.replace("/0/", `/${programId}/`);
  }

  function buildProgramDetailUrl(programId) {
    return programDetailBaseUrl.replace("/0/", `/${programId}/`);
  }

  function buildProgramCourseDetailUrl(programCourseId) {
    return programCourseDetailBaseUrl.replace("/0/", `/${programCourseId}/`);
  }

  function buildProgramElectiveGroupDetailUrl(groupId) {
    return programElectiveGroupDetailBaseUrl.replace("/0/", `/${groupId}/`);
  }

  function buildProgramMandatoryGroupDetailUrl(groupId) {
    return programMandatoryGroupDetailBaseUrl.replace("/0/", `/${groupId}/`);
  }

  function buildProgramPublishUrl(programId) {
    return programPublishBaseUrl.replace("/0/", `/${programId}/`);
  }

  function formatCredit(value) {
    return `${Number(value || 0)} TC`;
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatAcademicYearLabel(value) {
    const text = String(value || "").trim();
    if (!text) return "";
    return text
      .replace(/[–—]/g, "-")
      .replace(/\s*-\s*/g, " - ");
  }

  function normalizeMajorLabel(value) {
    const text = String(value || "").trim();
    if (!text) return "";
    const key = String(text)
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/\s+va\s+/g, " & ")
      .replace(/[^a-z0-9\s&]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (TRAINING_MAJOR_KEY_MAP.has(key)) {
      return String(TRAINING_MAJOR_KEY_MAP.get(key) || "");
    }
    if (TRAINING_COMMON_MAJOR_KEYS.has(key)) {
      return "Môn học chung";
    }
    return text;
  }

  function isCommonMajorLabel(value) {
    const key = String(value || "")
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/[^a-z0-9\s&]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    return TRAINING_COMMON_MAJOR_KEYS.has(key);
  }

  function getDefaultAcademicYear() {
    const now = new Date();
    const year = now.getFullYear();
    return `${year}-${year + 1}`;
  }

  function getBlockBadgeClass(knowledgeBlock) {
    if (knowledgeBlock === "dai_cuong") {
      return "inline-block px-1.5 py-0.5 rounded text-[9px] font-bold uppercase bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-300";
    }
    if (knowledgeBlock === "co_so_nganh") {
      return "inline-block px-1.5 py-0.5 rounded text-[9px] font-bold uppercase bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400";
    }
    return "px-1.5 py-0.5 rounded text-[9px] font-bold uppercase bg-orange-100 text-orange-600 dark:bg-orange-900/30 dark:text-orange-400";
  }

  function createLoadingStateNode(message) {
    const holder = document.createElement("div");
    holder.className = "training-loading-placeholder";

    const text = document.createElement("div");
    text.className = "text-center text-sm text-[#617289] pb-2";
    text.textContent = message;
    holder.appendChild(text);

    for (let i = 0; i < 3; i += 1) {
      const row = document.createElement("div");
      row.className = "training-skeleton-row";
      holder.appendChild(row);
    }
    return holder;
  }

  function primeLoadingPlaceholders() {
    if (hasHydratedOnce) return;

    if (repositoryList) {
      repositoryList.replaceChildren(createLoadingStateNode("Đang tải kho môn học..."));
    }
    if (mandatoryList) {
      mandatoryList.replaceChildren(createLoadingStateNode("Đang tải khối bắt buộc..."));
    }
    if (electiveList) {
      electiveList.replaceChildren(createLoadingStateNode("Đang tải khối tự chọn..."));
    }
  }

  function normalizeFilterOptionValues() {
    if (repositoryCreditsFilter) {
      Array.from(repositoryCreditsFilter.options).forEach(function (option, index) {
        if (index === 0) {
          option.value = "";
          return;
        }
        if (option.value) return;
        const parsed = String(option.textContent || "").match(/\d+/);
        option.value = parsed ? parsed[0] : "";
      });
    }

    if (repositoryMajorFilter && repositoryMajorFilter.options.length) {
      repositoryMajorFilter.options[0].value = "";
    }
  }

  function setRepositoryFilterDropdownOpen(dropdown, trigger, menu, isOpen) {
    if (!dropdown || !trigger || !menu) return;
    const open = Boolean(isOpen);
    dropdown.classList.toggle("is-open", open);
    trigger.setAttribute("aria-expanded", open ? "true" : "false");
    menu.classList.toggle("hidden", !open);
  }

  function closeRepositoryFilterDropdown(dropdown, trigger, menu) {
    setRepositoryFilterDropdownOpen(dropdown, trigger, menu, false);
  }

  function syncRepositoryFilterDropdownUi(select, triggerLabel, menu) {
    if (!select || !triggerLabel || !menu) return;
    const options = Array.from(select.options || []);
    const selectedValue = String(select.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    }) || options[0] || null;

    const selectedLabel = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    triggerLabel.textContent = selectedLabel;
    triggerLabel.classList.toggle("is-selected", Boolean(selectedOption));

    menu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const isActive = value === selectedValue;
        return (
          '<button type="button" class="training-repository-filter-option' +
          (isActive ? " is-active" : "") +
          '" role="option" aria-selected="' +
          (isActive ? "true" : "false") +
          '" data-value="' +
          escapeHtml(value) +
          '">' +
          escapeHtml(label) +
          "</button>"
        );
      })
      .join("");
  }

  function syncRepositoryMajorDropdownUi() {
    syncRepositoryFilterDropdownUi(repositoryMajorFilter, repositoryMajorTriggerLabel, repositoryMajorMenu);
  }

  function syncRepositoryCreditsDropdownUi() {
    syncRepositoryFilterDropdownUi(repositoryCreditsFilter, repositoryCreditsTriggerLabel, repositoryCreditsMenu);
  }

  function setCreateMajorDropdownOpen(isOpen) {
    if (!createMajorDropdown || !createMajorTrigger || !createMajorMenu) return;
    const nextState = Boolean(isOpen);
    createMajorDropdown.classList.toggle("is-open", nextState);
    createMajorMenu.classList.toggle("hidden", !nextState);
    createMajorTrigger.setAttribute("aria-expanded", nextState ? "true" : "false");
  }

  function closeCreateMajorDropdown() {
    setCreateMajorDropdownOpen(false);
  }

  function syncCreateMajorDropdownUi() {
    if (!createMajorSelect || !createMajorTriggerLabel || !createMajorMenu) return;
    const options = Array.from(createMajorSelect.options || []);
    const selectedValue = String(createMajorSelect.value || "");
    const selectedOption = options.find(function (option) {
      return String(option.value || "") === selectedValue;
    }) || options[0] || null;
    const selectedLabel = selectedOption ? String(selectedOption.textContent || "").trim() : "--";

    createMajorTriggerLabel.textContent = selectedLabel;
    createMajorTriggerLabel.classList.toggle("is-selected", Boolean(selectedValue));

    createMajorMenu.innerHTML = options
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const isActive = value === selectedValue;
        return (
          '<li>' +
          '<button type="button" class="training-create-major-option' +
          (isActive ? " is-active" : "") +
          '" role="option" aria-selected="' +
          (isActive ? "true" : "false") +
          '" data-create-major-value="' +
          escapeHtml(value) +
          '">' +
          escapeHtml(label) +
          "</button>" +
          "</li>"
        );
      })
      .join("");
  }

  function setSyncingState(nextState) {
    if (isSyncing === nextState) return;
    isSyncing = nextState;

    [repositoryList, mandatoryList, electiveList].forEach(function (node) {
      if (!node) return;
      node.classList.toggle("training-syncing", nextState);
    });

    if (repositorySearchInput) repositorySearchInput.disabled = nextState;
    if (repositoryMajorFilter) repositoryMajorFilter.disabled = nextState;
    if (repositoryCreditsFilter) repositoryCreditsFilter.disabled = nextState;
    if (repositoryMajorTrigger) repositoryMajorTrigger.disabled = nextState;
    if (repositoryCreditsTrigger) repositoryCreditsTrigger.disabled = nextState;
    if (programSelect) programSelect.disabled = nextState || !programs.length;
    if (majorSelect) majorSelect.disabled = nextState || !programs.length;
    if (cohortSelect) cohortSelect.disabled = nextState || !programs.length;
    if (publishButton) publishButton.disabled = nextState || !selectedProgram;
    if (addElectiveGroupButton) addElectiveGroupButton.disabled = nextState || !selectedProgram;
    if (addMandatoryGroupButton) addMandatoryGroupButton.disabled = nextState || !selectedProgram;
    if (programConfigSaveButton) programConfigSaveButton.disabled = nextState || !selectedProgram;
    if (createProgramButton) createProgramButton.disabled = nextState;
    if (confirmCreateProgramButton) confirmCreateProgramButton.disabled = nextState;
    if (createMajorSelect) createMajorSelect.disabled = nextState;
    if (createMajorTrigger) createMajorTrigger.disabled = nextState;
    if (createCohortInput) createCohortInput.disabled = nextState;
    if (createAcademicYearInput) createAcademicYearInput.disabled = nextState;
    if (requiredCreditsInput) requiredCreditsInput.disabled = nextState || !selectedProgram;
    if (mandatoryCreditsInput) mandatoryCreditsInput.disabled = nextState || !selectedProgram;
    if (electiveCreditsInput) electiveCreditsInput.disabled = nextState || !selectedProgram;
    if (plannedSemestersInput) plannedSemestersInput.disabled = nextState || !selectedProgram;
  }

  function openCreateProgramDrawer() {
    if (!createProgramDrawerOverlay || !createProgramDrawer) return;
    createProgramDrawerOverlay.classList.remove("opacity-0", "invisible");
    createProgramDrawerOverlay.classList.add("opacity-100", "visible");
    createProgramDrawer.classList.remove("translate-x-full");
    createProgramDrawer.classList.add("translate-x-0");
    document.body.classList.add("overflow-hidden");
  }

  function closeCreateProgramDrawer() {
    if (!createProgramDrawerOverlay || !createProgramDrawer) return;
    createProgramDrawerOverlay.classList.remove("opacity-100", "visible");
    createProgramDrawerOverlay.classList.add("opacity-0", "invisible");
    createProgramDrawer.classList.remove("translate-x-0");
    createProgramDrawer.classList.add("translate-x-full");
    document.body.classList.remove("overflow-hidden");
    closeCreateMajorDropdown();
    setCreateProgramDrawerMode("create");
  }

  function setCreateProgramDrawerMode(mode) {
    createProgramDrawerMode = mode === "edit" ? "edit" : "create";
    const isEdit = createProgramDrawerMode === "edit";

    if (createProgramDrawerTitle) {
      createProgramDrawerTitle.textContent = isEdit
        ? "Sửa thông tin chương trình đào tạo"
        : "Tạo chương trình đào tạo";
    }
    if (createProgramDrawerDescription) {
      createProgramDrawerDescription.textContent = isEdit
        ? "Cập nhật chuyên ngành, lớp/khoá, niên khóa và chỉ tiêu của chương trình hiện tại"
        : "Khởi tạo chương trình mới theo chuyên ngành, lớp/khoá và niên khóa";
    }
    if (confirmCreateProgramButton) {
      confirmCreateProgramButton.textContent = isEdit ? "Lưu cập nhật" : "Tạo chương trình";
    }
  }

  function fillCreateDrawerFromSelectedProgram() {
    if (!selectedProgram) return;
    renderCreateMajorOptions(String(selectedProgram.major || "").trim());
    if (createMajorSelect) {
      createMajorSelect.value = String(selectedProgram.major || "").trim();
    }
    syncCreateMajorDropdownUi();
    if (createCohortInput) {
      createCohortInput.value = String(selectedProgram.cohort || "").trim();
    }
    if (createAcademicYearInput) {
      createAcademicYearInput.value = String(selectedProgram.academic_year || "").trim();
    }
    if (createRequiredCreditsInput) {
      createRequiredCreditsInput.value = String((stats && stats.required_credits) || selectedProgram.required_credits || 0);
    }
    if (createMandatoryCreditsInput) {
      createMandatoryCreditsInput.value = String(
        (stats && stats.mandatory_credits) || selectedProgram.mandatory_credits || 0,
      );
    }
    if (createElectiveCreditsInput) {
      createElectiveCreditsInput.value = String((stats && stats.elective_credits) || selectedProgram.elective_credits || 0);
    }
    if (createPlannedSemestersInput) {
      createPlannedSemestersInput.value = String(
        (stats && stats.planned_semesters) || selectedProgram.planned_semesters || 0,
      );
    }
  }

  function submitCreateProgram() {
    if (isSyncing) return;
    const action = createProgramDrawerMode === "edit" ? updateTrainingProgramConfigFromDrawer : createTrainingProgram;
    const fallbackError =
      createProgramDrawerMode === "edit"
        ? "Không thể cập nhật thông tin chương trình đào tạo."
        : "Không thể tạo chương trình đào tạo.";
    action().catch(function (error) {
      window.alert(error.message || fallbackError);
    });
  }

  function clearCreateProgramValidation() {
    if (!createProgramDrawer) return;
    const errors = createProgramDrawer.querySelectorAll("[data-create-inline-error='true']");
    errors.forEach(function (node) {
      node.remove();
    });
    const invalidFields = createProgramDrawer.querySelectorAll("[data-create-invalid='true']");
    invalidFields.forEach(function (field) {
      clearCreateProgramFieldError(field);
    });
  }

  function clearCreateProgramFieldError(input) {
    if (!input) return;
    if (input.getAttribute("data-create-invalid") !== "true") return;
    input.removeAttribute("data-create-invalid");
    const visualTarget = input === createMajorSelect ? createMajorTrigger : input;
    if (visualTarget) {
      visualTarget.classList.remove("ring-2", "ring-red-400");
    }
    const messageAnchor = input === createMajorSelect ? createMajorDropdown : input;
    const next = messageAnchor ? messageAnchor.nextElementSibling : null;
    if (next && next.getAttribute("data-create-inline-error") === "true") {
      next.remove();
    }
  }

  function showCreateProgramFieldError(input, message) {
    if (!input || !message) return;
    clearCreateProgramFieldError(input);
    input.setAttribute("data-create-invalid", "true");
    const visualTarget = input === createMajorSelect ? createMajorTrigger : input;
    if (visualTarget) {
      visualTarget.classList.add("ring-2", "ring-red-400");
    }
    const error = document.createElement("p");
    error.setAttribute("data-create-inline-error", "true");
    error.className = "mt-1 text-xs text-red-500";
    error.textContent = message;
    const messageAnchor = input === createMajorSelect ? createMajorDropdown : input;
    messageAnchor.insertAdjacentElement("afterend", error);
  }

  function getCreateProgramFormData() {
    return {
      major: String(createMajorSelect ? createMajorSelect.value : "").trim(),
      cohort: String(createCohortInput ? createCohortInput.value : "").trim().toUpperCase(),
      academicYear: String(createAcademicYearInput ? createAcademicYearInput.value : "").trim(),
      requiredCredits: Number(createRequiredCreditsInput ? createRequiredCreditsInput.value : 0),
      mandatoryCredits: Number(createMandatoryCreditsInput ? createMandatoryCreditsInput.value : 0),
      electiveCredits: Number(createElectiveCreditsInput ? createElectiveCreditsInput.value : 0),
      plannedSemesters: Number(createPlannedSemestersInput ? createPlannedSemestersInput.value : 0),
    };
  }

  function validateCreateProgramForm() {
    const formData = getCreateProgramFormData();
    clearCreateProgramValidation();
    let hasError = false;

    if (!formData.major) {
      showCreateProgramFieldError(createMajorSelect, "Vui lòng chọn chuyên ngành.");
      hasError = true;
    }
    if (!formData.cohort) {
      showCreateProgramFieldError(createCohortInput, "Vui lòng nhập lớp/khoá.");
      hasError = true;
    }
    if (!formData.academicYear) {
      showCreateProgramFieldError(createAcademicYearInput, "Vui lòng nhập niên khóa.");
      hasError = true;
    }
    if (!Number.isFinite(formData.requiredCredits) || formData.requiredCredits <= 0) {
      showCreateProgramFieldError(createRequiredCreditsInput, "Tín chỉ yêu cầu phải lớn hơn 0.");
      hasError = true;
    }
    if (!Number.isFinite(formData.mandatoryCredits) || formData.mandatoryCredits <= 0) {
      showCreateProgramFieldError(createMandatoryCreditsInput, "Tín chỉ bắt buộc phải lớn hơn 0.");
      hasError = true;
    }
    if (!Number.isFinite(formData.electiveCredits) || formData.electiveCredits <= 0) {
      showCreateProgramFieldError(createElectiveCreditsInput, "Tín chỉ tự chọn phải lớn hơn 0.");
      hasError = true;
    }
    if (!Number.isFinite(formData.plannedSemesters) || formData.plannedSemesters <= 0) {
      showCreateProgramFieldError(createPlannedSemestersInput, "Số học kỳ dự kiến phải lớn hơn 0.");
      hasError = true;
    }

    if (hasError) {
      const firstInvalid = createProgramDrawer
        ? createProgramDrawer.querySelector("[data-create-invalid='true']")
        : null;
      if (firstInvalid && typeof firstInvalid.focus === "function") {
        firstInvalid.focus();
      }
      return null;
    }

    return formData;
  }

  function clearElectiveGroupModalValidation() {
    if (!electiveGroupForm) return;
    const errors = electiveGroupForm.querySelectorAll("[data-inline-error='true']");
    errors.forEach(function (node) {
      node.remove();
    });
    const invalidFields = electiveGroupForm.querySelectorAll("[data-invalid='true']");
    invalidFields.forEach(function (field) {
      field.removeAttribute("data-invalid");
      field.classList.remove("ring-2", "ring-red-400");
    });
  }

  function showElectiveGroupFieldError(input, message) {
    if (!input || !message) return;
    input.setAttribute("data-invalid", "true");
    input.classList.add("ring-2", "ring-red-400");
    const error = document.createElement("p");
    error.setAttribute("data-inline-error", "true");
    error.className = "mt-1 text-xs text-red-500";
    error.textContent = message;
    input.insertAdjacentElement("afterend", error);
  }

  function openElectiveGroupModal(context) {
    if (!electiveGroupModalOverlay || !electiveGroupModal) return;
    pendingElectiveGroupContext = context || null;
    clearElectiveGroupModalValidation();

    const isEditMode = context && context.mode === "edit_group";
    const groupType = context && context.groupType === "mandatory" ? "mandatory" : "elective";
    const typeLabel = groupType === "mandatory" ? "bắt buộc" : "tự chọn";
    if (electiveGroupModalTitle) {
      electiveGroupModalTitle.textContent = isEditMode
        ? `Cập nhật nhóm ${typeLabel}`
        : `Thiết lập nhóm ${typeLabel}`;
    }
    if (confirmElectiveGroupModalButton) {
      confirmElectiveGroupModalButton.textContent = isEditMode ? "Cập nhật" : "Xác nhận";
    }

    if (electiveGroupCodeInput) {
      electiveGroupCodeInput.value = isEditMode ? String(context.groupCode || "") : "";
    }
    if (electiveGroupRequiredCreditsInput) {
      electiveGroupRequiredCreditsInput.value = isEditMode
        ? String(Number(context.requiredCredits || 0) || 0)
        : "";
    }

    const hint = isEditMode
      ? `Chỉnh sửa thông tin nhóm ${typeLabel} hiện tại`
      : context && context.subjectCode
        ? `Môn đang chọn: ${context.subjectCode}${context.subjectName ? " - " + context.subjectName : ""}`
        : `Tạo mới nhóm ${typeLabel} cho chương trình hiện tại`;
    if (electiveGroupModalCourseHint) {
      electiveGroupModalCourseHint.textContent = hint;
    }

    electiveGroupModalOverlay.classList.remove("opacity-0", "invisible");
    electiveGroupModalOverlay.classList.add("opacity-100", "visible");
    electiveGroupModal.classList.remove("scale-95");
    electiveGroupModal.classList.add("scale-100");
    document.body.classList.add("overflow-hidden");

    if (electiveGroupCodeInput) {
      window.setTimeout(function () {
        electiveGroupCodeInput.focus();
      }, 20);
    }
  }

  function closeElectiveGroupModal() {
    if (!electiveGroupModalOverlay || !electiveGroupModal) return;
    electiveGroupModalOverlay.classList.remove("opacity-100", "visible");
    electiveGroupModalOverlay.classList.add("opacity-0", "invisible");
    electiveGroupModal.classList.remove("scale-100");
    electiveGroupModal.classList.add("scale-95");
    document.body.classList.remove("overflow-hidden");
    pendingElectiveGroupContext = null;
    clearElectiveGroupModalValidation();
    if (electiveGroupModalTitle) {
      electiveGroupModalTitle.textContent = "Thiết lập nhóm tự chọn";
    }
    if (confirmElectiveGroupModalButton) {
      confirmElectiveGroupModalButton.textContent = "Xác nhận";
    }
  }

  function resetCreateProgramForm() {
    clearCreateProgramValidation();
    renderCreateMajorOptions(selectedProgram ? String(selectedProgram.major || "").trim() : "");
    if (createCohortInput) {
      createCohortInput.value = "";
    }
    if (createAcademicYearInput) {
      createAcademicYearInput.value = "";
    }
    if (createRequiredCreditsInput) {
      createRequiredCreditsInput.value = "163";
    }
    if (createMandatoryCreditsInput) {
      createMandatoryCreditsInput.value = "119";
    }
    if (createElectiveCreditsInput) {
      createElectiveCreditsInput.value = "44";
    }
    if (createPlannedSemestersInput) {
      createPlannedSemestersInput.value = "12";
    }
  }

  function renderProgramOptions() {
    if (!programSelect) return;
    const previous = selectedProgram ? selectedProgram.id : null;
    programSelect.replaceChildren();

    programs.forEach(function (program) {
      const option = document.createElement("option");
      option.value = String(program.id);
      const restoredLabel = program.is_restored ? " [Đang khôi phục]" : "";
      option.textContent = String(program.label || "") + restoredLabel;
      if (previous && Number(previous) === Number(program.id)) {
        option.selected = true;
      }
      programSelect.appendChild(option);
    });

    if (!programs.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Chưa thiết lập chương trình";
      programSelect.appendChild(option);
    }
  }

  function getAvailableMajors() {
    return TRAINING_MAJOR_ORDER.slice();
  }

  function openPublishConfirmModal() {
    if (!publishConfirmModalOverlay || !publishConfirmModal) return;
    publishConfirmModalOverlay.classList.remove("opacity-0", "invisible");
    publishConfirmModalOverlay.classList.add("opacity-100", "visible");
    publishConfirmModal.classList.remove("scale-95");
    publishConfirmModal.classList.add("scale-100");
    document.body.classList.add("overflow-hidden");
  }

  function closePublishConfirmModal() {
    if (!publishConfirmModalOverlay || !publishConfirmModal) return;
    publishConfirmModalOverlay.classList.remove("opacity-100", "visible");
    publishConfirmModalOverlay.classList.add("opacity-0", "invisible");
    publishConfirmModal.classList.remove("scale-100");
    publishConfirmModal.classList.add("scale-95");
    document.body.classList.remove("overflow-hidden");
  }

  function requestPublishProgramConfirmation() {
    if (
      !publishConfirmModalOverlay ||
      !publishConfirmModal ||
      !closePublishConfirmModalButton ||
      !cancelPublishConfirmModalButton ||
      !confirmPublishConfirmModalButton
    ) {
      return Promise.resolve(window.confirm("Bạn có chắc chắn muốn công bố chương trình đào tạo này không?"));
    }

    openPublishConfirmModal();
    return new Promise(function (resolve) {
      let done = false;

      function finish(confirmed) {
        if (done) return;
        done = true;
        closePublishConfirmModal();
        closePublishConfirmModalButton.removeEventListener("click", onCancel);
        cancelPublishConfirmModalButton.removeEventListener("click", onCancel);
        confirmPublishConfirmModalButton.removeEventListener("click", onConfirm);
        publishConfirmModalOverlay.removeEventListener("click", onBackdropClick);
        resolve(confirmed);
      }

      function onCancel() {
        finish(false);
      }

      function onConfirm() {
        finish(true);
      }

      function onBackdropClick(event) {
        if (publishConfirmModal && !publishConfirmModal.contains(event.target)) {
          finish(false);
        }
      }

      closePublishConfirmModalButton.addEventListener("click", onCancel);
      cancelPublishConfirmModalButton.addEventListener("click", onCancel);
      confirmPublishConfirmModalButton.addEventListener("click", onConfirm);
      publishConfirmModalOverlay.addEventListener("click", onBackdropClick);
    });
  }

  function renderProgramState() {
    const hasProgram = Boolean(selectedProgram && Number(selectedProgram.id));
    const isRestoredProgram =
      hasProgram &&
      (Boolean(selectedProgram.is_restored) ||
        (initialRestoredFlag && Number(selectedProgram.id || 0) === initialProgramId));

    if (programSetupState) {
      programSetupState.classList.toggle("hidden", hasProgram);
    }
    if (knowledgeBlocks) {
      knowledgeBlocks.classList.toggle("hidden", !hasProgram);
    }
    if (backToProgramSetupButton) {
      backToProgramSetupButton.classList.toggle("hidden", !hasProgram);
    }

    if (currentProgramLabel) {
      if (hasProgram) {
        const major = String(selectedProgram.major || "").trim();
        const cohort = String(selectedProgram.cohort || "").trim();
        const academicYear = formatAcademicYearLabel(selectedProgram.academic_year || "");
        currentProgramLabel.innerHTML = `
          ${
            isRestoredProgram
              ? `
          <div class="mb-2 inline-flex w-fit items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-amber-700 dark:border-amber-900/30 dark:bg-amber-900/20 dark:text-amber-300">
            <span class="material-symbols-outlined text-[14px]">history</span>
            Bản đang khôi phục
          </div>
          `
              : ""
          }
          <p class="text-sm font-extrabold text-slate-900 dark:text-white leading-snug">
            Chuyên ngành:
            <span class="text-sky-700 dark:text-sky-300">${escapeHtml(major || "--")}</span>
          </p>
          <p class="mt-1 text-xs font-medium text-slate-600 dark:text-slate-300">
            Lớp/khoá: <span class="font-semibold text-slate-700 dark:text-slate-200">${escapeHtml(cohort || "--")}</span>
            <span class="mx-1.5 text-slate-400">•</span>
            Niên khóa: <span class="font-semibold text-slate-700 dark:text-slate-200">${escapeHtml(academicYear || "--")}</span>
          </p>
        `;
        currentProgramLabel.classList.toggle("ring-2", isRestoredProgram);
        currentProgramLabel.classList.toggle("ring-amber-300/70", isRestoredProgram);
        currentProgramLabel.classList.toggle("dark:ring-amber-700/40", isRestoredProgram);
        currentProgramLabel.classList.remove("hidden");
      } else {
        currentProgramLabel.innerHTML = "";
        currentProgramLabel.classList.add("hidden");
      }
    }

    renderPublishButtonState(isRestoredProgram);
  }

  function renderPublishButtonState(isRestoredProgram) {
    if (!publishButton) return;

    publishButton.className = "";
    publishButton.classList.add.apply(
      publishButton.classList,
      publishButtonBaseClasses.concat(isRestoredProgram ? publishButtonRestoredClasses : publishButtonDefaultClasses),
    );
    publishButton.textContent = "Công bố chương trình";
    publishButton.title = isRestoredProgram
      ? "Đây là bản đang khôi phục. Công bố để đưa chương trình này trở thành bản chính thức."
      : "Công bố chương trình đào tạo hiện tại.";
  }

  function renderMajorOptions() {
    if (!majorSelect) return;

    const majors = getAvailableMajors();
    const selectedMajor = selectedProgram ? normalizeMajorLabel(selectedProgram.major) : "";
    majorSelect.replaceChildren();

    if (!majors.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Chưa có chuyên ngành";
      majorSelect.appendChild(option);
      return;
    }

    majors.forEach(function (major, index) {
      const option = document.createElement("option");
      option.value = major;
      option.textContent = major;
      option.selected = selectedMajor ? selectedMajor === major : index === 0;
      majorSelect.appendChild(option);
    });
  }

  function renderCreateMajorOptions(preferredValue) {
    if (!createMajorSelect) return;
    const majors = getAvailableMajors();
    const preferred = normalizeMajorLabel(preferredValue);
    createMajorSelect.replaceChildren();

    if (!majors.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Chưa có chuyên ngành";
      createMajorSelect.appendChild(option);
      syncCreateMajorDropdownUi();
      return;
    }

    majors.forEach(function (major, index) {
      const option = document.createElement("option");
      option.value = major;
      option.textContent = major;
      option.selected = preferred ? preferred === major : index === 0;
      createMajorSelect.appendChild(option);
    });
    syncCreateMajorDropdownUi();
  }

  function renderCohortOptions() {
    if (!cohortSelect) return;

    const selectedMajor = majorSelect ? String(majorSelect.value || "").trim() : "";
    const selectedProgramId = selectedProgram ? Number(selectedProgram.id || 0) : 0;
    const programOptions = programs
      .filter(function (program) {
        return !selectedMajor || normalizeMajorLabel(program.major) === selectedMajor;
      })
      .sort(function (a, b) {
        const cohortA = String(a.cohort || "").trim();
        const cohortB = String(b.cohort || "").trim();
        const cohortCompare = cohortA.localeCompare(cohortB, "vi", { sensitivity: "base" });
        if (cohortCompare !== 0) return cohortCompare;
        const yearA = String(a.academic_year || "").trim();
        const yearB = String(b.academic_year || "").trim();
        return yearB.localeCompare(yearA, "vi", { sensitivity: "base" });
      });

    cohortSelect.replaceChildren();

    if (!programOptions.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Chưa có lớp/khoá";
      cohortSelect.appendChild(option);
      return;
    }

    programOptions.forEach(function (program, index) {
      const cohort = String(program.cohort || "").trim();
      const academicYear = String(program.academic_year || "").trim();
      const option = document.createElement("option");
      option.value = String(program.id || "");
      const restoredLabel = program.is_restored ? " • Đang khôi phục" : "";
      option.textContent = academicYear ? `${cohort} • ${academicYear}${restoredLabel}` : `${cohort}${restoredLabel}`;
      option.selected = selectedProgramId ? Number(program.id || 0) === selectedProgramId : index === 0;
      cohortSelect.appendChild(option);
    });
  }

  function getProgramIdFromSplitSelection() {
    return cohortSelect ? Number(cohortSelect.value || 0) : 0;
  }

  function renderRepositoryMajorOptions() {
    if (!repositoryMajorFilter) return;

    const previousValue = String(repositoryMajorFilter.value || "").trim().toLowerCase();
    const majors = getAvailableMajors();

    if (!majors.length) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = "Tất cả chuyên ngành";
      repositoryMajorFilter.replaceChildren(option);
      syncRepositoryMajorDropdownUi();
      return;
    }

    const fragment = document.createDocumentFragment();
    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = "Tất cả chuyên ngành";
    fragment.appendChild(allOption);
    majors.forEach(function (major) {
      const option = document.createElement("option");
      option.value = major;
      option.textContent = major;
      fragment.appendChild(option);
    });

    repositoryMajorFilter.replaceChildren(fragment);

    const matched = majors.find(function (major) {
      return major.trim().toLowerCase() === previousValue;
    });
    repositoryMajorFilter.value = matched || "";
    syncRepositoryMajorDropdownUi();
  }

  function renderRepositoryCreditOptions() {
    if (!repositoryCreditsFilter) return;

    const previousValue = String(repositoryCreditsFilter.value || "").trim();
    const creditValues = Array.from(
      new Set(
        repositorySubjects
          .map(function (subject) {
            return Number(subject.credits);
          })
          .filter(function (value) {
            return Number.isFinite(value) && value > 0;
          }),
      ),
    ).sort(function (a, b) {
      return a - b;
    });

    const fragment = document.createDocumentFragment();
    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = "Tín chỉ";
    fragment.appendChild(allOption);

    creditValues.forEach(function (credit) {
      const option = document.createElement("option");
      option.value = String(credit);
      option.textContent = `${credit} TC`;
      fragment.appendChild(option);
    });

    repositoryCreditsFilter.replaceChildren(fragment);

    const hasPrevious = creditValues.some(function (credit) {
      return String(credit) === previousValue;
    });
    repositoryCreditsFilter.value = hasPrevious ? previousValue : "";
    syncRepositoryCreditsDropdownUi();
  }

  function renderStats() {
    if (!stats) return;

    if (requiredCreditsStat) requiredCreditsStat.textContent = String(stats.required_credits || 0);
    if (mandatoryCreditsStat) mandatoryCreditsStat.textContent = String(stats.mandatory_credits || 0);
    if (electiveCreditsStat) electiveCreditsStat.textContent = String(stats.elective_credits || 0);
    if (plannedSemestersStat) plannedSemestersStat.textContent = String(stats.planned_semesters || 0);
    if (requiredCreditsInput) requiredCreditsInput.value = String(stats.required_credits || 0);
    if (mandatoryCreditsInput) mandatoryCreditsInput.value = String(stats.mandatory_credits || 0);
    if (electiveCreditsInput) electiveCreditsInput.value = String(stats.elective_credits || 0);
    if (plannedSemestersInput) plannedSemestersInput.value = String(stats.planned_semesters || 0);

    if (mandatorySummary) {
      mandatorySummary.textContent = `${mandatoryCourses.length} môn / ${formatCredit(stats.mandatory_actual_credits)}`;
    }
    if (electiveSummary) {
      electiveSummary.textContent = `${electiveCourses.length} môn / ${formatCredit(stats.elective_actual_credits)}`;
    }
    if (totalCoursesFooter) {
      totalCoursesFooter.textContent = String(stats.total_courses || 0);
    }
    if (totalCreditsFooter) {
      totalCreditsFooter.textContent = `${stats.total_actual_credits || 0}/${stats.required_credits || 0}`;
    }

    if (validityBadge) {
      const isValid = Boolean(stats.is_valid);
      validityBadge.className = isValid
        ? "flex items-center gap-2 text-green-400 bg-green-400/10 px-3 py-1 rounded-full text-sm"
        : "flex items-center gap-2 text-orange-300 bg-orange-400/10 px-3 py-1 rounded-full text-sm";
      validityBadge.innerHTML = `
        <span class="material-symbols-outlined text-base">${isValid ? "check_circle" : "error"}</span>
        <span>${isValid ? "Đã đủ điều kiện" : "Chưa đủ điều kiện"}</span>
      `;
    }
  }

  function renderSetupLastPublishedProgram(program) {
    if (!setupLastPublishedLabel) return;
    if (!program || !Number(program.id || 0)) {
      setupLastPublishedLabel.textContent = "";
      setupLastPublishedLabel.classList.add("hidden");
      return;
    }
    const major = String(program.major || "").trim() || "--";
    const cohort = String(program.cohort || "").trim() || "--";
    const academicYear = formatAcademicYearLabel(program.academic_year || "") || "--";
    setupLastPublishedLabel.textContent = `Đã công bố: ${major} • ${cohort} • Niên khóa ${academicYear}`;
    setupLastPublishedLabel.classList.remove("hidden");
  }

  function showProgramSetupState(lastPublishedProgram) {
    setForceSetupState(true);
    renderSetupLastPublishedProgram(lastPublishedProgram || null);
    selectedProgram = null;
    stats = {
      required_credits: 0,
      mandatory_credits: 0,
      elective_credits: 0,
      planned_semesters: 0,
      min_elective_credits: 0,
      mandatory_actual_credits: 0,
      elective_actual_credits: 0,
      total_actual_credits: 0,
      total_courses: 0,
      is_valid: false,
    };
    mandatoryCourses = [];
    mandatoryGroups = [];
    ungroupedMandatoryCourses = [];
    electiveCourses = [];
    electiveGroups = [];
    ungroupedElectiveCourses = [];
    activeMandatoryGroupId = 0;
    activeElectiveGroupId = 0;
    collapsedMandatoryGroupIds = new Set();
    collapsedElectiveGroupIds = new Set();

    renderProgramState();
    renderStats();
    renderProgramCourses();
    persistPageState();

    // Re-evaluate disabled states after dropping current program context.
    setSyncingState(true);
    setSyncingState(false);
  }

  function getProgramPublishIssues() {
    if (!stats) {
      return ["Chưa có dữ liệu chỉ tiêu chương trình."];
    }
    const requiredCredits = Number(stats.required_credits || 0);
    const totalActual = Number(stats.total_actual_credits || 0);
    const mandatoryRequired = Number(stats.mandatory_credits || 0);
    const mandatoryActual = Number(stats.mandatory_actual_credits || 0);
    const electiveRequired = Number(stats.elective_credits || 0);
    const electiveActual = Number(stats.elective_actual_credits || 0);

    if (requiredCredits <= 0 || mandatoryRequired <= 0 || electiveRequired <= 0) {
      return ["Chưa thiết lập đầy đủ chỉ tiêu tín chỉ (tổng, bắt buộc, tự chọn)."];
    }

    const issues = [];
    if (totalActual < requiredCredits) {
      issues.push(
        `Tổng tín chỉ hiện có chưa đủ (${totalActual}/${requiredCredits}). Thiếu ${requiredCredits - totalActual} TC.`,
      );
    }
    if (mandatoryActual < mandatoryRequired) {
      issues.push(
        `Khối bắt buộc chưa đủ (${mandatoryActual}/${mandatoryRequired}). Thiếu ${mandatoryRequired - mandatoryActual} TC.`,
      );
    }
    if (electiveActual < electiveRequired) {
      issues.push(
        `Khối tự chọn chưa đủ (${electiveActual}/${electiveRequired}). Thiếu ${electiveRequired - electiveActual} TC.`,
      );
    }
    return issues;
  }

  function pickElectiveGroupIdByPrompt() {
    if (
      activeElectiveGroupId &&
      electiveGroups.some(function (group) {
        return Number(group.id) === Number(activeElectiveGroupId);
      })
    ) {
      return Number(activeElectiveGroupId);
    }

    if (!Array.isArray(electiveGroups) || !electiveGroups.length) {
      window.alert("Bạn cần tạo mã nhóm tự chọn trước khi thêm môn.");
      return 0;
    }

    if (electiveGroups.length === 1) {
      return Number(electiveGroups[0].id || 0);
    }

    const guide = electiveGroups
      .map(function (group) {
        return `${group.group_code} (${group.required_credits} TC)`;
      })
      .join(", ");
    const input = window.prompt(`Chọn mã nhóm tự chọn (${guide}):`, electiveGroups[0].group_code || "");
    if (!input) return 0;
    const groupCode = String(input).trim().toUpperCase();
    const matched = electiveGroups.find(function (group) {
      return String(group.group_code || "").trim().toUpperCase() === groupCode;
    });
    if (!matched) {
      window.alert("Mã nhóm không hợp lệ.");
      return 0;
    }
    return Number(matched.id || 0);
  }

  function pickMandatoryGroupIdByPrompt() {
    if (
      activeMandatoryGroupId &&
      mandatoryGroups.some(function (group) {
        return Number(group.id) === Number(activeMandatoryGroupId);
      })
    ) {
      return Number(activeMandatoryGroupId);
    }

    if (!Array.isArray(mandatoryGroups) || !mandatoryGroups.length) {
      window.alert("Bạn cần tạo mã nhóm bắt buộc trước khi thêm môn.");
      return 0;
    }

    if (mandatoryGroups.length === 1) {
      return Number(mandatoryGroups[0].id || 0);
    }

    const guide = mandatoryGroups
      .map(function (group) {
        return `${group.group_code} (${group.required_credits} TC)`;
      })
      .join(", ");
    const input = window.prompt(`Chọn mã nhóm bắt buộc (${guide}):`, mandatoryGroups[0].group_code || "");
    if (!input) return 0;
    const groupCode = String(input).trim().toUpperCase();
    const matched = mandatoryGroups.find(function (group) {
      return String(group.group_code || "").trim().toUpperCase() === groupCode;
    });
    if (!matched) {
      window.alert("Mã nhóm không hợp lệ.");
      return 0;
    }
    return Number(matched.id || 0);
  }

  function createRepositoryItem(subject) {
    const wrapper = document.createElement("div");
    wrapper.className =
      "group flex items-center gap-3 p-3 rounded-lg border border-[#dbe0e6] dark:border-gray-700 bg-white dark:bg-gray-800 cursor-grab hover:border-primary/50 hover:shadow-md transition-all";

    const left = document.createElement("div");
    left.className = "text-gray-400";
    left.innerHTML = '<span class="material-symbols-outlined">drag_indicator</span>';

    const content = document.createElement("div");
    content.className = "flex-1 min-w-0";

    const isInProgram = Boolean(subject.in_program);
    const hasProgram = Boolean(selectedProgram);
    const actionWrap = document.createElement("div");
    actionWrap.className =
      "opacity-0 group-hover:opacity-100 transition-opacity flex gap-1 items-center shrink-0";
    actionWrap.classList.toggle("opacity-100", isInProgram || !hasProgram);

    function createAddButton(label, sectionType) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = label;
      button.className =
        "px-1.5 py-0.5 rounded text-[10px] leading-4 font-medium border border-primary/25 text-primary hover:bg-primary/10 transition-colors whitespace-nowrap";
      button.disabled = isInProgram || !hasProgram;
      button.classList.toggle("cursor-not-allowed", isInProgram || !hasProgram);
      button.classList.toggle("opacity-60", isInProgram || !hasProgram);
      button.title = !hasProgram
        ? "Vui lòng tạo chương trình đào tạo trước khi thêm môn học."
        : isInProgram
          ? "Môn học đã nằm trong chương trình."
          : label;
      button.addEventListener("click", function () {
        if (isInProgram || !hasProgram || isSyncing) return;
        let electiveGroupId = 0;
        let mandatoryGroupId = 0;
        if (sectionType === "elective") {
          electiveGroupId = pickElectiveGroupIdByPrompt();
          if (!electiveGroupId) return;
        } else if (sectionType === "mandatory") {
          mandatoryGroupId = Number(activeMandatoryGroupId || 0);
        }
        addSubjectToProgram(subject.id, sectionType, electiveGroupId, mandatoryGroupId).catch(function (error) {
          window.alert(error.message || "Không thể thêm môn học vào chương trình.");
        });
      });
      return button;
    }

    actionWrap.appendChild(createAddButton("Bắt buộc", "mandatory"));
    actionWrap.appendChild(createAddButton("Tự chọn", "elective"));

    const topRow = document.createElement("div");
    topRow.className = "flex items-center justify-between gap-2";

    const metaWrap = document.createElement("div");
    metaWrap.className = "flex items-center gap-2 min-w-0";

    const codeEl = document.createElement("p");
    codeEl.className = "text-xs font-bold text-primary shrink-0";
    codeEl.textContent = subject.subject_code;

    const badgeEl = document.createElement("span");
    badgeEl.className = getBlockBadgeClass(subject.knowledge_block);
    badgeEl.textContent = subject.knowledge_block_display;

    metaWrap.appendChild(codeEl);
    metaWrap.appendChild(badgeEl);
    topRow.appendChild(metaWrap);
    topRow.appendChild(actionWrap);

    const nameEl = document.createElement("p");
    nameEl.className = "text-sm font-semibold";
    const subjectNameText = document.createElement("span");
    subjectNameText.textContent = subject.subject_name;
    const courseTypeSuffix = document.createElement("span");
    const normalizedCourseType = String(subject.course_type || "BB").trim().toUpperCase() === "TC" ? "TC" : "BB";
    courseTypeSuffix.className = "ml-1 font-normal text-xs text-[#617289] whitespace-nowrap";
    courseTypeSuffix.textContent = "(" + normalizedCourseType + ")";
    nameEl.appendChild(subjectNameText);
    nameEl.appendChild(courseTypeSuffix);

    const subWrap = document.createElement("div");
    subWrap.className = "text-xs text-[#617289] text-left";

    const majorsDisplay = Array.isArray(subject.majors_display) ? subject.majors_display : [];
    let majorLines = majorsDisplay
      .map(function (item) {
        return String(item || "").replace(/[.,;:\/]+$/g, "").trim();
      })
      .filter(Boolean);
    if (!majorLines.length) {
      const displayMajor = String(subject.display_major || "").trim();
      const majorText = displayMajor || normalizeMajorLabel(subject.major) || "Môn học chung";
      majorLines = majorText
        .split(/\s*(?:•|\/|,)\s*/)
        .map(function (item) {
          return String(item || "").replace(/[.,;:\/]+$/g, "").trim();
        })
        .filter(Boolean);
    }

    const majorPrefix = `${subject.credits} tín chỉ -`;
    const normalizedMajors = majorLines.length ? majorLines : ["Môn học chung"];

    const majorGrid = document.createElement("div");
    majorGrid.className = "grid grid-cols-[auto_1fr] gap-x-1 leading-4";

    const firstPrefix = document.createElement("span");
    firstPrefix.className = "leading-4 text-left whitespace-nowrap";
    firstPrefix.textContent = majorPrefix;
    majorGrid.appendChild(firstPrefix);

    const firstMajor = document.createElement("span");
    firstMajor.className = "leading-4 text-left";
    firstMajor.textContent = normalizedMajors[0];
    majorGrid.appendChild(firstMajor);

    normalizedMajors.slice(1).forEach(function (line) {
      const emptyPrefix = document.createElement("span");
      emptyPrefix.className = "leading-4 text-left whitespace-nowrap";
      emptyPrefix.textContent = "";
      majorGrid.appendChild(emptyPrefix);

      const majorLine = document.createElement("span");
      majorLine.className = "leading-4 text-left";
      majorLine.textContent = line;
      majorGrid.appendChild(majorLine);
    });

    subWrap.appendChild(majorGrid);

    content.appendChild(topRow);
    content.appendChild(nameEl);
    content.appendChild(subWrap);

    wrapper.appendChild(left);
    wrapper.appendChild(content);
    const canDragToProgram = Boolean(selectedProgram) && !Boolean(subject.in_program);
    wrapper.draggable = canDragToProgram;
    if (canDragToProgram) {
      wrapper.addEventListener("dragstart", function (event) {
        if (!event.dataTransfer) return;
        const subjectIdText = String(subject.id || 0);
        draggingRepositorySubjectId = Number.parseInt(subjectIdText, 10) || 0;
        event.dataTransfer.setData(REPOSITORY_DRAG_MIME, subjectIdText);
        event.dataTransfer.setData("text/plain", REPOSITORY_DRAG_TEXT_PREFIX + subjectIdText);
        event.dataTransfer.effectAllowed = "copy";
        wrapper.classList.add("opacity-60");
      });
      wrapper.addEventListener("dragend", function () {
        draggingRepositorySubjectId = 0;
        wrapper.classList.remove("opacity-60");
      });
    }
    return wrapper;
  }

  function parseDraggedRepositorySubjectId(event) {
    if (Number(draggingRepositorySubjectId || 0) > 0) {
      return Number(draggingRepositorySubjectId || 0);
    }
    const transfer = event && event.dataTransfer ? event.dataTransfer : null;
    if (!transfer) return 0;
    const rawCustom = String(transfer.getData(REPOSITORY_DRAG_MIME) || "").trim();
    let subjectId = Number.parseInt(rawCustom, 10) || 0;
    if (subjectId <= 0) {
      const rawText = String(transfer.getData("text/plain") || "").trim();
      if (rawText.startsWith(REPOSITORY_DRAG_TEXT_PREFIX)) {
        subjectId = Number.parseInt(rawText.slice(REPOSITORY_DRAG_TEXT_PREFIX.length), 10) || 0;
      } else {
        subjectId = Number.parseInt(rawText, 10) || 0;
      }
    }
    return subjectId > 0 ? subjectId : 0;
  }

  function bindRepositoryDropZone(element, onDropSubject) {
    if (!element || typeof onDropSubject !== "function") return;
    if (element.dataset.repositoryDropBound === "1") return;
    element.dataset.repositoryDropBound = "1";
    let dragDepth = 0;

    function setHighlight(active) {
      element.classList.toggle("ring-2", active);
      element.classList.toggle("ring-primary/40", active);
      element.classList.toggle("bg-primary/5", active);
    }

    element.addEventListener("dragenter", function (event) {
      const subjectId = Number(draggingRepositorySubjectId || 0);
      if (!subjectId) return;
      dragDepth += 1;
      event.preventDefault();
      setHighlight(true);
    });

    element.addEventListener("dragover", function (event) {
      const subjectId = Number(draggingRepositorySubjectId || 0);
      if (!subjectId) return;
      event.preventDefault();
      if (event.dataTransfer) {
        event.dataTransfer.dropEffect = "copy";
      }
    });

    element.addEventListener("dragleave", function () {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) {
        setHighlight(false);
      }
    });

    element.addEventListener("drop", function (event) {
      const subjectId = parseDraggedRepositorySubjectId(event);
      dragDepth = 0;
      setHighlight(false);
      if (!subjectId || isSyncing) return;
      event.preventDefault();
      onDropSubject(subjectId);
    });
  }

  function createProgramCourseRow(programCourse, canMoveTo) {
    const subject = programCourse.subject;
    const row = document.createElement("div");
    row.className =
      "flex items-center gap-4 p-3 border border-[#dbe0e6] dark:border-gray-700 rounded-lg bg-white dark:bg-gray-800 group";

    row.innerHTML = `
      <span class="material-symbols-outlined text-gray-400 cursor-grab">drag_indicator</span>
      <button
        type="button"
        class="w-16 text-left font-bold text-xs text-primary hover:underline training-course-code-trigger"
      >
        ${subject.subject_code}
      </button>
      <span class="${getBlockBadgeClass(subject.knowledge_block)}">${subject.knowledge_block_display}</span>
      <div class="flex-1 font-medium text-sm">${subject.subject_name}</div>
      <div class="w-16 text-right text-sm font-bold">${subject.credits} TC</div>
    `;

    const codeTrigger = row.querySelector(".training-course-code-trigger");
    if (codeTrigger) {
      codeTrigger.addEventListener("click", function () {
        if (isSyncing || !selectedProgram) return;
        const groupType = String(programCourse.section_type || "") === "mandatory" ? "mandatory" : "elective";
        openElectiveGroupModal({
          groupType: groupType,
          programCourseId: Number(programCourse.id),
          subjectCode: subject.subject_code,
          subjectName: subject.subject_name,
        });
      });
    }

    const actionWrap = document.createElement("div");
    actionWrap.className = "flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity";

    if (canMoveTo) {
      const moveBtn = document.createElement("button");
      moveBtn.type = "button";
      moveBtn.className =
        "p-1.5 text-gray-500 hover:text-primary hover:bg-gray-100 dark:hover:bg-gray-700 rounded";
      moveBtn.innerHTML = '<span class="material-symbols-outlined text-base">swap_horiz</span>';
      moveBtn.addEventListener("click", function () {
        if (isSyncing) return;
        const payload = { section_type: canMoveTo };
        if (canMoveTo === "elective") {
          const groupId = pickElectiveGroupIdByPrompt();
          if (!groupId) return;
          payload.elective_group_id = groupId;
        }
        updateProgramCourse(programCourse.id, payload).catch(function (error) {
          window.alert(error.message || "Không thể cập nhật môn học trong chương trình.");
        });
      });
      actionWrap.appendChild(moveBtn);
    }

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "p-1.5 text-red-500 hover:bg-red-50 dark:hover:bg-red-900/20 rounded";
    removeBtn.innerHTML = '<span class="material-symbols-outlined text-base">delete</span>';
    removeBtn.addEventListener("click", function () {
      if (isSyncing) return;
      deleteProgramCourse(programCourse.id).catch(function (error) {
        window.alert(error.message || "Không thể xóa môn học khỏi chương trình.");
      });
    });
    actionWrap.appendChild(removeBtn);

    row.appendChild(actionWrap);
    return row;
  }

  function getFilteredRepositorySubjects() {
    function normalizeRepositoryMajorLines(subject) {
      const majors = [];
      const fromArray = Array.isArray(subject.majors_display) ? subject.majors_display : [];
      fromArray.forEach(function (item) {
        const normalized = normalizeMajorLabel(String(item || "").trim());
        if (normalized) majors.push(normalized);
      });
      const displayMajor = normalizeMajorLabel(String(subject.display_major || "").trim());
      if (displayMajor) majors.push(displayMajor);
      const major = normalizeMajorLabel(String(subject.major || "").trim());
      if (major) majors.push(major);
      const unique = [];
      majors.forEach(function (item) {
        const key = String(item || "").trim().toLowerCase();
        if (!key) return;
        if (!unique.some(function (existing) { return existing.toLowerCase() === key; })) {
          unique.push(item);
        }
      });
      return unique.length ? unique : ["Môn học chung"];
    }

    function isCommonRepositoryMajorLabel(value) {
      const key = String(value || "")
        .trim()
        .toLowerCase()
        .normalize("NFD")
        .replace(/[\u0300-\u036f]/g, "")
        .replace(/đ/g, "d")
        .replace(/[^a-z0-9\s]/g, " ")
        .replace(/\s+/g, " ")
        .trim();
      return !key || key === "mon hoc chung" || key === "chuong trinh chung";
    }

    function getMergedRepositorySubjects(subjects) {
      const COMMON_MAJOR_THRESHOLD = 6;
      const byCode = new Map();
      subjects.forEach(function (subject) {
        const codeKey = String(subject.subject_code || "").trim().toUpperCase();
        const mergeKey = codeKey || String(subject.id || "");
        if (!mergeKey) return;
        const majorLines = normalizeRepositoryMajorLines(subject);
        if (!byCode.has(mergeKey)) {
          const majorKeySet = new Set(
            majorLines
              .map(function (item) {
                return String(item || "").trim().toLowerCase();
              })
              .filter(Boolean),
          );
          byCode.set(mergeKey, {
            ...subject,
            subject_code: codeKey || String(subject.subject_code || "").trim(),
            majors_display: majorLines.slice(),
            display_major: majorLines.join(" • "),
            _major_key_set: majorKeySet,
            _has_common_major: majorLines.some(isCommonRepositoryMajorLabel),
          });
          return;
        }
        const existing = byCode.get(mergeKey);
        existing.in_program = Boolean(existing.in_program) || Boolean(subject.in_program);
        majorLines.forEach(function (line) {
          const majorKey = String(line || "").trim().toLowerCase();
          if (!majorKey || existing._major_key_set.has(majorKey)) return;
          existing._major_key_set.add(majorKey);
          existing.majors_display.push(line);
          if (isCommonRepositoryMajorLabel(line)) {
            existing._has_common_major = true;
          }
        });
        existing.display_major = existing.majors_display.join(" • ");
      });
      return Array.from(byCode.values()).map(function (item) {
        const majorCount = Array.isArray(item.majors_display)
          ? item.majors_display.filter(function (line) {
              return !isCommonRepositoryMajorLabel(line);
            }).length
          : 0;
        if (item._has_common_major || majorCount >= COMMON_MAJOR_THRESHOLD) {
          item.majors_display = ["Môn học chung"];
          item.display_major = "Môn học chung";
        }
        const { _major_key_set, _has_common_major, ...subject } = item;
        return subject;
      });
    }

    const keyword = repositorySearchInput ? repositorySearchInput.value.trim().toLowerCase() : "";
    const majorValue = repositoryMajorFilter
      ? normalizeMajorLabel(repositoryMajorFilter.value).trim().toLowerCase()
      : "";
    const selectedCredits = repositoryCreditsFilter ? String(repositoryCreditsFilter.value || "").trim() : "";
    const creditNumber = selectedCredits ? Number(selectedCredits) : 0;
    const mergedSubjects = getMergedRepositorySubjects(repositorySubjects);

    return mergedSubjects.filter(function (subject) {
      const matchKeyword =
        !keyword ||
        subject.subject_code.toLowerCase().includes(keyword) ||
        subject.subject_name.toLowerCase().includes(keyword);

      const majorCandidates = normalizeRepositoryMajorLines(subject);
      const hasCommonMajor = majorCandidates.some(function (majorLine) {
        return isCommonRepositoryMajorLabel(majorLine);
      });
      const matchMajor =
        !majorValue ||
        hasCommonMajor ||
        majorCandidates.some(function (majorLine) {
          return String(majorLine || "").trim().toLowerCase() === majorValue;
        });
      const matchCredits = !selectedCredits || Number(subject.credits) === creditNumber;
      return matchKeyword && matchMajor && matchCredits;
    });
  }

  function renderRepository() {
    if (!repositoryList) return;
    const filtered = getFilteredRepositorySubjects();
    const fragment = document.createDocumentFragment();

    if (!filtered.length) {
      const empty = document.createElement("div");
      empty.className = "text-center text-sm text-[#617289] py-6";
      empty.textContent = "Không có môn học phù hợp.";
      fragment.appendChild(empty);
    } else {
      filtered.forEach(function (subject) {
        fragment.appendChild(createRepositoryItem(subject));
      });
    }

    repositoryList.replaceChildren(fragment);
  }

  function renderProgramCourses() {
    if (!mandatoryList || !electiveList) return;
    const mandatoryFragment = document.createDocumentFragment();
    const electiveFragment = document.createDocumentFragment();

    if (!mandatoryCourses.length && !mandatoryGroups.length) {
      const empty = document.createElement("div");
      empty.className = "text-center text-sm text-[#617289] py-4";
      empty.textContent = "Chưa có môn bắt buộc.";
      mandatoryFragment.appendChild(empty);
    } else {
      mandatoryGroups.forEach(function (group) {
        const groupId = Number(group.id || 0);
        const isGroupCollapsed = collapsedMandatoryGroupIds.has(groupId);
        const groupWrap = document.createElement("div");
        const isActiveGroup = Number(group.id) === Number(activeMandatoryGroupId);
        groupWrap.className = isActiveGroup
          ? "mb-3 rounded-lg border border-primary/50 dark:border-primary shadow-sm"
          : "mb-3 rounded-lg border border-[#dbe0e6] dark:border-gray-700";

        const groupHead = document.createElement("div");
        groupHead.className =
          "flex items-center justify-between px-3 py-2 bg-primary/5 dark:bg-primary/10 border-b border-[#dbe0e6] dark:border-gray-700";
        const groupLeft = document.createElement("div");
        groupLeft.className = "flex items-center gap-1.5 min-w-0";

        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className =
          "inline-flex items-center justify-center size-6 rounded hover:bg-primary/10 dark:hover:bg-primary/20";
        toggleBtn.title = isGroupCollapsed ? "Mở nhóm" : "Đóng nhóm";
        toggleBtn.setAttribute("aria-label", isGroupCollapsed ? "Mở nhóm" : "Đóng nhóm");
        const toggleIcon = document.createElement("span");
        toggleIcon.className = "material-symbols-outlined text-base transition-transform";
        toggleIcon.textContent = "keyboard_arrow_down";
        toggleIcon.classList.toggle("rotate-180", !isGroupCollapsed);
        toggleBtn.appendChild(toggleIcon);
        toggleBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (isGroupCollapsed) {
            collapsedMandatoryGroupIds.delete(groupId);
          } else {
            collapsedMandatoryGroupIds.add(groupId);
          }
          persistPageState();
          renderProgramCourses();
        });

        const groupTitle = document.createElement("div");
        groupTitle.className = "text-sm font-semibold text-primary dark:text-sky-300 truncate";
        groupTitle.textContent = `${group.group_code} · Đạt tối thiểu ${group.required_credits} TC`;
        groupLeft.appendChild(toggleBtn);
        groupLeft.appendChild(groupTitle);

        const groupRight = document.createElement("div");
        groupRight.className = "flex items-center gap-2";

        const groupSummary = document.createElement("div");
        groupSummary.className = "text-xs text-[#617289]";
        groupSummary.textContent = `${group.courses.length} môn / ${group.actual_credits} TC`;

        const chooseBtn = document.createElement("button");
        chooseBtn.type = "button";
        chooseBtn.className = isActiveGroup
          ? "px-2 py-0.5 text-[10px] rounded border border-primary bg-primary text-white"
          : "px-2 py-0.5 text-[10px] rounded border border-primary/30 text-primary hover:bg-primary/10";
        chooseBtn.textContent = isActiveGroup ? "Đang chọn" : "Chọn nhóm";
        chooseBtn.disabled = isActiveGroup;
        chooseBtn.addEventListener("click", function () {
          activeMandatoryGroupId = Number(group.id);
          persistPageState();
          renderProgramCourses();
        });

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className =
          "inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 text-[#617289] hover:bg-slate-50 hover:text-primary transition-colors";
        editBtn.title = "Sửa nhóm";
        editBtn.setAttribute("aria-label", "Sửa nhóm");
        editBtn.innerHTML = '<span class="material-symbols-outlined text-[18px]">edit</span>';
        editBtn.addEventListener("click", function () {
          if (isSyncing) return;
          openElectiveGroupModal({
            mode: "edit_group",
            groupType: "mandatory",
            groupId: Number(group.id || 0),
            groupCode: String(group.group_code || "").trim().toUpperCase(),
            requiredCredits: Number(group.required_credits || 0),
          });
        });

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className =
          "inline-flex h-7 w-7 items-center justify-center rounded border border-red-200 text-red-600 hover:bg-red-50 transition-colors";
        deleteBtn.title = "Xóa nhóm";
        deleteBtn.setAttribute("aria-label", "Xóa nhóm");
        deleteBtn.innerHTML = '<span class="material-symbols-outlined text-[18px]">delete</span>';
        deleteBtn.addEventListener("click", function () {
          if (isSyncing) return;
          deleteMandatoryGroup(group.id).catch(function (error) {
            window.alert(error.message || "Không thể xóa mã nhóm bắt buộc.");
          });
        });

        groupRight.appendChild(groupSummary);
        groupRight.appendChild(chooseBtn);
        groupRight.appendChild(editBtn);
        groupRight.appendChild(deleteBtn);
        groupHead.appendChild(groupLeft);
        groupHead.appendChild(groupRight);

        const groupBody = document.createElement("div");
        groupBody.className = "p-2 space-y-2";
        groupBody.classList.toggle("hidden", isGroupCollapsed);
        bindRepositoryDropZone(groupBody, function (subjectId) {
          if (!selectedProgram) return;
          addSubjectToProgram(subjectId, "mandatory", 0, Number(group.id || 0)).catch(function (error) {
            window.alert(error.message || "Không thể thêm môn học vào nhóm bắt buộc.");
          });
        });
        if (!group.courses.length) {
          const emptyInGroup = document.createElement("div");
          emptyInGroup.className = "text-center text-xs text-[#617289] py-2";
          emptyInGroup.textContent = "Chưa có môn trong nhóm.";
          groupBody.appendChild(emptyInGroup);
        } else {
          group.courses.forEach(function (item) {
            groupBody.appendChild(createProgramCourseRow(item, "elective"));
          });
        }

        groupWrap.appendChild(groupHead);
        groupWrap.appendChild(groupBody);
        mandatoryFragment.appendChild(groupWrap);
      });

      if (mandatoryGroups.length || (Array.isArray(ungroupedMandatoryCourses) && ungroupedMandatoryCourses.length)) {
        const ungroupedCount = Array.isArray(ungroupedMandatoryCourses) ? ungroupedMandatoryCourses.length : 0;
        const ungroupedCredits = (Array.isArray(ungroupedMandatoryCourses) ? ungroupedMandatoryCourses : []).reduce(
          function (total, item) {
            const subjectCredits = Number(item && item.subject ? item.subject.credits || 0 : 0);
            return total + subjectCredits;
          },
          0,
        );
        const isNoGroupSelected = !Number(activeMandatoryGroupId || 0);

        const ungroupedWrap = document.createElement("div");
        ungroupedWrap.className = isNoGroupSelected
          ? "mb-3 rounded-lg border border-primary/50 dark:border-primary shadow-sm"
          : "mb-3 rounded-lg border border-[#dbe0e6] dark:border-gray-700";

        const ungroupedHead = document.createElement("div");
        ungroupedHead.className =
          "flex items-center justify-between px-3 py-2 bg-primary/5 dark:bg-primary/10 border-b border-[#dbe0e6] dark:border-gray-700";

        const ungroupedLeft = document.createElement("div");
        ungroupedLeft.className = "flex items-center gap-1.5 min-w-0";

        const ungroupedToggleBtn = document.createElement("button");
        ungroupedToggleBtn.type = "button";
        ungroupedToggleBtn.className =
          "inline-flex items-center justify-center size-6 rounded hover:bg-primary/10 dark:hover:bg-primary/20";
        ungroupedToggleBtn.title = isUngroupedMandatoryCollapsed ? "Mở nhóm" : "Đóng nhóm";
        ungroupedToggleBtn.setAttribute("aria-label", isUngroupedMandatoryCollapsed ? "Mở nhóm" : "Đóng nhóm");
        const ungroupedToggleIcon = document.createElement("span");
        ungroupedToggleIcon.className = "material-symbols-outlined text-base transition-transform";
        ungroupedToggleIcon.textContent = "keyboard_arrow_down";
        ungroupedToggleIcon.classList.toggle("rotate-180", !isUngroupedMandatoryCollapsed);
        ungroupedToggleBtn.appendChild(ungroupedToggleIcon);
        ungroupedToggleBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          isUngroupedMandatoryCollapsed = !isUngroupedMandatoryCollapsed;
          persistPageState();
          renderProgramCourses();
        });

        const ungroupedTitle = document.createElement("div");
        ungroupedTitle.className = "text-sm font-semibold text-primary dark:text-sky-300 truncate";
        ungroupedTitle.textContent = "Bắt buộc chung";

        const ungroupedRight = document.createElement("div");
        ungroupedRight.className = "flex items-center gap-2";

        const ungroupedSummary = document.createElement("div");
        ungroupedSummary.className = "text-xs text-[#617289]";
        ungroupedSummary.textContent = `${ungroupedCount} môn / ${ungroupedCredits} TC`;

        const ungroupedChooseBtn = document.createElement("button");
        ungroupedChooseBtn.type = "button";
        ungroupedChooseBtn.className = isNoGroupSelected
          ? "px-2 py-0.5 text-[10px] rounded border border-primary bg-primary text-white"
          : "px-2 py-0.5 text-[10px] rounded border border-primary/30 text-primary hover:bg-primary/10";
        ungroupedChooseBtn.textContent = isNoGroupSelected ? "Đang chọn" : "Chọn nhóm";
        ungroupedChooseBtn.disabled = isNoGroupSelected;
        ungroupedChooseBtn.addEventListener("click", function () {
          activeMandatoryGroupId = 0;
          persistPageState();
          renderProgramCourses();
        });

        ungroupedLeft.appendChild(ungroupedToggleBtn);
        ungroupedLeft.appendChild(ungroupedTitle);
        ungroupedRight.appendChild(ungroupedSummary);
        ungroupedRight.appendChild(ungroupedChooseBtn);
        ungroupedHead.appendChild(ungroupedLeft);
        ungroupedHead.appendChild(ungroupedRight);

        const ungroupedBody = document.createElement("div");
        ungroupedBody.className = "p-2 space-y-2";
        ungroupedBody.classList.toggle("hidden", isUngroupedMandatoryCollapsed);
        bindRepositoryDropZone(ungroupedBody, function (subjectId) {
          if (!selectedProgram) return;
          addSubjectToProgram(subjectId, "mandatory", 0, 0).catch(function (error) {
            window.alert(error.message || "Không thể thêm môn học vào nhóm bắt buộc.");
          });
        });
        if (!ungroupedCount) {
          const ungroupedEmpty = document.createElement("div");
          ungroupedEmpty.className = "text-center text-xs text-[#617289] py-2";
          ungroupedEmpty.textContent = "Chưa có môn trong nhóm.";
          ungroupedBody.appendChild(ungroupedEmpty);
        } else {
          ungroupedMandatoryCourses.forEach(function (item) {
            ungroupedBody.appendChild(createProgramCourseRow(item, "elective"));
          });
        }

        ungroupedWrap.appendChild(ungroupedHead);
        ungroupedWrap.appendChild(ungroupedBody);
        mandatoryFragment.appendChild(ungroupedWrap);
      }
    }

    if (!electiveCourses.length && !electiveGroups.length) {
      const empty = document.createElement("div");
      empty.className = "text-center text-sm text-[#617289] py-4";
      empty.textContent = "Chưa có môn tự chọn.";
      electiveFragment.appendChild(empty);
    } else {
      electiveGroups.forEach(function (group) {
        const groupId = Number(group.id || 0);
        const isGroupCollapsed = collapsedElectiveGroupIds.has(groupId);
        const groupWrap = document.createElement("div");
        const isActiveGroup = Number(group.id) === Number(activeElectiveGroupId);
        groupWrap.className = isActiveGroup
          ? "mb-3 rounded-lg border border-green-400 dark:border-green-500 shadow-sm"
          : "mb-3 rounded-lg border border-[#dbe0e6] dark:border-gray-700";

        const groupHead = document.createElement("div");
        groupHead.className =
          "flex items-center justify-between px-3 py-2 bg-green-50/70 dark:bg-green-900/20 border-b border-[#dbe0e6] dark:border-gray-700";
        const groupLeft = document.createElement("div");
        groupLeft.className = "flex items-center gap-1.5 min-w-0";

        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className =
          "inline-flex items-center justify-center size-6 rounded hover:bg-green-100/70 dark:hover:bg-green-800/40";
        toggleBtn.title = isGroupCollapsed ? "Mở nhóm" : "Đóng nhóm";
        toggleBtn.setAttribute("aria-label", isGroupCollapsed ? "Mở nhóm" : "Đóng nhóm");
        const toggleIcon = document.createElement("span");
        toggleIcon.className = "material-symbols-outlined text-base transition-transform";
        toggleIcon.textContent = "keyboard_arrow_down";
        toggleIcon.classList.toggle("rotate-180", !isGroupCollapsed);
        toggleBtn.appendChild(toggleIcon);
        toggleBtn.addEventListener("click", function (event) {
          event.preventDefault();
          event.stopPropagation();
          if (isGroupCollapsed) {
            collapsedElectiveGroupIds.delete(groupId);
          } else {
            collapsedElectiveGroupIds.add(groupId);
          }
          persistPageState();
          renderProgramCourses();
        });

        const groupTitle = document.createElement("div");
        groupTitle.className = "text-sm font-semibold text-green-700 dark:text-green-300 truncate";
        groupTitle.textContent = `${group.group_code} · Đạt tối thiểu ${group.required_credits} TC`;
        groupLeft.appendChild(toggleBtn);
        groupLeft.appendChild(groupTitle);

        const groupRight = document.createElement("div");
        groupRight.className = "flex items-center gap-2";

        const groupSummary = document.createElement("div");
        groupSummary.className = "text-xs text-[#617289]";
        groupSummary.textContent = `${group.courses.length} môn / ${group.actual_credits} TC`;

        const chooseBtn = document.createElement("button");
        chooseBtn.type = "button";
        chooseBtn.className = isActiveGroup
          ? "px-2 py-0.5 text-[10px] rounded border border-green-600 bg-green-600 text-white"
          : "px-2 py-0.5 text-[10px] rounded border border-green-300 text-green-700 hover:bg-green-100";
        chooseBtn.textContent = isActiveGroup ? "Đang chọn" : "Chọn nhóm";
        chooseBtn.disabled = isActiveGroup;
        chooseBtn.addEventListener("click", function () {
          activeElectiveGroupId = Number(group.id);
          persistPageState();
          renderProgramCourses();
        });

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className =
          "inline-flex h-7 w-7 items-center justify-center rounded border border-slate-200 text-[#617289] hover:bg-slate-50 hover:text-primary transition-colors";
        editBtn.title = "Sửa nhóm";
        editBtn.setAttribute("aria-label", "Sửa nhóm");
        editBtn.innerHTML = '<span class="material-symbols-outlined text-[18px]">edit</span>';
        editBtn.addEventListener("click", function () {
          if (isSyncing) return;
          openElectiveGroupModal({
            mode: "edit_group",
            groupType: "elective",
            groupId: Number(group.id || 0),
            groupCode: String(group.group_code || "").trim().toUpperCase(),
            requiredCredits: Number(group.required_credits || 0),
          });
        });

        const deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className =
          "inline-flex h-7 w-7 items-center justify-center rounded border border-red-200 text-red-600 hover:bg-red-50 transition-colors";
        deleteBtn.title = "Xóa nhóm";
        deleteBtn.setAttribute("aria-label", "Xóa nhóm");
        deleteBtn.innerHTML = '<span class="material-symbols-outlined text-[18px]">delete</span>';
        deleteBtn.addEventListener("click", function () {
          if (isSyncing) return;
          deleteElectiveGroup(group.id).catch(function (error) {
            window.alert(error.message || "Không thể xóa mã nhóm tự chọn.");
          });
        });

        groupRight.appendChild(groupSummary);
        groupRight.appendChild(chooseBtn);
        groupRight.appendChild(editBtn);
        groupRight.appendChild(deleteBtn);
        groupHead.appendChild(groupLeft);
        groupHead.appendChild(groupRight);

        const groupBody = document.createElement("div");
        groupBody.className = "p-2 space-y-2";
        groupBody.classList.toggle("hidden", isGroupCollapsed);
        bindRepositoryDropZone(groupBody, function (subjectId) {
          if (!selectedProgram) return;
          addSubjectToProgram(subjectId, "elective", Number(group.id || 0), 0).catch(function (error) {
            window.alert(error.message || "Không thể thêm môn học vào nhóm tự chọn.");
          });
        });
        if (!group.courses.length) {
          const emptyInGroup = document.createElement("div");
          emptyInGroup.className = "text-center text-xs text-[#617289] py-2";
          emptyInGroup.textContent = "Chưa có môn trong nhóm.";
          groupBody.appendChild(emptyInGroup);
        } else {
          group.courses.forEach(function (item) {
            groupBody.appendChild(createProgramCourseRow(item, "mandatory"));
          });
        }

        groupWrap.appendChild(groupHead);
        groupWrap.appendChild(groupBody);
        electiveFragment.appendChild(groupWrap);
      });

      if (Array.isArray(ungroupedElectiveCourses) && ungroupedElectiveCourses.length) {
        const ungroupedWrap = document.createElement("div");
        ungroupedWrap.className = "mb-2 rounded-lg border border-dashed border-[#dbe0e6] dark:border-gray-700 p-2";
        const title = document.createElement("div");
        title.className = "text-xs font-semibold text-[#617289] mb-2";
        title.textContent = "Môn tự chọn chưa gán nhóm";
        ungroupedWrap.appendChild(title);
        ungroupedElectiveCourses.forEach(function (item) {
          ungroupedWrap.appendChild(createProgramCourseRow(item, "mandatory"));
        });
        electiveFragment.appendChild(ungroupedWrap);
      }
    }

    mandatoryList.replaceChildren(mandatoryFragment);
    electiveList.replaceChildren(electiveFragment);

    bindRepositoryDropZone(mandatoryList, function (subjectId) {
      if (!selectedProgram) return;
      addSubjectToProgram(subjectId, "mandatory", 0, Number(activeMandatoryGroupId || 0)).catch(function (error) {
        window.alert(error.message || "Không thể thêm môn học vào khối bắt buộc.");
      });
    });
    bindRepositoryDropZone(electiveList, function (subjectId) {
      if (!selectedProgram) return;
      let electiveGroupId = Number(activeElectiveGroupId || 0);
      if (!electiveGroupId) {
        electiveGroupId = pickElectiveGroupIdByPrompt();
      }
      if (!electiveGroupId) return;
      addSubjectToProgram(subjectId, "elective", electiveGroupId, 0).catch(function (error) {
        window.alert(error.message || "Không thể thêm môn học vào khối tự chọn.");
      });
    });
  }

  async function loadTrainingData(programId, allowProgramRecovery) {
    if (!programsApiUrl) return;
    const canRecover = allowProgramRecovery !== false;

    const requestId = activeLoadRequestId + 1;
    activeLoadRequestId = requestId;
    setSyncingState(true);

    const url = new URL(programsApiUrl, window.location.origin);
    if (programId) {
      url.searchParams.set("program_id", String(programId));
    }

    try {
      const response = await fetch(url.toString(), {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      if (!response.ok) throw new Error("Không thể tải dữ liệu chương trình đào tạo.");

      const data = await readJsonSafe(response);
      if (requestId !== activeLoadRequestId) return;

      programs = Array.isArray(data.programs) ? data.programs : [];
      const responseProgram = data.program || null;
      const lastPublishedProgram = data.last_published_program || null;

      if (!responseProgram && canRecover && programs.length) {
        const requestedProgramId = Number(programId || 0);
        const persistedProgramId = Number((persistedPageState && persistedPageState.programId) || 0);
        const selectProgramId = Number(programSelect ? programSelect.value || 0 : 0);
        const fallbackProgramId =
          requestedProgramId ||
          persistedProgramId ||
          selectProgramId ||
          Number((programs[0] && programs[0].id) || 0);

        if (fallbackProgramId > 0) {
          await loadTrainingData(fallbackProgramId, false);
          return;
        }
      }

      selectedProgram = responseProgram;
      stats = data.stats || null;
      repositorySubjects = Array.isArray(data.repository_subjects) ? data.repository_subjects : [];
      mandatoryCourses = Array.isArray(data.mandatory_courses) ? data.mandatory_courses : [];
      mandatoryGroups = Array.isArray(data.mandatory_groups) ? data.mandatory_groups : [];
      ungroupedMandatoryCourses = Array.isArray(data.ungrouped_mandatory_courses)
        ? data.ungrouped_mandatory_courses
        : [];
      electiveCourses = Array.isArray(data.elective_courses) ? data.elective_courses : [];
      electiveGroups = Array.isArray(data.elective_groups) ? data.elective_groups : [];
      ungroupedElectiveCourses = Array.isArray(data.ungrouped_elective_courses)
        ? data.ungrouped_elective_courses
        : [];
      collapsedMandatoryGroupIds = new Set(
        Array.from(collapsedMandatoryGroupIds).filter(function (id) {
          return mandatoryGroups.some(function (group) {
            return Number(group.id || 0) === Number(id || 0);
          });
        }),
      );
      collapsedElectiveGroupIds = new Set(
        Array.from(collapsedElectiveGroupIds).filter(function (id) {
          return electiveGroups.some(function (group) {
            return Number(group.id || 0) === Number(id || 0);
          });
        }),
      );
      const hasValidMandatorySelection =
        Number(activeMandatoryGroupId) === 0 ||
        mandatoryGroups.some(function (group) {
          return Number(group.id) === Number(activeMandatoryGroupId);
        });
      if (!hasValidMandatorySelection) {
        activeMandatoryGroupId = mandatoryGroups.length ? Number(mandatoryGroups[0].id) : 0;
      }
      if (
        !activeElectiveGroupId ||
        !electiveGroups.some(function (group) {
          return Number(group.id) === Number(activeElectiveGroupId);
        })
      ) {
        activeElectiveGroupId = electiveGroups.length ? Number(electiveGroups[0].id) : 0;
      }

      renderProgramOptions();
      renderMajorOptions();
      renderCreateMajorOptions(selectedProgram ? String(selectedProgram.major || "").trim() : "");
      renderCohortOptions();
      renderRepositoryMajorOptions();
      renderRepositoryCreditOptions();
      applyPersistedUiStateOnce();
      renderProgramState();
      renderStats();
      renderRepository();
      restoreRepositoryScrollTopIfNeeded();
      renderProgramCourses();
      if (!hasHydratedOnce) {
        window.requestAnimationFrame(function () {
          body.classList.remove("training-preload");
        });
      }
      if (responseProgram && Number(responseProgram.id || 0) > 0 && Number(programId || 0) > 0) {
        setForceSetupState(false);
      }
      if (shouldForceSetupState()) {
        showProgramSetupState(
          lastPublishedProgram && Number(lastPublishedProgram.id || 0) > 0
            ? lastPublishedProgram
            : responseProgram && Number(responseProgram.id || 0) > 0
              ? responseProgram
              : null,
        );
      }
      persistPageState();
      hasHydratedOnce = true;
    } finally {
      if (requestId === activeLoadRequestId) {
        setSyncingState(false);
      }
    }
  }

  async function createTrainingProgram() {
    if (!programsApiUrl) return;
    const formData = validateCreateProgramForm();
    if (!formData) {
      return;
    }
    const { major, cohort, academicYear, requiredCredits, mandatoryCredits, electiveCredits, plannedSemesters } = formData;

    if (mandatoryCredits + electiveCredits > requiredCredits) {
      window.alert("Tổng tín chỉ bắt buộc và tự chọn không được vượt quá tín chỉ yêu cầu.");
      return;
    }

    setSyncingState(true);
    try {
      const response = await fetch(programsApiUrl, {
        method: "POST",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          major: major,
          cohort: cohort,
          academic_year: academicYear,
          required_credits: Math.round(requiredCredits),
          mandatory_credits: Math.round(mandatoryCredits),
          elective_credits: Math.round(electiveCredits),
          planned_semesters: Math.round(plannedSemesters),
        }),
      });

      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể tạo chương trình đào tạo.");
      }

      setForceSetupState(false);
      const createdProgram = data && data.program ? data.program : null;
      closeCreateProgramDrawer();
      await loadTrainingData(createdProgram ? createdProgram.id : null);
    } finally {
      setSyncingState(false);
    }
  }

  async function updateTrainingProgramConfigFromDrawer() {
    if (!selectedProgram) return;

    const formData = validateCreateProgramForm();
    if (!formData) {
      return;
    }
    const { major, cohort, academicYear, requiredCredits, mandatoryCredits, electiveCredits, plannedSemesters } = formData;

    if (mandatoryCredits + electiveCredits > requiredCredits) {
      window.alert("Tổng tín chỉ bắt buộc và tự chọn không được vượt quá tín chỉ yêu cầu.");
      return;
    }

    setSyncingState(true);
    try {
      const response = await fetch(buildProgramDetailUrl(selectedProgram.id), {
        method: "PUT",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          major: major,
          cohort: cohort,
          academic_year: academicYear,
          required_credits: Math.round(requiredCredits),
          mandatory_credits: Math.round(mandatoryCredits),
          elective_credits: Math.round(electiveCredits),
          planned_semesters: Math.round(plannedSemesters),
        }),
      });

      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể cập nhật thông tin chương trình đào tạo.");
      }

      setForceSetupState(false);
      closeCreateProgramDrawer();
      await loadTrainingData(selectedProgram.id);
    } finally {
      setSyncingState(false);
    }
  }

  async function addSubjectToProgram(subjectId, sectionType, electiveGroupId, mandatoryGroupId) {
    if (!selectedProgram) return;
    if (repositoryList) {
      repositoryScrollTop = Math.max(0, Number.parseInt(repositoryList.scrollTop, 10) || 0);
      repositoryScrollRestored = false;
      persistPageState();
    }

    const payload = {
      subject_id: subjectId,
      section_type: sectionType,
    };
    if (sectionType === "elective") {
      payload.elective_group_id = Number(electiveGroupId || 0);
    } else if (sectionType === "mandatory") {
      payload.mandatory_group_id = Number(mandatoryGroupId || 0);
    }

    const response = await fetch(buildProgramCoursesUrl(selectedProgram.id), {
      method: "POST",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify(payload),
    });

    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể thêm môn học vào chương trình.");
    await loadTrainingData(selectedProgram.id);
  }

  async function updateProgramCourse(programCourseId, payload) {
    const response = await fetch(buildProgramCourseDetailUrl(programCourseId), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify(payload),
    });

    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể cập nhật môn học trong chương trình.");
    await loadTrainingData(selectedProgram ? selectedProgram.id : null);
  }

  async function deleteProgramCourse(programCourseId) {
    if (!window.confirm("Bạn có chắc chắn muốn xóa môn học khỏi chương trình?")) return;

    const response = await fetch(buildProgramCourseDetailUrl(programCourseId), {
      method: "DELETE",
      headers: {
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
    });

    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể xóa môn học khỏi chương trình.");
    await loadTrainingData(selectedProgram ? selectedProgram.id : null);
  }

  async function publishProgram() {
    if (!selectedProgram) return;
    const currentProgramId = Number(selectedProgram.id || 0);
    if (!currentProgramId) return;
    const issues = getProgramPublishIssues();
    if (issues.length) {
      window.alert(
        "Chương trình không đủ điều kiện công bố:\n• " + issues.join("\n• "),
      );
      return;
    }
    const confirmed = await requestPublishProgramConfirmation();
    if (!confirmed) {
      return;
    }

    setSyncingState(true);
    try {
      const response = await fetch(buildProgramPublishUrl(currentProgramId), {
        method: "POST",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
      });

      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể công bố chương trình.");
      await loadTrainingData(currentProgramId);
      const publishedProgram = data && data.program ? data.program : null;
      showProgramSetupState(publishedProgram);
    } finally {
      setSyncingState(false);
    }
  }

  async function saveProgramConfig() {
    if (!selectedProgram) return;
    const requiredCredits = Number(requiredCreditsInput ? requiredCreditsInput.value : 0);
    const mandatoryCredits = Number(mandatoryCreditsInput ? mandatoryCreditsInput.value : 0);
    const electiveCredits = Number(electiveCreditsInput ? electiveCreditsInput.value : 0);
    const plannedSemesters = Number(plannedSemestersInput ? plannedSemestersInput.value : 0);

    if (requiredCredits <= 0 || mandatoryCredits <= 0 || electiveCredits <= 0 || plannedSemesters <= 0) {
      window.alert("Vui lòng nhập đầy đủ chỉ tiêu lớn hơn 0.");
      return;
    }

    const response = await fetch(buildProgramDetailUrl(selectedProgram.id), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        required_credits: requiredCredits,
        mandatory_credits: mandatoryCredits,
        elective_credits: electiveCredits,
        planned_semesters: plannedSemesters,
      }),
    });

    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể cập nhật chỉ tiêu chương trình.");
    await loadTrainingData(selectedProgram.id);
  }

  async function createElectiveGroup() {
    if (!selectedProgram) return;

    const groupCodeInput = window.prompt("Nhập mã nhóm tự chọn (ví dụ: N1):", "");
    if (!groupCodeInput) return;
    const groupCode = String(groupCodeInput).trim().toUpperCase();
    if (!groupCode) return;

    const requiredCreditsInput = window.prompt("Nhập tín chỉ phải đạt của nhóm:", "6");
    if (!requiredCreditsInput) return;
    const requiredCredits = Number(requiredCreditsInput);
    if (!Number.isFinite(requiredCredits) || requiredCredits <= 0) {
      window.alert("Tín chỉ phải đạt phải lớn hơn 0.");
      return;
    }

    const response = await fetch(buildProgramElectiveGroupsUrl(selectedProgram.id), {
      method: "POST",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        group_code: groupCode,
        required_credits: Math.round(requiredCredits),
      }),
    });
    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể tạo mã nhóm tự chọn.");
    const createdGroup = data && data.elective_group ? data.elective_group : null;
    if (createdGroup && Number(createdGroup.id)) {
      electiveGroups.push({
        id: Number(createdGroup.id),
        group_code: createdGroup.group_code,
        required_credits: Number(createdGroup.required_credits || 0),
        display_order: Number(createdGroup.display_order || 0),
        courses: [],
        actual_credits: 0,
      });
      activeElectiveGroupId = Number(createdGroup.id);
      renderProgramCourses();
    }
    await loadTrainingData(selectedProgram.id);
  }

  async function createElectiveGroupWithContext(groupCode, requiredCredits, context) {
    if (!selectedProgram) {
      throw new Error("Chưa có chương trình đào tạo được chọn.");
    }

    const createResponse = await fetch(buildProgramElectiveGroupsUrl(selectedProgram.id), {
      method: "POST",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        group_code: groupCode,
        required_credits: requiredCredits,
      }),
    });
    const createData = await readJsonSafe(createResponse);
    if (!createResponse.ok) {
      throw new Error(createData.error || "Không thể tạo mã nhóm tự chọn.");
    }

    const createdGroup = createData && createData.elective_group ? createData.elective_group : null;
    const createdGroupId = createdGroup ? Number(createdGroup.id || 0) : 0;
    if (!createdGroupId) {
      throw new Error("Không nhận được thông tin nhóm tự chọn mới.");
    }

    if (context && Number(context.programCourseId || 0) > 0) {
      const updateResponse = await fetch(buildProgramCourseDetailUrl(Number(context.programCourseId)), {
        method: "PUT",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          section_type: "elective",
          elective_group_id: createdGroupId,
        }),
      });
      const updateData = await readJsonSafe(updateResponse);
      if (!updateResponse.ok) {
        throw new Error(updateData.error || "Không thể gán môn vào nhóm tự chọn mới.");
      }
    }

    activeElectiveGroupId = createdGroupId;
    await loadTrainingData(selectedProgram.id);
  }

  async function createMandatoryGroupWithContext(groupCode, requiredCredits, context) {
    if (!selectedProgram) return;

    const createResponse = await fetch(buildProgramMandatoryGroupsUrl(selectedProgram.id), {
      method: "POST",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        group_code: groupCode,
        required_credits: requiredCredits,
      }),
    });
    const createData = await readJsonSafe(createResponse);
    if (!createResponse.ok) {
      throw new Error(createData.error || "Không thể tạo mã nhóm bắt buộc.");
    }

    const createdGroup = createData && createData.mandatory_group ? createData.mandatory_group : null;
    const createdGroupId = Number(createdGroup && createdGroup.id ? createdGroup.id : 0);
    if (!createdGroupId) {
      await loadTrainingData(selectedProgram.id);
      return;
    }

    activeMandatoryGroupId = createdGroupId;
    persistPageState();

    if (context && Number(context.programCourseId || 0) > 0) {
      const assignResponse = await fetch(buildProgramCourseDetailUrl(Number(context.programCourseId)), {
        method: "PUT",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify({
          section_type: "mandatory",
          mandatory_group_id: createdGroupId,
        }),
      });
      const assignData = await readJsonSafe(assignResponse);
      if (!assignResponse.ok) {
        throw new Error(assignData.error || "Không thể gán môn vào nhóm bắt buộc vừa tạo.");
      }
    }

    await loadTrainingData(selectedProgram.id);
  }

  async function deleteElectiveGroup(groupId) {
    if (!selectedProgram || !groupId) return;
    if (!window.confirm("Xóa nhóm này sẽ xóa luôn tất cả môn trong nhóm. Bạn có chắc chắn muốn tiếp tục?")) return;

    const response = await fetch(buildProgramElectiveGroupDetailUrl(groupId), {
      method: "DELETE",
      headers: {
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
    });
    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể xóa mã nhóm tự chọn.");

    if (Number(activeElectiveGroupId) === Number(groupId)) {
      activeElectiveGroupId = 0;
    }
    await loadTrainingData(selectedProgram.id);
  }

  async function deleteMandatoryGroup(groupId) {
    if (!selectedProgram || !groupId) return;
    if (!window.confirm("Xóa nhóm bắt buộc sẽ xóa cả các môn trong nhóm này. Bạn có chắc chắn?")) return;

    const response = await fetch(buildProgramMandatoryGroupDetailUrl(groupId), {
      method: "DELETE",
      headers: {
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
    });
    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể xóa mã nhóm bắt buộc.");
    if (Number(activeMandatoryGroupId) === Number(groupId)) {
      activeMandatoryGroupId = 0;
    }
    await loadTrainingData(selectedProgram.id);
  }

  async function updateElectiveGroupWithContext(groupCode, requiredCredits, context) {
    if (!selectedProgram || !context || context.mode !== "edit_group" || !Number(context.groupId || 0)) {
      throw new Error("Không tìm thấy nhóm cần cập nhật.");
    }

    const response = await fetch(buildProgramElectiveGroupDetailUrl(Number(context.groupId)), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        group_code: groupCode,
        required_credits: Math.round(requiredCredits),
      }),
    });
    const data = await readJsonSafe(response);
    if (!response.ok) throw new Error(data.error || "Không thể cập nhật nhóm tự chọn.");

    await loadTrainingData(selectedProgram.id);
  }

  async function updateMandatoryGroupWithContext(groupCode, requiredCredits, context) {
    if (!selectedProgram || !context || context.mode !== "edit_group" || !Number(context.groupId || 0)) {
      throw new Error("Không tìm thấy nhóm bắt buộc để cập nhật.");
    }

    const response = await fetch(buildProgramMandatoryGroupDetailUrl(Number(context.groupId)), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json; charset=UTF-8",
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: JSON.stringify({
        group_code: groupCode,
        required_credits: requiredCredits,
      }),
    });
    const data = await readJsonSafe(response);
    if (!response.ok) {
      throw new Error(data.error || "Không thể cập nhật mã nhóm bắt buộc.");
    }

    activeMandatoryGroupId = Number(context.groupId);
    persistPageState();
    await loadTrainingData(selectedProgram.id);
  }

  if (programSelect) {
    programSelect.addEventListener("change", function () {
      if (isSyncing) return;
      setForceSetupState(false);
      const nextId = Number(programSelect.value || 0);
      loadTrainingData(nextId).catch(function (error) {
        window.alert(error.message || "Không thể tải dữ liệu chương trình.");
      });
    });
  }

  if (majorSelect) {
    majorSelect.addEventListener("change", function () {
      if (isSyncing) return;
      setForceSetupState(false);
      renderCohortOptions();
      const nextId = getProgramIdFromSplitSelection();
      if (!nextId) return;
      loadTrainingData(nextId).catch(function (error) {
        window.alert(error.message || "Không thể tải dữ liệu chương trình.");
      });
    });
  }

  if (cohortSelect) {
    cohortSelect.addEventListener("change", function () {
      if (isSyncing) return;
      setForceSetupState(false);
      const nextId = getProgramIdFromSplitSelection();
      if (!nextId) return;
      loadTrainingData(nextId).catch(function (error) {
        window.alert(error.message || "Không thể tải dữ liệu chương trình.");
      });
    });
  }

  if (repositorySearchInput) {
    let debounceTimer = null;
    repositorySearchInput.addEventListener("input", function () {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(function () {
        renderRepository();
        persistPageState();
      }, 180);
    });
  }

  if (repositoryMajorFilter) {
    repositoryMajorFilter.addEventListener("change", function () {
      syncRepositoryMajorDropdownUi();
      renderRepository();
      persistPageState();
    });
  }

  if (repositoryList) {
    let scrollTimer = null;
    repositoryList.addEventListener("scroll", function () {
      clearTimeout(scrollTimer);
      scrollTimer = setTimeout(function () {
        persistRepositoryScrollTop();
      }, 120);
    });
  }

  if (repositoryCreditsFilter) {
    repositoryCreditsFilter.addEventListener("change", function () {
      syncRepositoryCreditsDropdownUi();
      renderRepository();
      persistPageState();
    });
  }

  if (repositoryMajorDropdown && repositoryMajorTrigger && repositoryMajorMenu && repositoryMajorFilter) {
    repositoryMajorTrigger.addEventListener("click", function () {
      const isOpen = repositoryMajorDropdown.classList.contains("is-open");
      setRepositoryFilterDropdownOpen(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu, !isOpen);
      closeRepositoryFilterDropdown(repositoryCreditsDropdown, repositoryCreditsTrigger, repositoryCreditsMenu);
    });

    repositoryMajorMenu.addEventListener("click", function (event) {
      const option = event.target.closest(".training-repository-filter-option");
      if (!option) return;
      const nextValue = String(option.dataset.value || "");
      if (String(repositoryMajorFilter.value || "") !== nextValue) {
        repositoryMajorFilter.value = nextValue;
        repositoryMajorFilter.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        syncRepositoryMajorDropdownUi();
      }
      closeRepositoryFilterDropdown(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu);
    });
  }

  if (repositoryCreditsDropdown && repositoryCreditsTrigger && repositoryCreditsMenu && repositoryCreditsFilter) {
    repositoryCreditsTrigger.addEventListener("click", function () {
      const isOpen = repositoryCreditsDropdown.classList.contains("is-open");
      setRepositoryFilterDropdownOpen(
        repositoryCreditsDropdown,
        repositoryCreditsTrigger,
        repositoryCreditsMenu,
        !isOpen,
      );
      closeRepositoryFilterDropdown(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu);
    });

    repositoryCreditsMenu.addEventListener("click", function (event) {
      const option = event.target.closest(".training-repository-filter-option");
      if (!option) return;
      const nextValue = String(option.dataset.value || "");
      if (String(repositoryCreditsFilter.value || "") !== nextValue) {
        repositoryCreditsFilter.value = nextValue;
        repositoryCreditsFilter.dispatchEvent(new Event("change", { bubbles: true }));
      } else {
        syncRepositoryCreditsDropdownUi();
      }
      closeRepositoryFilterDropdown(repositoryCreditsDropdown, repositoryCreditsTrigger, repositoryCreditsMenu);
    });
  }

  document.addEventListener("click", function (event) {
    if (repositoryMajorDropdown && !repositoryMajorDropdown.contains(event.target)) {
      closeRepositoryFilterDropdown(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu);
    }
    if (repositoryCreditsDropdown && !repositoryCreditsDropdown.contains(event.target)) {
      closeRepositoryFilterDropdown(repositoryCreditsDropdown, repositoryCreditsTrigger, repositoryCreditsMenu);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    closeRepositoryFilterDropdown(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu);
    closeRepositoryFilterDropdown(repositoryCreditsDropdown, repositoryCreditsTrigger, repositoryCreditsMenu);
  });

  if (publishButton) {
    publishButton.addEventListener("click", function () {
      if (isSyncing) return;
      publishProgram().catch(function (error) {
        window.alert(error.message || "Không thể công bố chương trình.");
      });
    });
  }

  if (addElectiveGroupButton) {
    addElectiveGroupButton.addEventListener("click", function () {
      if (isSyncing) return;
      openElectiveGroupModal({ groupType: "elective" });
    });
  }

  if (addMandatoryGroupButton) {
    addMandatoryGroupButton.addEventListener("click", function () {
      if (isSyncing) return;
      openElectiveGroupModal({ groupType: "mandatory" });
    });
  }

  if (mandatoryToggleButton) {
    mandatoryToggleButton.addEventListener("click", function () {
      isMandatoryCollapsed = !isMandatoryCollapsed;
      renderKnowledgeBlockToggleState();
      persistPageState();
    });
  }

  if (electiveToggleButton) {
    electiveToggleButton.addEventListener("click", function () {
      isElectiveCollapsed = !isElectiveCollapsed;
      renderKnowledgeBlockToggleState();
      persistPageState();
    });
  }

  if (programConfigSaveButton) {
    programConfigSaveButton.addEventListener("click", function () {
      if (isSyncing) return;
      saveProgramConfig().catch(function (error) {
        window.alert(error.message || "Không thể lưu thông tin chương trình.");
      });
    });
  }

  if (createProgramButton) {
    createProgramButton.addEventListener("click", function () {
      if (isSyncing) return;
      setCreateProgramDrawerMode("create");
      resetCreateProgramForm();
      openCreateProgramDrawer();
    });
  }

  if (createProgramInlineButton) {
    createProgramInlineButton.addEventListener("click", function () {
      if (isSyncing) return;
      setCreateProgramDrawerMode("create");
      resetCreateProgramForm();
      openCreateProgramDrawer();
    });
  }

  if (editProgramConfigButton) {
    editProgramConfigButton.addEventListener("click", function () {
      if (isSyncing) return;
      if (!selectedProgram) {
        window.alert("Chưa có chương trình đào tạo để chỉnh sửa.");
        return;
      }
      setCreateProgramDrawerMode("edit");
      fillCreateDrawerFromSelectedProgram();
      openCreateProgramDrawer();
    });
  }

  if (closeCreateProgramDrawerButton) {
    closeCreateProgramDrawerButton.addEventListener("click", function () {
      clearCreateProgramValidation();
      closeCreateProgramDrawer();
    });
  }

  if (cancelCreateProgramDrawerButton) {
    cancelCreateProgramDrawerButton.addEventListener("click", function () {
      clearCreateProgramValidation();
      closeCreateProgramDrawer();
    });
  }

  if (createProgramDrawerOverlay) {
    createProgramDrawerOverlay.addEventListener("click", function (event) {
      if (event.target === createProgramDrawerOverlay) {
        clearCreateProgramValidation();
        closeCreateProgramDrawer();
      }
    });
  }

  if (backToProgramSetupButton) {
    backToProgramSetupButton.addEventListener("click", function () {
      if (isSyncing) return;
      showProgramSetupState(null);
    });
  }

  if (createMajorTrigger && createMajorMenu) {
    createMajorTrigger.addEventListener("click", function (event) {
      event.stopPropagation();
      if (createMajorTrigger.disabled) return;
      const willOpen = createMajorMenu.classList.contains("hidden");
      setCreateMajorDropdownOpen(willOpen);
    });

    createMajorMenu.addEventListener("click", function (event) {
      const option = event.target.closest(".training-create-major-option");
      if (!option || !createMajorSelect) return;
      const nextValue = String(option.dataset.createMajorValue || "");
      if (String(createMajorSelect.value || "") !== nextValue) {
        createMajorSelect.value = nextValue;
        createMajorSelect.dispatchEvent(new Event("change", { bubbles: true }));
      }
      closeCreateMajorDropdown();
    });
  }

  if (closeElectiveGroupModalButton) {
    closeElectiveGroupModalButton.addEventListener("click", closeElectiveGroupModal);
  }

  if (cancelElectiveGroupModalButton) {
    cancelElectiveGroupModalButton.addEventListener("click", closeElectiveGroupModal);
  }

  if (electiveGroupModalOverlay) {
    electiveGroupModalOverlay.addEventListener("click", function (event) {
      if (electiveGroupModal && !electiveGroupModal.contains(event.target)) {
        closeElectiveGroupModal();
      }
    });
  }

  if (electiveGroupForm) {
    electiveGroupForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (isSyncing) return;
      clearElectiveGroupModalValidation();
      const context = pendingElectiveGroupContext;
      const isMandatoryGroup = Boolean(context && context.groupType === "mandatory");
      const groupLabel = isMandatoryGroup ? "bắt buộc" : "tự chọn";

      const groupCode = String(electiveGroupCodeInput ? electiveGroupCodeInput.value : "")
        .trim()
        .toUpperCase();
      const requiredCredits = Number(electiveGroupRequiredCreditsInput ? electiveGroupRequiredCreditsInput.value : 0);
      let hasError = false;

      if (!groupCode) {
        showElectiveGroupFieldError(electiveGroupCodeInput, `Vui lòng nhập mã nhóm ${groupLabel}.`);
        hasError = true;
      }
      if (!Number.isFinite(requiredCredits) || requiredCredits <= 0) {
        showElectiveGroupFieldError(
          electiveGroupRequiredCreditsInput,
          "Tín chỉ cần đạt phải lớn hơn 0.",
        );
        hasError = true;
      }
      if (hasError) {
        const firstInvalid = electiveGroupForm.querySelector("[data-invalid='true']");
        if (firstInvalid && typeof firstInvalid.focus === "function") {
          firstInvalid.focus();
        }
        return;
      }

      setSyncingState(true);
      const runAction =
        context && context.mode === "edit_group"
          ? (context && context.groupType === "mandatory"
              ? updateMandatoryGroupWithContext(groupCode, Math.round(requiredCredits), context)
              : updateElectiveGroupWithContext(groupCode, Math.round(requiredCredits), context))
          : (context && context.groupType === "mandatory"
              ? createMandatoryGroupWithContext(groupCode, Math.round(requiredCredits), context)
              : createElectiveGroupWithContext(groupCode, Math.round(requiredCredits), context));

      runAction
        .then(function () {
          closeElectiveGroupModal();
        })
        .catch(function (error) {
          window.alert(error.message || "Không thể thiết lập nhóm tự chọn.");
        })
        .finally(function () {
          setSyncingState(false);
        });
    });
  }

  if (confirmCreateProgramButton) {
    confirmCreateProgramButton.addEventListener("click", submitCreateProgram);
  }

  [
    createMajorSelect,
    createCohortInput,
    createAcademicYearInput,
    createRequiredCreditsInput,
    createMandatoryCreditsInput,
    createElectiveCreditsInput,
    createPlannedSemestersInput,
  ]
    .filter(Boolean)
    .forEach(function (field) {
      const clearEvent = field.tagName === "SELECT" ? "change" : "input";
      field.addEventListener(clearEvent, function () {
        clearCreateProgramFieldError(field);
      });
      field.addEventListener("keydown", function (event) {
        if (event.key !== "Enter") return;
        if (!createProgramDrawerOverlay || createProgramDrawerOverlay.classList.contains("invisible")) return;
        event.preventDefault();
        submitCreateProgram();
      });
    });

  if (createMajorSelect) {
    createMajorSelect.addEventListener("change", syncCreateMajorDropdownUi);
  }

  document.addEventListener("click", function (event) {
    if (!createMajorDropdown || !createMajorMenu || !createMajorTrigger) return;
    if (createMajorDropdown.contains(event.target)) return;
    closeCreateMajorDropdown();
  });

  renderKnowledgeBlockToggleState();
  persistedPageState = readPersistedPageState();
  normalizeFilterOptionValues();
  syncRepositoryMajorDropdownUi();
  syncRepositoryCreditsDropdownUi();
  closeRepositoryFilterDropdown(repositoryMajorDropdown, repositoryMajorTrigger, repositoryMajorMenu);
  closeRepositoryFilterDropdown(repositoryCreditsDropdown, repositoryCreditsTrigger, repositoryCreditsMenu);
  primeLoadingPlaceholders();
  const persistedProgramId =
    persistedPageState && Number(persistedPageState.programId || 0) > 0
      ? Number(persistedPageState.programId || 0)
      : 0;
  const preferredProgramId = initialProgramId > 0 ? initialProgramId : persistedProgramId;
  const forceSetupPersisted = shouldForceSetupState();
  if (forceSetupPersisted) {
    setForceSetupState(true);
  } else if (preferredProgramId > 0) {
    setForceSetupState(false);
  } else {
    setForceSetupState(true);
  }
  loadTrainingData(preferredProgramId > 0 ? preferredProgramId : undefined).catch(function (error) {
    body.classList.remove("training-preload");
    window.alert(error.message || "Không thể tải dữ liệu chương trình đào tạo.");
  });

  window.addEventListener("pageshow", function (event) {
    if (event && event.persisted) {
      persistedPageState = readPersistedPageState();
    }
  });

  window.addEventListener("beforeunload", function () {
    persistRepositoryScrollTop();
    persistPageState();
  });
});
