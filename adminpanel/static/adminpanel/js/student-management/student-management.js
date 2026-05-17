document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const studentsApiUrl = body.dataset.studentsApi;
  const studentImportApiUrl = body.dataset.studentImportApi;
  const STUDENTS_PER_PAGE = 10;
  const FILTER_STORAGE_KEY = "student-management.filters:" + String(window.location.pathname || "");
  const SCROLL_STORAGE_KEY = "student-management.scroll:" + String(window.location.pathname || "");
  const VIEW_STATE_STORAGE_KEY = "student-management.view-state:" + String(window.location.pathname || "");

  const openBtn = document.getElementById("openStudentDrawer");
  const closeBtn = document.getElementById("closeStudentDrawer");
  const cancelBtn = document.getElementById("cancelStudentDrawer");
  const saveButton = document.getElementById("saveStudentButton");
  const refreshButton = document.getElementById("studentRefreshButton");
  const searchInput = document.getElementById("studentSearchInput");
  const classFilter = document.getElementById("studentClassFilter");
  const majorFilter = document.getElementById("studentMajorFilter");
  const classFilterBtn = document.getElementById("studentClassFilterBtn");
  const classFilterText = document.getElementById("studentClassFilterText");
  const classFilterArrow = document.getElementById("studentClassFilterArrow");
  const classFilterMenu = document.getElementById("studentClassFilterMenu");
  const majorFilterBtn = document.getElementById("studentMajorFilterBtn");
  const majorFilterText = document.getElementById("studentMajorFilterText");
  const majorFilterArrow = document.getElementById("studentMajorFilterArrow");
  const majorFilterMenu = document.getElementById("studentMajorFilterMenu");
  const importButton = document.getElementById("studentImportButton");
  const excelFileInput = document.getElementById("studentExcelFileInput");

  const overlay = document.getElementById("studentDrawerOverlay");
  const drawer = document.getElementById("studentDrawer");
  const drawerTitle = drawer ? drawer.querySelector("h2") : null;
  const mainScrollArea = document.getElementById("mainScrollArea");

  const totalStat = document.getElementById("studentTotalStat");
  const graduationEligibleStat = document.getElementById("studentGraduationEligibleStat");
  const tableBody = document.getElementById("studentTableBody");
  const rangeLabel = document.getElementById("studentRangeLabel");
  const totalLabel = document.getElementById("studentTotalLabel");
  const pageButtons = document.getElementById("studentPageButtons");
  const prevPageButton = document.getElementById("studentPrevPageButton");
  const nextPageButton = document.getElementById("studentNextPageButton");

  const fullNameInput = document.getElementById("studentFullNameInput");
  const gmailInput = document.getElementById("studentGmailInput");
  const dateOfBirthInput = document.getElementById("studentDateOfBirthInput");
  const codeInput = document.getElementById("studentCodeInput");
  const classNameInput = document.getElementById("studentClassNameInput");
  const academicYearInput = document.getElementById("studentAcademicYearInput");
  const majorInput = document.getElementById("studentMajorInput");
  const accountStatusInput = document.getElementById("studentAccountStatusInput");
  const majorInputBtn = document.getElementById("studentMajorInputBtn");
  const majorInputText = document.getElementById("studentMajorInputText");
  const majorInputArrow = document.getElementById("studentMajorInputArrow");
  const majorInputMenu = document.getElementById("studentMajorInputMenu");
  const accountStatusInputBtn = document.getElementById("studentAccountStatusInputBtn");
  const accountStatusInputText = document.getElementById("studentAccountStatusInputText");
  const accountStatusInputArrow = document.getElementById("studentAccountStatusInputArrow");
  const accountStatusInputMenu = document.getElementById("studentAccountStatusInputMenu");

  let currentPage = 1;
  let currentStudents = [];
  let allStudents = [];
  let editingStudentId = null;
  let editingStudentExtras = {
    required_credits: 140,
    account_status: "active",
  };
  let pendingPersistedFilters = null;
  let restoredScrollTop = null;
  let restoredViewState = null;
  let internalDialog = null;

  function ensureInternalDialog() {
    if (internalDialog) return internalDialog;
    const host = document.createElement("div");
    host.className = "fixed inset-0 z-[9999] hidden items-center justify-center bg-black/40 p-4";
    host.innerHTML =
      '<div class="w-full max-w-md rounded-2xl bg-white shadow-xl border border-slate-200 p-5">' +
      '<h3 class="text-base font-bold text-slate-900">Thông báo</h3>' +
      '<p class="mt-2 text-sm text-slate-700 whitespace-pre-line"></p>' +
      '<div class="mt-5 flex justify-end gap-2">' +
      '<button type="button" data-role="cancel" class="hidden px-4 py-2 rounded-lg border border-slate-200 text-slate-700 text-sm font-semibold hover:bg-slate-50">Hủy</button>' +
      '<button type="button" data-role="ok" class="px-4 py-2 rounded-lg bg-primary text-white text-sm font-semibold hover:opacity-90">OK</button>' +
      "</div>" +
      "</div>";
    document.body.appendChild(host);
    internalDialog = {
      host: host,
      title: host.querySelector("h3"),
      message: host.querySelector("p"),
      okButton: host.querySelector('[data-role="ok"]'),
      cancelButton: host.querySelector('[data-role="cancel"]'),
    };
    return internalDialog;
  }

  function showInternalAlert(message, title) {
    return new Promise(function (resolve) {
      const dialog = ensureInternalDialog();
      dialog.title.textContent = String(title || "Thông báo");
      dialog.message.textContent = String(message || "");
      dialog.cancelButton.classList.add("hidden");
      dialog.host.classList.remove("hidden");
      dialog.host.classList.add("flex");

      const close = function () {
        dialog.host.classList.add("hidden");
        dialog.host.classList.remove("flex");
        dialog.okButton.removeEventListener("click", onOk);
        resolve();
      };
      const onOk = function () {
        close();
      };
      dialog.okButton.addEventListener("click", onOk);
    });
  }

  function showInternalConfirm(message, title) {
    return new Promise(function (resolve) {
      const dialog = ensureInternalDialog();
      dialog.title.textContent = String(title || "Xác nhận");
      dialog.message.textContent = String(message || "");
      dialog.cancelButton.classList.remove("hidden");
      dialog.host.classList.remove("hidden");
      dialog.host.classList.add("flex");

      const cleanup = function () {
        dialog.host.classList.add("hidden");
        dialog.host.classList.remove("flex");
        dialog.okButton.removeEventListener("click", onOk);
        dialog.cancelButton.removeEventListener("click", onCancel);
      };
      const onOk = function () {
        cleanup();
        resolve(true);
      };
      const onCancel = function () {
        cleanup();
        resolve(false);
      };
      dialog.okButton.addEventListener("click", onOk);
      dialog.cancelButton.addEventListener("click", onCancel);
    });
  }

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  function persistScrollState() {
    if (!mainScrollArea) return;
    try {
      window.sessionStorage.setItem(
        SCROLL_STORAGE_KEY,
        JSON.stringify({
          path: String(window.location.pathname || ""),
          top: Number(mainScrollArea.scrollTop || 0),
        })
      );
    } catch (_error) {}
  }

  function restoreScrollState() {
    if (!mainScrollArea) return;
    try {
      const raw = window.sessionStorage.getItem(SCROLL_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return;
      if (String(parsed.path || "") !== String(window.location.pathname || "")) return;
      const top = Number(parsed.top);
      if (!Number.isFinite(top) || top < 0) return;
      restoredScrollTop = top;
      mainScrollArea.scrollTop = top;
      window.requestAnimationFrame(function () {
        mainScrollArea.scrollTop = top;
      });
    } catch (_error) {}
  }

  function applyRestoredScrollIfNeeded() {
    if (!mainScrollArea || restoredScrollTop === null) return;
    const top = Number(restoredScrollTop);
    if (!Number.isFinite(top) || top < 0) {
      restoredScrollTop = null;
      return;
    }
    mainScrollArea.scrollTop = top;
    window.requestAnimationFrame(function () {
      mainScrollArea.scrollTop = top;
      window.requestAnimationFrame(function () {
        mainScrollArea.scrollTop = top;
      });
    });
    restoredScrollTop = null;
  }

  function readPersistedFilters() {
    try {
      const raw = window.sessionStorage.getItem(FILTER_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return null;
      return {
        class_name: String(parsed.class_name || "").trim(),
        major: String(parsed.major || "").trim(),
      };
    } catch (_error) {
      return null;
    }
  }

  function persistFilters() {
    try {
      const payload = {
        class_name: classFilter ? String(getFilterValue(classFilter) || "").trim() : "",
        major: majorFilter ? String(getFilterValue(majorFilter) || "").trim() : "",
      };
      window.sessionStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function readPersistedViewState() {
    try {
      const raw = window.sessionStorage.getItem(VIEW_STATE_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return null;
      return {
        q: String(parsed.q || "").trim(),
        page: Math.max(1, Number.parseInt(parsed.page, 10) || 1),
      };
    } catch (_error) {
      return null;
    }
  }

  function persistViewState() {
    try {
      window.sessionStorage.setItem(
        VIEW_STATE_STORAGE_KEY,
        JSON.stringify({
          q: searchInput ? String(searchInput.value || "").trim() : "",
          page: Math.max(1, Number.parseInt(currentPage, 10) || 1),
        })
      );
    } catch (_error) {}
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

  function getSelectValue(selectEl) {
    if (!selectEl) return "";
    const option = selectEl.options[selectEl.selectedIndex];
    if (!option) return "";
    return String(option.value || option.text || "").trim();
  }

  function getFilterValue(selectEl) {
    if (!selectEl) return "";
    if (selectEl.selectedIndex === 0) return "";
    return getSelectValue(selectEl);
  }

  function clearFieldError(inputEl, visualTarget, messageAnchor) {
    if (!inputEl) return;
    const target = visualTarget || inputEl;
    const anchor = messageAnchor || inputEl;
    const fieldId = String(inputEl.id || "");

    inputEl.removeAttribute("data-invalid");
    if (target && target.classList && target.classList.contains("student-drawer-dropdown-trigger")) {
      target.style.borderColor = "";
      target.style.boxShadow = "";
    } else if (target && target.classList) {
      target.classList.remove("ring-2", "ring-red-400");
    }

    const scope = (anchor && anchor.parentElement) || null;
    if (!scope || !fieldId) return;
    const errorNode = scope.querySelector('[data-inline-error-for="' + fieldId + '"]');
    if (errorNode) errorNode.remove();
  }

  function showFieldError(inputEl, message, options) {
    if (!inputEl || !message) return;
    const visualTarget = (options && options.visualTarget) || inputEl;
    const messageAnchor = (options && options.messageAnchor) || inputEl;
    const fieldId = String(inputEl.id || "");

    clearFieldError(inputEl, visualTarget, messageAnchor);
    inputEl.setAttribute("data-invalid", "true");

    if (visualTarget && visualTarget.classList && visualTarget.classList.contains("student-drawer-dropdown-trigger")) {
      visualTarget.style.borderColor = "#f87171";
      visualTarget.style.boxShadow = "0 0 0 3px rgba(248, 113, 113, 0.14)";
    } else if (visualTarget && visualTarget.classList) {
      visualTarget.classList.add("ring-2", "ring-red-400");
    }

    const errorNode = document.createElement("p");
    errorNode.setAttribute("data-inline-error-for", fieldId);
    errorNode.className = "px-1 mt-1 text-[11px] text-red-500";
    errorNode.textContent = message;
    messageAnchor.insertAdjacentElement("afterend", errorNode);
  }

  function clearStudentFormValidation() {
    clearFieldError(codeInput, codeInput, codeInput);
    clearFieldError(fullNameInput, fullNameInput, fullNameInput);
    clearFieldError(academicYearInput, academicYearInput, academicYearInput);
  }

  function buildAcademicYearFromStartYear(startYearText) {
    const text = String(startYearText || "").trim();
    if (!/^\d{4}$/.test(text)) return "";
    const startYear = Number.parseInt(text, 10);
    if (!Number.isFinite(startYear)) return "";
    return `${startYear} - ${startYear + 4}`;
  }

  function normalizeAcademicYearValue(rawValue) {
    const text = String(rawValue || "").trim();
    if (!text) return "";

    const fromStartYear = buildAcademicYearFromStartYear(text);
    if (fromStartYear) return fromStartYear;

    const strictMatch = text.match(/^(\d{4}) - (\d{4})$/);
    if (strictMatch) {
      const startYear = Number.parseInt(strictMatch[1], 10);
      const endYear = Number.parseInt(strictMatch[2], 10);
      if (endYear === startYear + 4) return `${startYear} - ${endYear}`;
    }

    const looseMatch = text.match(/^(\d{4})\s*-\s*(\d{4})$/);
    if (looseMatch) {
      const startYear = Number.parseInt(looseMatch[1], 10);
      const endYear = Number.parseInt(looseMatch[2], 10);
      if (endYear === startYear + 4) return `${startYear} - ${endYear}`;
    }

    return text;
  }

  function validateStudentRequiredFields(payload) {
    clearStudentFormValidation();
    const errors = [];

    if (!String(payload.student_code || "").trim()) {
      errors.push({
        input: codeInput,
        message: "Vui lòng nhập MSSV.",
        visualTarget: codeInput,
        messageAnchor: codeInput,
      });
    }
    if (!String(payload.full_name || "").trim()) {
      errors.push({
        input: fullNameInput,
        message: "Vui lòng nhập họ và tên.",
        visualTarget: fullNameInput,
        messageAnchor: fullNameInput,
      });
    }
    const normalizedAcademicYear = normalizeAcademicYearValue(payload.academic_year || "");
    payload.academic_year = normalizedAcademicYear;

    if (!normalizedAcademicYear) {
      errors.push({
        input: academicYearInput,
        message: "Vui lòng nhập niên khóa.",
        visualTarget: academicYearInput,
        messageAnchor: academicYearInput,
      });
    } else if (!/^\d{4} - \d{4}$/.test(normalizedAcademicYear)) {
      errors.push({
        input: academicYearInput,
        message: "Niên khóa phải theo định dạng YYYY - YYYY (ví dụ: 2029 - 2033).",
        visualTarget: academicYearInput,
        messageAnchor: academicYearInput,
      });
    } else {
      const match = normalizedAcademicYear.match(/^(\d{4}) - (\d{4})$/);
      const startYear = match ? Number.parseInt(match[1], 10) : NaN;
      const endYear = match ? Number.parseInt(match[2], 10) : NaN;
      if (!Number.isFinite(startYear) || !Number.isFinite(endYear) || endYear !== startYear + 4) {
        errors.push({
          input: academicYearInput,
          message: "Niên khóa không hợp lệ. Năm kết thúc phải bằng năm bắt đầu + 4.",
          visualTarget: academicYearInput,
          messageAnchor: academicYearInput,
        });
      }
    }

    if (academicYearInput && normalizedAcademicYear) {
      academicYearInput.value = normalizedAcademicYear;
    }

    errors.forEach(function (item) {
      showFieldError(item.input, item.message, {
        visualTarget: item.visualTarget,
        messageAnchor: item.messageAnchor,
      });
    });

    if (errors.length) {
      const firstInput = errors[0] && errors[0].input;
      if (firstInput && typeof firstInput.focus === "function") firstInput.focus();
      return false;
    }
    return true;
  }

  function closeCustomFilterMenu(menu, arrow) {
    if (menu) menu.classList.add("hidden");
    if (arrow) arrow.style.transform = "rotate(0deg)";
  }

  function closeAllCustomFilterMenus() {
    closeCustomFilterMenu(classFilterMenu, classFilterArrow);
    closeCustomFilterMenu(majorFilterMenu, majorFilterArrow);
  }

  function closeDrawerDropdown(dropdownMenu, dropdownArrow, dropdownBtn) {
    if (dropdownMenu) dropdownMenu.classList.add("hidden");
    if (dropdownArrow) dropdownArrow.style.transform = "rotate(0deg)";
    if (dropdownBtn && dropdownBtn.parentElement) {
      dropdownBtn.parentElement.classList.remove("is-open");
    }
  }

  function closeAllDrawerDropdowns() {
    closeDrawerDropdown(majorInputMenu, majorInputArrow, majorInputBtn);
    closeDrawerDropdown(accountStatusInputMenu, accountStatusInputArrow, accountStatusInputBtn);
  }

  function stabilizeCustomFilterWidth(selectEl, buttonEl, textEl, arrowEl, menuEl) {
    if (!selectEl || !buttonEl || !textEl || !menuEl) return;
    const labels = Array.from(selectEl.options || [])
      .map(function (option) {
        return String(option.textContent || "").trim();
      })
      .filter(Boolean);
    if (!labels.length) return;

    const computed = window.getComputedStyle(textEl);
    const probe = document.createElement("span");
    probe.style.position = "absolute";
    probe.style.visibility = "hidden";
    probe.style.whiteSpace = "nowrap";
    probe.style.fontFamily = computed.fontFamily;
    probe.style.fontSize = computed.fontSize;
    probe.style.fontWeight = computed.fontWeight;
    probe.style.letterSpacing = computed.letterSpacing;
    probe.style.lineHeight = computed.lineHeight;
    document.body.appendChild(probe);

    let maxTextWidth = 0;
    labels.forEach(function (label) {
      probe.textContent = label;
      maxTextWidth = Math.max(maxTextWidth, probe.getBoundingClientRect().width);
    });
    document.body.removeChild(probe);

    const btnStyle = window.getComputedStyle(buttonEl);
    const paddingLeft = Number.parseFloat(btnStyle.paddingLeft || "0") || 0;
    const paddingRight = Number.parseFloat(btnStyle.paddingRight || "0") || 0;
    const iconWidth = arrowEl ? arrowEl.getBoundingClientRect().width || 20 : 20;
    const gap = 8;
    const widthPx = Math.ceil(maxTextWidth + paddingLeft + paddingRight + iconWidth + gap + 2);
    buttonEl.style.minWidth = widthPx + "px";
    menuEl.style.minWidth = widthPx + "px";
  }

  function syncCustomFilterDropdown(selectEl, buttonEl, textEl, arrowEl, menuEl) {
    if (!selectEl || !textEl || !menuEl) return;
    const selectedValue = String(selectEl.value || "");
    const selectedOption = selectEl.options[selectEl.selectedIndex] || null;
    textEl.textContent = selectedOption ? String(selectedOption.textContent || "").trim() : "--";
    textEl.classList.add("text-primary");

    const fragment = document.createDocumentFragment();
    Array.from(selectEl.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;
      const li = document.createElement("li");
      li.className = [
        "px-4 py-2.5 text-sm font-medium transition-colors cursor-pointer",
        isSelected ? "bg-blue-50 text-primary" : "text-slate-700 hover:bg-slate-50 hover:text-slate-900",
      ].join(" ");
      li.textContent = optionLabel;
      li.addEventListener("click", function () {
        if (optionValue === String(selectEl.value || "")) {
          closeCustomFilterMenu(menuEl, arrowEl);
          return;
        }
        selectEl.value = optionValue;
        closeCustomFilterMenu(menuEl, arrowEl);
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
      });
      fragment.appendChild(li);
    });
    menuEl.replaceChildren(fragment);
    stabilizeCustomFilterWidth(selectEl, buttonEl, textEl, arrowEl, menuEl);
  }

  function syncDrawerDropdown(selectEl, buttonEl, textEl, arrowEl, menuEl) {
    if (!selectEl || !buttonEl || !textEl || !menuEl) return;
    const selectedValue = String(selectEl.value || "").trim();
    const selectedOption = selectEl.options[selectEl.selectedIndex] || null;
    const selectedLabel = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    textEl.textContent = selectedLabel || "--";
    textEl.classList.toggle("is-selected", Boolean(selectedValue));

    const fragment = document.createDocumentFragment();
    Array.from(selectEl.options || []).forEach(function (option) {
      const optionValue = String(option.value || "").trim();
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;
      const li = document.createElement("li");
      const optionBtn = document.createElement("button");
      optionBtn.type = "button";
      optionBtn.className = "student-drawer-dropdown-option" + (isSelected ? " is-active" : "");
      optionBtn.textContent = optionLabel;
      optionBtn.addEventListener("click", function () {
        if (optionValue === String(selectEl.value || "").trim()) {
          closeDrawerDropdown(menuEl, arrowEl, buttonEl);
          return;
        }
        selectEl.value = optionValue;
        selectEl.dispatchEvent(new Event("change", { bubbles: true }));
        closeDrawerDropdown(menuEl, arrowEl, buttonEl);
      });
      li.appendChild(optionBtn);
      fragment.appendChild(li);
    });
    menuEl.replaceChildren(fragment);
    stabilizeCustomFilterWidth(selectEl, buttonEl, textEl, arrowEl, menuEl);
  }

  function formatStatNumber(value) {
    return Number(value || 0).toLocaleString("vi-VN");
  }

  function getStatusLabel(status) {
    if (status === "locked") return "Đã khóa";
    return "Đang hoạt động";
  }

  function getStatusBadgeClass(status) {
    if (status === "locked") {
      return "inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold uppercase bg-red-100 text-red-600 dark:bg-red-900/30 dark:text-red-300";
    }
    return "inline-flex items-center px-2 py-0.5 rounded text-[10px] font-bold uppercase bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300";
  }

  function getNextAccountStatus(currentStatus) {
    if (currentStatus === "active") return "locked";
    return "active";
  }

  function openDrawer() {
    if (!overlay || !drawer) return;
    overlay.classList.remove("opacity-0", "invisible");
    overlay.classList.add("opacity-100", "visible");
    drawer.classList.remove("translate-x-full");
    drawer.classList.add("translate-x-0");
    document.body.classList.add("overflow-hidden");
  }

  function closeDrawer() {
    if (!overlay || !drawer) return;
    overlay.classList.remove("opacity-100", "visible");
    overlay.classList.add("opacity-0", "invisible");
    drawer.classList.remove("translate-x-0");
    drawer.classList.add("translate-x-full");
    document.body.classList.remove("overflow-hidden");
    resetDrawer();
  }

  function resetDrawer() {
    closeAllDrawerDropdowns();
    clearStudentFormValidation();
    if (fullNameInput) fullNameInput.value = "";
    if (gmailInput) gmailInput.value = "";
    if (dateOfBirthInput) dateOfBirthInput.value = "";
    if (codeInput) codeInput.value = "";
    if (classNameInput) classNameInput.value = "";
    if (academicYearInput) academicYearInput.value = "";
    if (majorInput) majorInput.selectedIndex = 0;
    if (accountStatusInput) accountStatusInput.selectedIndex = 0;
    editingStudentId = null;
    editingStudentExtras = {
      required_credits: 140,
      account_status: "active",
    };

    if (drawerTitle) drawerTitle.textContent = "Thêm sinh viên mới";
    if (saveButton) saveButton.textContent = "Lưu thông tin";
    syncDrawerDropdown(majorInput, majorInputBtn, majorInputText, majorInputArrow, majorInputMenu);
    syncDrawerDropdown(
      accountStatusInput,
      accountStatusInputBtn,
      accountStatusInputText,
      accountStatusInputArrow,
      accountStatusInputMenu
    );
  }

  function openEditDrawer(student) {
    clearStudentFormValidation();
    editingStudentId = student.id;
    editingStudentExtras = {
      required_credits: Number(student.required_credits || 140),
      account_status: String(student.account_status || "active"),
    };

    if (fullNameInput) fullNameInput.value = student.full_name || "";
    if (gmailInput) gmailInput.value = student.gmail || "";
    if (dateOfBirthInput) dateOfBirthInput.value = student.date_of_birth || "";
    if (codeInput) codeInput.value = student.student_code || "";
    if (classNameInput) classNameInput.value = student.class_name || "";
    if (academicYearInput) academicYearInput.value = normalizeAcademicYearValue(student.academic_year || "");

    ensureSelectHasOption(majorInput, student.major || "");
    setSelectValue(majorInput, student.major || "", 0);
    if (accountStatusInput) {
      const normalizedStatus = String(student.account_status || "active") === "locked" ? "locked" : "active";
      accountStatusInput.value = normalizedStatus;
    }
    syncDrawerDropdown(majorInput, majorInputBtn, majorInputText, majorInputArrow, majorInputMenu);
    syncDrawerDropdown(
      accountStatusInput,
      accountStatusInputBtn,
      accountStatusInputText,
      accountStatusInputArrow,
      accountStatusInputMenu
    );

    if (drawerTitle) drawerTitle.textContent = "Cập nhật sinh viên";
    if (saveButton) saveButton.textContent = "Cập nhật thông tin";
    openDrawer();
  }

  function createActionButton(icon, className, onClick) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.addEventListener("click", onClick);

    const iconEl = document.createElement("span");
    iconEl.className = "material-symbols-outlined";
    iconEl.textContent = icon;
    button.appendChild(iconEl);
    return button;
  }

  function setSelectValue(selectEl, targetValue, fallbackIndex) {
    if (!selectEl) return;

    const normalizedTarget = canonicalMajorKey(targetValue);
    let matchedIndex = typeof fallbackIndex === "number" ? fallbackIndex : 0;
    for (let i = 0; i < selectEl.options.length; i += 1) {
      const value = canonicalMajorKey(selectEl.options[i].value || selectEl.options[i].text || "");
      if (value && value === normalizedTarget) {
        matchedIndex = i;
        break;
      }
    }
    selectEl.selectedIndex = matchedIndex;
  }

  function ensureSelectHasOption(selectEl, optionValue) {
    if (!selectEl) return;
    const valueText = String(optionValue || "").trim();
    if (!valueText) return;

    const normalizedTarget = canonicalMajorKey(valueText);
    for (let i = 0; i < selectEl.options.length; i += 1) {
      const optionText = canonicalMajorKey(selectEl.options[i].value || selectEl.options[i].text || "");
      if (optionText === normalizedTarget) return;
    }

    const option = document.createElement("option");
    option.value = valueText;
    option.textContent = valueText;
    selectEl.appendChild(option);
  }

  function canonicalMajorKey(rawValue) {
    const normalized = String(rawValue || "")
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/[^a-z0-9\s&]/g, " ")
      .replace(/\s+/g, " ");
    if (normalized === "ki thuat phan mem" || normalized === "ky thuat phan mem") {
      return "ky thuat phan mem";
    }
    return normalized;
  }

  function syncMajorDrawerOptions(students) {
    if (!majorInput) return;
    const selectedValue = getSelectValue(majorInput);
    const majors = [];

    (Array.isArray(students) ? students : []).forEach(function (student) {
      const major = String(student.major || "").trim();
      if (major && !majors.includes(major)) majors.push(major);
    });

    majors.forEach(function (major) {
      ensureSelectHasOption(majorInput, major);
    });
    setSelectValue(majorInput, selectedValue, 0);
    syncDrawerDropdown(majorInput, majorInputBtn, majorInputText, majorInputArrow, majorInputMenu);
  }

  function createPaginationButton(label, page, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = isActive
      ? "size-8 flex items-center justify-center rounded bg-primary text-white text-sm font-bold shadow-sm"
      : "size-8 flex items-center justify-center rounded border border-transparent text-[#617289] hover:bg-white dark:hover:bg-gray-800 text-sm font-bold transition-colors";
    button.textContent = String(label);
    button.addEventListener("click", function () {
      currentPage = page;
      renderStudents(currentStudents);
    });
    return button;
  }

  function createPaginationEllipsis() {
    const span = document.createElement("span");
    span.className = "px-2 text-[#617289]";
    span.textContent = "...";
    return span;
  }

  function renderPagination(totalPages) {
    if (!pageButtons || !prevPageButton || !nextPageButton) return;
    pageButtons.replaceChildren();

    prevPageButton.disabled = currentPage <= 1;
    prevPageButton.classList.toggle("opacity-50", currentPage <= 1);
    nextPageButton.disabled = currentPage >= totalPages;
    nextPageButton.classList.toggle("opacity-50", currentPage >= totalPages);

    if (totalPages <= 0) return;

    const pages = [];
    if (totalPages <= 5) {
      for (let page = 1; page <= totalPages; page += 1) pages.push(page);
    } else {
      pages.push(1);
      const start = Math.max(2, currentPage - 1);
      const end = Math.min(totalPages - 1, currentPage + 1);
      if (start > 2) pages.push("ellipsis-start");
      for (let page = start; page <= end; page += 1) pages.push(page);
      if (end < totalPages - 1) pages.push("ellipsis-end");
      pages.push(totalPages);
    }

    pages.forEach(function (item) {
      if (typeof item === "number") {
        pageButtons.appendChild(createPaginationButton(item, item, item === currentPage));
      } else {
        pageButtons.appendChild(createPaginationEllipsis());
      }
    });
  }

  function renderStudents(students) {
    if (!tableBody) return;

    currentStudents = Array.isArray(students) ? students : [];
    const total = currentStudents.length;
    const totalPages = Math.max(1, Math.ceil(total / STUDENTS_PER_PAGE));
    if (currentPage > totalPages) currentPage = totalPages;

    const startIndex = (currentPage - 1) * STUDENTS_PER_PAGE;
    const visibleStudents = currentStudents.slice(startIndex, startIndex + STUDENTS_PER_PAGE);
    const fragment = document.createDocumentFragment();

    if (!visibleStudents.length) {
      const row = document.createElement("tr");
      row.className = "hover:bg-[#f0f2f4]/30 dark:hover:bg-gray-800/30 transition-colors";

      const cell = document.createElement("td");
      cell.colSpan = 10;
      cell.className = "px-6 py-8 text-center text-sm text-[#617289]";
      cell.textContent = "Chưa có dữ liệu sinh viên.";
      row.appendChild(cell);
      fragment.appendChild(row);
    } else {
      visibleStudents.forEach(function (student) {
        const row = document.createElement("tr");
        row.className = "hover:bg-[#f0f2f4]/30 dark:hover:bg-gray-800/30 transition-colors";

        const birthDate = String(student.date_of_birth || "").trim();
        const studentCodeCell = document.createElement("td");
        studentCodeCell.className = "px-6 py-4 text-sm font-bold text-primary";
        studentCodeCell.textContent = student.student_code || "-";
        row.appendChild(studentCodeCell);

        const fullNameCell = document.createElement("td");
        fullNameCell.className = "px-6 py-4";
        const fullNameText = document.createElement("div");
        fullNameText.className = "text-sm font-medium";
        fullNameText.textContent = student.full_name || "-";
        const gmailText = document.createElement("div");
        gmailText.className = "text-xs text-[#617289] dark:text-[#97a5b6] mt-0.5";
        gmailText.textContent = student.gmail || "-";
        fullNameCell.appendChild(fullNameText);
        fullNameCell.appendChild(gmailText);
        row.appendChild(fullNameCell);

        const birthDateCell = document.createElement("td");
        birthDateCell.className = "px-6 py-4 text-sm";
        birthDateCell.textContent = birthDate || "-";
        row.appendChild(birthDateCell);

        const classNameCell = document.createElement("td");
        classNameCell.className = "px-6 py-4 text-sm text-center";
        classNameCell.textContent = student.class_name || "-";
        row.appendChild(classNameCell);

        const academicYearCell = document.createElement("td");
        academicYearCell.className = "px-6 py-4";
        const academicYearText = document.createElement("div");
        academicYearText.className = "text-sm";
        academicYearText.textContent = student.academic_year || "-";
        academicYearCell.appendChild(academicYearText);
        row.appendChild(academicYearCell);

        const majorCell = document.createElement("td");
        majorCell.className = "px-6 py-4 text-sm font-medium";
        majorCell.textContent = student.major || "-";
        row.appendChild(majorCell);

        const statusCell = document.createElement("td");
        statusCell.className = "px-6 py-4 text-center";
        const statusBadge = document.createElement("span");
        const statusValue = String(student.account_status || "active");
        statusBadge.className = getStatusBadgeClass(statusValue);
        statusBadge.textContent = getStatusLabel(statusValue);
        statusCell.appendChild(statusBadge);
        row.appendChild(statusCell);

        const gpaCell = document.createElement("td");
        gpaCell.className = "px-6 py-4 text-sm text-center font-bold";
        gpaCell.textContent = Number(student.cumulative_gpa || 0).toFixed(2);
        row.appendChild(gpaCell);

        const creditsCell = document.createElement("td");
        creditsCell.className = "px-6 py-4 text-sm text-center";
        creditsCell.textContent = student.credits_label || "-";
        row.appendChild(creditsCell);

        const actionCell = document.createElement("td");
        actionCell.className = "px-6 py-4 text-right";
        const actionWrap = document.createElement("div");
        actionWrap.className = "flex justify-end gap-1";

        const editButton = createActionButton(
          "edit_square",
          "p-2 text-[#617289] hover:text-orange-500 transition-colors",
          function () {
            openEditDrawer(student);
          }
        );
        const deleteButton = createActionButton(
          "delete",
          "p-2 text-[#617289] hover:text-gray-900 dark:hover:text-white transition-colors",
          function () {
            deleteStudent(student.id);
          }
        );

        const statusButton = createActionButton(
          "sync",
          "p-2 text-[#617289] hover:text-blue-600 transition-colors",
          function () {
            const nextStatus = getNextAccountStatus(String(student.account_status || "active"));
            updateStudentStatus(student, nextStatus);
          }
        );
        editButton.title = "Chỉnh sửa";
        statusButton.title = "Đổi trạng thái";
        deleteButton.title = "Xóa";

        actionWrap.appendChild(editButton);
        actionWrap.appendChild(statusButton);
        actionWrap.appendChild(deleteButton);
        actionCell.appendChild(actionWrap);
        row.appendChild(actionCell);
        fragment.appendChild(row);
      });
    }

    requestAnimationFrame(function () {
      tableBody.replaceChildren(fragment);
      const visibleCount = visibleStudents.length;
      const startLabel = visibleCount ? startIndex + 1 : 0;
      const endLabel = visibleCount ? startIndex + visibleCount : 0;
      if (rangeLabel) rangeLabel.textContent = visibleCount ? `${startLabel} - ${endLabel}` : "0 - 0";
      if (totalLabel) totalLabel.textContent = formatStatNumber(total);
      renderPagination(totalPages);
      applyRestoredScrollIfNeeded();
    });
  }

  function applyClientFilters(resetPage) {
    if (resetPage) currentPage = 1;

    const selectedClass = getFilterValue(classFilter).toLowerCase();
    const selectedMajor = getFilterValue(majorFilter).toLowerCase();

    const filtered = allStudents.filter(function (student) {
      const className = String(student.class_name || "").trim().toLowerCase();
      const major = String(student.major || "").trim().toLowerCase();
      const classMatched = !selectedClass || className === selectedClass;
      const majorMatched = !selectedMajor || major === selectedMajor;
      return classMatched && majorMatched;
    });

    renderStudents(filtered);
    persistViewState();
  }

  function getStudentsScopedBySelectedClass(students) {
    const source = Array.isArray(students) ? students : [];
    const selectedClass = getFilterValue(classFilter).toLowerCase();
    if (!selectedClass) return source;
    return source.filter(function (student) {
      const className = String(student.class_name || "").trim().toLowerCase();
      return className === selectedClass;
    });
  }

  function syncClassFilterOptions(students) {
    if (!classFilter) return;

    const previous = getFilterValue(classFilter).toLowerCase();
    const firstLabel = classFilter.options.length ? classFilter.options[0].text : "Tat ca lop";
    const classNames = [];
    students.forEach(function (student) {
      const className = String(student.class_name || "").trim();
      if (className && !classNames.includes(className)) classNames.push(className);
    });
    classNames.sort();

    classFilter.replaceChildren();
    const firstOption = document.createElement("option");
    firstOption.value = "";
    firstOption.textContent = firstLabel;
    classFilter.appendChild(firstOption);

    classNames.forEach(function (className) {
      const option = document.createElement("option");
      option.value = className;
      option.textContent = className;
      classFilter.appendChild(option);
    });

    let matched = false;
    for (let i = 0; i < classFilter.options.length; i += 1) {
      if (String(classFilter.options[i].value).trim().toLowerCase() === previous) {
        classFilter.selectedIndex = i;
        matched = true;
        break;
      }
    }
    if (!matched) classFilter.selectedIndex = 0;
    syncCustomFilterDropdown(classFilter, classFilterBtn, classFilterText, classFilterArrow, classFilterMenu);
  }

  function syncMajorFilterOptions(students) {
    if (!majorFilter) return;

    const previous = getFilterValue(majorFilter).toLowerCase();
    const firstLabel = majorFilter.options.length ? majorFilter.options[0].text : "Tat ca chuyen nganh";
    const scopedStudents = getStudentsScopedBySelectedClass(students);
    const majors = [];
    scopedStudents.forEach(function (student) {
      const major = String(student.major || "").trim();
      if (major && !majors.includes(major)) majors.push(major);
    });
    majors.sort();

    majorFilter.replaceChildren();
    const firstOption = document.createElement("option");
    firstOption.value = "";
    firstOption.textContent = firstLabel;
    majorFilter.appendChild(firstOption);

    majors.forEach(function (major) {
      const option = document.createElement("option");
      option.value = major;
      option.textContent = major;
      majorFilter.appendChild(option);
    });

    setSelectValue(majorFilter, previous, 0);
    syncCustomFilterDropdown(majorFilter, majorFilterBtn, majorFilterText, majorFilterArrow, majorFilterMenu);
  }

  function applyPendingPersistedFilters() {
    if (!pendingPersistedFilters) return;
    if (classFilter) {
      setSelectValue(classFilter, pendingPersistedFilters.class_name, 0);
    }
    if (majorFilter) {
      setSelectValue(majorFilter, pendingPersistedFilters.major, 0);
    }
    pendingPersistedFilters = null;
  }

  function setRefreshState(isRefreshing) {
    if (!refreshButton) return;
    refreshButton.disabled = isRefreshing;
    refreshButton.classList.toggle("opacity-70", isRefreshing);
    refreshButton.classList.toggle("cursor-wait", isRefreshing);
  }

  function setSaveState(isSaving) {
    if (!saveButton) return;
    saveButton.disabled = isSaving;
    saveButton.classList.toggle("opacity-70", isSaving);
    if (isSaving) {
      saveButton.textContent = "Đang lưu...";
    } else {
      saveButton.textContent = editingStudentId ? "Cập nhật thông tin" : "Lưu thông tin";
    }
  }

  function setImportState(isImporting) {
    if (!importButton) return;
    importButton.disabled = isImporting;
    importButton.classList.toggle("opacity-70", isImporting);
    importButton.classList.toggle("cursor-wait", isImporting);
  }

  async function loadStudents(searchValue) {
    if (!studentsApiUrl) return;

    const url = new URL(studentsApiUrl, window.location.origin);
    if (searchValue) url.searchParams.set("q", searchValue);

    const response = await fetch(url.toString(), {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
    });

    if (!response.ok) throw new Error("Không thể tải dữ liệu sinh viên.");

    const data = await readJsonSafe(response);
    allStudents = Array.isArray(data.students) ? data.students : [];
    syncClassFilterOptions(allStudents);
    syncMajorFilterOptions(allStudents);
    applyPendingPersistedFilters();
    syncMajorFilterOptions(allStudents);
    syncCustomFilterDropdown(classFilter, classFilterBtn, classFilterText, classFilterArrow, classFilterMenu);
    syncCustomFilterDropdown(majorFilter, majorFilterBtn, majorFilterText, majorFilterArrow, majorFilterMenu);
    syncMajorDrawerOptions(allStudents);
    applyClientFilters(false);
    persistFilters();
    persistViewState();

    if (totalStat) totalStat.textContent = formatStatNumber(data.total || allStudents.length);
    if (graduationEligibleStat) {
      graduationEligibleStat.textContent = formatStatNumber(data.graduation_eligible || 0);
    }
  }

  async function saveStudent() {
    if (!studentsApiUrl) return;

    const payload = {
      student_code: codeInput ? codeInput.value.trim().toUpperCase() : "",
      full_name: fullNameInput ? fullNameInput.value.trim() : "",
      gmail: gmailInput ? gmailInput.value.trim().toLowerCase() : "",
      date_of_birth: dateOfBirthInput ? dateOfBirthInput.value : "",
      class_name: classNameInput ? classNameInput.value.trim() : "",
      academic_year: academicYearInput ? normalizeAcademicYearValue(academicYearInput.value) : "",
      major: majorInput ? getSelectValue(majorInput) : "",
      required_credits: editingStudentExtras.required_credits,
      account_status: accountStatusInput ? accountStatusInput.value : editingStudentExtras.account_status || "active",
    };

    if (!validateStudentRequiredFields(payload)) {
      return;
    }

    setSaveState(true);
    try {
      const isEditing = Boolean(editingStudentId);
      const saveUrl = isEditing ? `${studentsApiUrl}${editingStudentId}/` : studentsApiUrl;
      const response = await fetch(saveUrl, {
        method: isEditing ? "PUT" : "POST",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
        body: JSON.stringify(payload),
      });

      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Lưu sinh viên thất bại.");

      await loadStudents(searchInput ? searchInput.value.trim() : "");
      closeDrawer();
    } catch (error) {
      await showInternalAlert(error.message || "Không thể lưu sinh viên.");
    } finally {
      setSaveState(false);
    }
  }

  async function deleteStudent(studentId) {
    if (!studentsApiUrl || !studentId) return;
    if (!(await showInternalConfirm("Bạn có chắc chắn muốn xóa sinh viên này?"))) return;

    try {
      const response = await fetch(`${studentsApiUrl}${studentId}/`, {
        method: "DELETE",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
      });

      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Xóa sinh viên thất bại.");

      await loadStudents(searchInput ? searchInput.value.trim() : "");
    } catch (error) {
      await showInternalAlert(error.message || "Không thể xóa sinh viên.");
    }
  }

  async function updateStudentStatus(student, nextStatus) {
    if (!studentsApiUrl || !student || !student.id) return;

    const payload = {
      student_code: student.student_code || "",
      full_name: student.full_name || "",
      gmail: student.gmail || "",
      date_of_birth: student.date_of_birth || "",
      class_name: student.class_name || "",
      academic_year: student.academic_year || "",
      major: student.major || "",
      required_credits: Number(student.required_credits || 140),
      account_status: nextStatus,
    };

    try {
      const response = await fetch(`${studentsApiUrl}${student.id}/`, {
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
      if (!response.ok) throw new Error(data.error || "Không thể cập nhật trạng thái tài khoản.");

      await loadStudents(searchInput ? searchInput.value.trim() : "");
    } catch (error) {
      await showInternalAlert(error.message || "Không thể cập nhật trạng thái tài khoản.");
    }
  }

  async function importStudentsFromExcel(file) {
    if (!studentImportApiUrl || !file) return;

    const formData = new FormData();
    formData.append("file", file);

    const response = await fetch(studentImportApiUrl, {
      method: "POST",
      headers: {
        "X-CSRFToken": getCsrfToken(),
        Accept: "application/json",
      },
      credentials: "same-origin",
      body: formData,
    });

    const data = await readJsonSafe(response);
    if (!response.ok && response.status !== 207) {
      throw new Error(data.error || "Không thể nhập dữ liệu từ Excel.");
    }

    const imported = Number(data.imported || 0);
    const updated = Number(data.updated || 0);
    const errors = Array.isArray(data.errors) ? data.errors : [];

    let message = "Nhập Excel hoàn tất.\n";
    message += `- Thêm mới: ${imported}\n`;
    message += `- Cập nhật: ${updated}`;
    if (errors.length) {
      message += `\n- Lỗi: ${errors.length} dòng`;
      message += `\nChi tiết:\n${errors.slice(0, 5).join("\n")}`;
      if (errors.length > 5) message += `\n... và ${errors.length - 5} lỗi khác`;
    }

    await showInternalAlert(message);
    await loadStudents(searchInput ? searchInput.value.trim() : "");
  }

  if (openBtn) {
    openBtn.addEventListener("click", function () {
      resetDrawer();
      openDrawer();
    });
  }
  if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
  if (cancelBtn) cancelBtn.addEventListener("click", closeDrawer);
  if (saveButton) saveButton.addEventListener("click", saveStudent);

  if (overlay) {
    overlay.addEventListener("click", function (event) {
      if (event.target === overlay) closeDrawer();
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") closeDrawer();
  });

  if (prevPageButton) {
    prevPageButton.addEventListener("click", function () {
      if (currentPage <= 1) return;
      currentPage -= 1;
      renderStudents(currentStudents);
      persistViewState();
    });
  }

  if (nextPageButton) {
    nextPageButton.addEventListener("click", function () {
      const totalPages = Math.max(1, Math.ceil(currentStudents.length / STUDENTS_PER_PAGE));
      if (currentPage >= totalPages) return;
      currentPage += 1;
      renderStudents(currentStudents);
      persistViewState();
    });
  }

  if (classFilter) classFilter.addEventListener("change", function () {
    syncMajorFilterOptions(allStudents);
    syncCustomFilterDropdown(classFilter, classFilterBtn, classFilterText, classFilterArrow, classFilterMenu);
    applyClientFilters(true);
    persistFilters();
  });
  if (majorFilter) majorFilter.addEventListener("change", function () {
    syncCustomFilterDropdown(majorFilter, majorFilterBtn, majorFilterText, majorFilterArrow, majorFilterMenu);
    applyClientFilters(true);
    persistFilters();
  });
  if (majorInput) {
    majorInput.addEventListener("change", function () {
      syncDrawerDropdown(majorInput, majorInputBtn, majorInputText, majorInputArrow, majorInputMenu);
    });
  }
  if (accountStatusInput) {
    accountStatusInput.addEventListener("change", function () {
      syncDrawerDropdown(
        accountStatusInput,
        accountStatusInputBtn,
        accountStatusInputText,
        accountStatusInputArrow,
        accountStatusInputMenu
      );
    });
  }

  function initDrawerDropdowns() {
    if (majorInputBtn && majorInputMenu) {
      majorInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = majorInputMenu.classList.contains("hidden");
        closeAllDrawerDropdowns();
        if (willOpen) {
          majorInputMenu.classList.remove("hidden");
          if (majorInputArrow) majorInputArrow.style.transform = "rotate(180deg)";
          if (majorInputBtn.parentElement) majorInputBtn.parentElement.classList.add("is-open");
        }
      });
    }

    if (accountStatusInputBtn && accountStatusInputMenu) {
      accountStatusInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = accountStatusInputMenu.classList.contains("hidden");
        closeAllDrawerDropdowns();
        if (willOpen) {
          accountStatusInputMenu.classList.remove("hidden");
          if (accountStatusInputArrow) accountStatusInputArrow.style.transform = "rotate(180deg)";
          if (accountStatusInputBtn.parentElement) accountStatusInputBtn.parentElement.classList.add("is-open");
        }
      });
    }

    document.addEventListener("click", function (event) {
      if (majorInputBtn && majorInputBtn.contains(event.target)) return;
      if (accountStatusInputBtn && accountStatusInputBtn.contains(event.target)) return;
      if (majorInputMenu && majorInputMenu.contains(event.target)) return;
      if (accountStatusInputMenu && accountStatusInputMenu.contains(event.target)) return;
      closeAllDrawerDropdowns();
    });

    syncDrawerDropdown(majorInput, majorInputBtn, majorInputText, majorInputArrow, majorInputMenu);
    syncDrawerDropdown(
      accountStatusInput,
      accountStatusInputBtn,
      accountStatusInputText,
      accountStatusInputArrow,
      accountStatusInputMenu
    );
  }

  function initCustomFilterDropdowns() {
    if (classFilterBtn && classFilterMenu) {
      classFilterBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = classFilterMenu.classList.contains("hidden");
        closeAllCustomFilterMenus();
        if (willOpen) {
          classFilterMenu.classList.remove("hidden");
          if (classFilterArrow) classFilterArrow.style.transform = "rotate(180deg)";
        }
      });
    }
    if (majorFilterBtn && majorFilterMenu) {
      majorFilterBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = majorFilterMenu.classList.contains("hidden");
        closeAllCustomFilterMenus();
        if (willOpen) {
          majorFilterMenu.classList.remove("hidden");
          if (majorFilterArrow) majorFilterArrow.style.transform = "rotate(180deg)";
        }
      });
    }

    document.addEventListener("click", function (event) {
      if (classFilterBtn && classFilterBtn.contains(event.target)) return;
      if (majorFilterBtn && majorFilterBtn.contains(event.target)) return;
      if (classFilterMenu && classFilterMenu.contains(event.target)) return;
      if (majorFilterMenu && majorFilterMenu.contains(event.target)) return;
      closeAllCustomFilterMenus();
    });

    window.addEventListener("resize", function () {
      syncCustomFilterDropdown(classFilter, classFilterBtn, classFilterText, classFilterArrow, classFilterMenu);
      syncCustomFilterDropdown(majorFilter, majorFilterBtn, majorFilterText, majorFilterArrow, majorFilterMenu);
    });

    syncCustomFilterDropdown(classFilter, classFilterBtn, classFilterText, classFilterArrow, classFilterMenu);
    syncCustomFilterDropdown(majorFilter, majorFilterBtn, majorFilterText, majorFilterArrow, majorFilterMenu);
  }

  if (refreshButton) {
    refreshButton.addEventListener("click", async function () {
      if (refreshButton.disabled) return;
      setRefreshState(true);
      const keyword = searchInput ? searchInput.value.trim() : "";
      await loadStudents(keyword).catch(function (error) {
        showInternalAlert(error.message || "Không thể làm mới dữ liệu.");
      });
      setRefreshState(false);
    });
  }

  if (searchInput) {
    let debounceTimer = null;
    searchInput.addEventListener("input", function () {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(function () {
        currentPage = 1;
        loadStudents(searchInput.value.trim()).catch(function (error) {
          showInternalAlert(error.message || "Không thể tìm kiếm sinh viên.");
        });
        persistViewState();
      }, 250);
    });
  }

  if (codeInput) {
    codeInput.addEventListener("input", function () {
      clearFieldError(codeInput, codeInput, codeInput);
    });
  }

  if (fullNameInput) {
    fullNameInput.addEventListener("input", function () {
      clearFieldError(fullNameInput, fullNameInput, fullNameInput);
    });
  }

  if (academicYearInput) {
    academicYearInput.addEventListener("input", function () {
      clearFieldError(academicYearInput, academicYearInput, academicYearInput);
      const digits = String(academicYearInput.value || "").replace(/\D/g, "").slice(0, 4);
      if (!digits) {
        academicYearInput.value = "";
        return;
      }
      if (digits.length < 4) {
        academicYearInput.value = digits;
        return;
      }
      academicYearInput.value = buildAcademicYearFromStartYear(digits);
    });

    academicYearInput.addEventListener("blur", function () {
      const normalized = normalizeAcademicYearValue(academicYearInput.value);
      if (normalized) academicYearInput.value = normalized;
    });
  }

  if (importButton && excelFileInput) {
    importButton.addEventListener("click", function () {
      if (importButton.disabled) return;
      excelFileInput.click();
    });

    excelFileInput.addEventListener("change", function () {
      const file = excelFileInput.files && excelFileInput.files[0] ? excelFileInput.files[0] : null;
      if (!file) return;

      setImportState(true);
      importStudentsFromExcel(file)
        .catch(function (error) {
          showInternalAlert(error.message || "Không thể nhập dữ liệu từ Excel.");
        })
        .finally(function () {
          excelFileInput.value = "";
          setImportState(false);
        });
    });
  }

  pendingPersistedFilters = readPersistedFilters();
  restoredViewState = readPersistedViewState();
  if (searchInput && restoredViewState && restoredViewState.q) {
    searchInput.value = restoredViewState.q;
  }
  if (restoredViewState && restoredViewState.page > 1) {
    currentPage = restoredViewState.page;
  }
  initCustomFilterDropdowns();
  initDrawerDropdowns();
  restoreScrollState();

  if (mainScrollArea) {
    let ticking = false;
    mainScrollArea.addEventListener(
      "scroll",
      function () {
        if (ticking) return;
        ticking = true;
        window.requestAnimationFrame(function () {
          persistScrollState();
          ticking = false;
        });
      },
      { passive: true }
    );
  }

  document.addEventListener(
    "click",
    function (event) {
      const actionable = event.target && event.target.closest ? event.target.closest("a,button") : null;
      if (actionable) persistScrollState();
    },
    true
  );
  document.addEventListener("submit", persistScrollState, true);
  window.addEventListener("beforeunload", persistScrollState);
  window.addEventListener("pagehide", persistScrollState);

  const initialSearchValue = searchInput ? String(searchInput.value || "").trim() : "";
  loadStudents(initialSearchValue).catch(function (error) {
    showInternalAlert(error.message || "Không thể tải dữ liệu sinh viên.");
  });
});








