document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const subjectsApiUrl = body.dataset.subjectsApi;
  const subjectImportApiUrl = body.dataset.subjectImportApi;
  const pageStateStorageKey = "subject-management-page-state-v1";
  const scrollStateStorageKey = "subject-management-scroll-state-v1";
  const currentPath = window.location.pathname;

  const overlay = document.getElementById("subjectDrawerOverlay");
  const drawer = document.getElementById("subjectDrawer");
  const mainScrollArea = document.getElementById("mainScrollArea");
  const tableBody = document.getElementById("subjectTableBody");
  const rangeLabel = document.getElementById("subjectRangeLabel");
  const totalLabel = document.getElementById("subjectTotalLabel");
  const pageButtons = document.getElementById("subjectPageButtons");
  const prevPageButton = document.getElementById("subjectPrevPageButton");
  const nextPageButton = document.getElementById("subjectNextPageButton");
  const majorFilter = document.getElementById("subjectMajorFilter");
  const knowledgeBlockFilter = document.getElementById("subjectKnowledgeBlockFilter");
  const majorFilterBtn = document.getElementById("subjectMajorFilterBtn");
  const majorFilterText = document.getElementById("subjectMajorFilterText");
  const majorFilterArrow = document.getElementById("subjectMajorFilterArrow");
  const majorFilterMenu = document.getElementById("subjectMajorFilterMenu");
  const knowledgeBlockFilterBtn = document.getElementById("subjectKnowledgeBlockFilterBtn");
  const knowledgeBlockFilterText = document.getElementById("subjectKnowledgeBlockFilterText");
  const knowledgeBlockFilterArrow = document.getElementById("subjectKnowledgeBlockFilterArrow");
  const knowledgeBlockFilterMenu = document.getElementById("subjectKnowledgeBlockFilterMenu");
  const searchInput = document.getElementById("subjectSearchInput");
  const inactiveToggleButton = document.getElementById("subjectInactiveToggleButton");
  const inactiveToggleText = document.getElementById("subjectInactiveToggleText");
  const saveButton = document.getElementById("saveSubjectButton");
  const drawerTitle = document.getElementById("subjectDrawerTitle");
  const importButton = document.getElementById("subjectImportButton");
  const excelFileInput = document.getElementById("subjectExcelFileInput");
  const SUBJECTS_PER_PAGE = 10;
  let currentPage = 1;
  let currentSubjects = [];
  let allSubjects = [];
  let editingSubjectId = null;
  let editingSubjectMajor = "";
  let restoredScrollTop = null;
  let showingInactiveOnly = false;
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

  function readPersistedScrollState() {
    try {
      const rawValue = window.sessionStorage.getItem(scrollStateStorageKey);
      if (!rawValue) return null;
      const parsedValue = JSON.parse(rawValue);
      if (!parsedValue || typeof parsedValue !== "object") return null;
      if (String(parsedValue.path || "") !== currentPath) return null;
      const top = Number(parsedValue.top);
      if (!Number.isFinite(top) || top < 0) return null;
      return top;
    } catch (_error) {
      return null;
    }
  }

  function persistPageState() {
    try {
      const payload = {
        search: searchInput ? String(searchInput.value || "").trim() : "",
        major: majorFilter ? String(majorFilter.value || "") : "",
        knowledgeBlock: knowledgeBlockFilter ? String(knowledgeBlockFilter.value || "") : "",
        page: Number(currentPage || 1),
        showingInactiveOnly: Boolean(showingInactiveOnly),
      };
      window.sessionStorage.setItem(pageStateStorageKey, JSON.stringify(payload));
    } catch (_error) {}
  }

  function persistScrollState() {
    if (!mainScrollArea) return;
    try {
      window.sessionStorage.setItem(
        scrollStateStorageKey,
        JSON.stringify({
          path: currentPath,
          top: Number(mainScrollArea.scrollTop || 0),
        })
      );
    } catch (_error) {}
  }

  function restoreScrollState() {
    if (!mainScrollArea) return;
    const savedTop = readPersistedScrollState();
    if (savedTop === null) return;
    restoredScrollTop = savedTop;
    mainScrollArea.scrollTop = savedTop;
    window.requestAnimationFrame(function () {
      mainScrollArea.scrollTop = savedTop;
    });
  }

  function applyRestoredScrollIfNeeded() {
    if (!mainScrollArea || restoredScrollTop === null) return;
    const top = restoredScrollTop;
    mainScrollArea.scrollTop = top;
    window.requestAnimationFrame(function () {
      mainScrollArea.scrollTop = top;
      window.requestAnimationFrame(function () {
        mainScrollArea.scrollTop = top;
      });
    });
    restoredScrollTop = null;
  }

  function setSelectValueIfExists(select, value) {
    if (!select) return;
    const nextValue = String(value || "");
    const matched = Array.from(select.options || []).some(function (option) {
      return String(option.value || "") === nextValue;
    });
    if (matched) {
      select.value = nextValue;
    }
  }

  function createDropdownMenuItem(label, isSelected, onClick) {
    const item = document.createElement("li");
    item.className = [
      "px-4 py-2 text-sm font-medium transition-colors cursor-pointer whitespace-nowrap",
      isSelected ? "bg-blue-50 text-primary" : "text-slate-700 hover:bg-slate-50 hover:text-slate-900",
    ].join(" ");
    item.textContent = label;
    item.addEventListener("click", onClick);
    return item;
  }

  function closeDropdownMenu(menu, arrow) {
    if (menu) menu.classList.add("hidden");
    if (arrow) arrow.style.transform = "rotate(0deg)";
  }

  function openDropdownMenu(menu, arrow) {
    if (menu) menu.classList.remove("hidden");
    if (arrow) arrow.style.transform = "rotate(180deg)";
  }

  function applyDropdownTriggerLayout(button, textNode, arrow) {
    if (!button || !textNode || !arrow) return;
    button.classList.remove("gap-1");
    button.classList.add("justify-between", "gap-2");
    textNode.classList.add("flex-1", "text-left");
    arrow.classList.add("ml-2", "shrink-0");
  }

  function stabilizeDropdownWidth(select, button, textNode, arrow, menu, maxWidth) {
    if (!select || !button || !textNode || !menu) return;
    const labels = Array.from(select.options || [])
      .map(function (option) {
        return String(option.textContent || "").trim();
      })
      .filter(Boolean);
    if (!labels.length) return;

    const textStyle = window.getComputedStyle(textNode);
    const probe = document.createElement("span");
    probe.style.position = "absolute";
    probe.style.left = "-9999px";
    probe.style.top = "-9999px";
    probe.style.visibility = "hidden";
    probe.style.whiteSpace = "nowrap";
    probe.style.pointerEvents = "none";
    probe.style.fontFamily = textStyle.fontFamily;
    probe.style.fontSize = textStyle.fontSize;
    probe.style.fontWeight = textStyle.fontWeight;
    probe.style.letterSpacing = textStyle.letterSpacing;
    probe.style.lineHeight = textStyle.lineHeight;
    document.body.appendChild(probe);

    let maxLabelWidth = 0;
    labels.forEach(function (label) {
      probe.textContent = label;
      maxLabelWidth = Math.max(maxLabelWidth, Math.ceil(probe.getBoundingClientRect().width));
    });
    probe.remove();

    const buttonStyle = window.getComputedStyle(button);
    const paddingLeft = Number.parseFloat(buttonStyle.paddingLeft || "0") || 0;
    const paddingRight = Number.parseFloat(buttonStyle.paddingRight || "0") || 0;
    const gap = Number.parseFloat(buttonStyle.columnGap || buttonStyle.gap || "0") || 0;
    const iconMarginLeft = arrow
      ? Number.parseFloat(window.getComputedStyle(arrow).marginLeft || "0") || 0
      : 0;
    const iconWidth = arrow ? Math.ceil(arrow.getBoundingClientRect().width || 20) : 20;
    const safety = 4;
    const targetWidth = Math.ceil(maxLabelWidth + paddingLeft + paddingRight + gap + iconMarginLeft + iconWidth + safety);
    const widthCap = Number(maxWidth || 0) > 0 ? Number(maxWidth) : 0;
    const finalWidth = widthCap > 0 ? Math.min(targetWidth, widthCap) : targetWidth;

    button.style.width = finalWidth + "px";
    menu.style.minWidth = finalWidth + "px";
  }

  function syncCustomDropdown(select, textNode, menu, options) {
    if (!select || !textNode || !menu) return;
    const placeholder = String((options && options.placeholder) || "");
    const arrow = options && options.arrow;
    const button = options && options.button;
    applyDropdownTriggerLayout(button, textNode, arrow);
    const selectedOption = select.options[select.selectedIndex] || null;
    const selectedValue = String(select.value || "");
    const selectedLabel = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    textNode.textContent = selectedLabel || placeholder;
    textNode.classList.add("text-primary");
    textNode.classList.add("truncate");
    textNode.title = textNode.textContent;

    const fragment = document.createDocumentFragment();
    Array.from(select.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;
      fragment.appendChild(
        createDropdownMenuItem(optionLabel, isSelected, function () {
          if (optionValue === String(select.value || "")) {
            closeDropdownMenu(menu, arrow);
            return;
          }
          select.value = optionValue;
          select.dispatchEvent(new Event("change", { bubbles: true }));
          closeDropdownMenu(menu, arrow);
        })
      );
    });
    menu.replaceChildren(fragment);
    stabilizeDropdownWidth(select, button, textNode, arrow, menu, options && options.maxWidth);
  }

  const codeInput = document.getElementById("subjectCodeInput");
  const nameInput = document.getElementById("subjectNameInput");
  const creditsInput = document.getElementById("subjectCreditsInput");
  const subjectCreditsDropdown = document.getElementById("subjectCreditsDropdown");
  const subjectCreditsInputBtn = document.getElementById("subjectCreditsInputBtn");
  const subjectCreditsInputText = document.getElementById("subjectCreditsInputText");
  const subjectCreditsInputArrow = document.getElementById("subjectCreditsInputArrow");
  const subjectCreditsInputMenu = document.getElementById("subjectCreditsInputMenu");
  const totalPeriodsInput = document.getElementById("subjectTotalPeriodsInput");
  const subjectTotalPeriodsDropdown = document.getElementById("subjectTotalPeriodsDropdown");
  const subjectTotalPeriodsInputBtn = document.getElementById("subjectTotalPeriodsInputBtn");
  const subjectTotalPeriodsInputText = document.getElementById("subjectTotalPeriodsInputText");
  const subjectTotalPeriodsInputArrow = document.getElementById("subjectTotalPeriodsInputArrow");
  const subjectTotalPeriodsInputMenu = document.getElementById("subjectTotalPeriodsInputMenu");
  const courseTypeInput = document.getElementById("subjectCourseTypeInput");
  const subjectCourseTypeDropdown = document.getElementById("subjectCourseTypeDropdown");
  const subjectCourseTypeInputBtn = document.getElementById("subjectCourseTypeInputBtn");
  const subjectCourseTypeInputText = document.getElementById("subjectCourseTypeInputText");
  const subjectCourseTypeInputArrow = document.getElementById("subjectCourseTypeInputArrow");
  const subjectCourseTypeInputMenu = document.getElementById("subjectCourseTypeInputMenu");
  const academicYearInput = document.getElementById("subjectAcademicYearInput");
  const subjectAcademicYearDropdown = document.getElementById("subjectAcademicYearDropdown");
  const subjectAcademicYearInputBtn = document.getElementById("subjectAcademicYearInputBtn");
  const subjectAcademicYearInputText = document.getElementById("subjectAcademicYearInputText");
  const subjectAcademicYearInputArrow = document.getElementById("subjectAcademicYearInputArrow");
  const subjectAcademicYearInputMenu = document.getElementById("subjectAcademicYearInputMenu");
  const semesterInput = document.getElementById("subjectSemesterInput");
  const subjectSemesterDropdown = document.getElementById("subjectSemesterDropdown");
  const subjectSemesterInputBtn = document.getElementById("subjectSemesterInputBtn");
  const subjectSemesterInputText = document.getElementById("subjectSemesterInputText");
  const subjectSemesterInputArrow = document.getElementById("subjectSemesterInputArrow");
  const subjectSemesterInputMenu = document.getElementById("subjectSemesterInputMenu");
  const subjectMajorInput = document.getElementById("subjectMajorInput");
  const subjectMajorDropdown = document.getElementById("subjectMajorDropdown");
  const subjectMajorInputBtn = document.getElementById("subjectMajorInputBtn");
  const subjectMajorInputText = document.getElementById("subjectMajorInputText");
  const subjectMajorInputArrow = document.getElementById("subjectMajorInputArrow");
  const subjectMajorInputMenu = document.getElementById("subjectMajorInputMenu");
  const prerequisitesInput = document.getElementById("subjectPrerequisitesInput");
  const corequisitesInput = document.getElementById("subjectCorequisitesInput");
  const blockRadios = document.querySelectorAll("input[name='block']");

  function clearFieldError(input) {
    if (!input) return;
    input.removeAttribute("data-invalid");
    input.classList.remove("ring-2", "ring-red-400");
    if (input === creditsInput && subjectCreditsInputBtn) {
      subjectCreditsInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    if (input === totalPeriodsInput && subjectTotalPeriodsInputBtn) {
      subjectTotalPeriodsInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    if (input === courseTypeInput && subjectCourseTypeInputBtn) {
      subjectCourseTypeInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    if (input === academicYearInput && subjectAcademicYearInputBtn) {
      subjectAcademicYearInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    if (input === semesterInput && subjectSemesterInputBtn) {
      subjectSemesterInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    if (input === subjectMajorInput && subjectMajorInputBtn) {
      subjectMajorInputBtn.classList.remove("ring-2", "ring-red-400");
    }
    const messageAnchor = input === subjectMajorInput
      ? subjectMajorDropdown
      : input === creditsInput
      ? subjectCreditsDropdown
      : input === totalPeriodsInput
      ? subjectTotalPeriodsDropdown
      : input === courseTypeInput
      ? subjectCourseTypeDropdown
      : input === academicYearInput
      ? subjectAcademicYearDropdown
      : input === semesterInput
      ? subjectSemesterDropdown
      : input;
    const next = messageAnchor ? messageAnchor.nextElementSibling : null;
    if (next && next.getAttribute && next.getAttribute("data-inline-error") === "true") {
      next.remove();
    }
  }

  function showFieldError(input, message) {
    if (!input || !message) return;
    clearFieldError(input);
    input.setAttribute("data-invalid", "true");
    input.classList.add("ring-2", "ring-red-400");
    if (input === creditsInput && subjectCreditsInputBtn) {
      subjectCreditsInputBtn.classList.add("ring-2", "ring-red-400");
    }
    if (input === totalPeriodsInput && subjectTotalPeriodsInputBtn) {
      subjectTotalPeriodsInputBtn.classList.add("ring-2", "ring-red-400");
    }
    if (input === courseTypeInput && subjectCourseTypeInputBtn) {
      subjectCourseTypeInputBtn.classList.add("ring-2", "ring-red-400");
    }
    if (input === academicYearInput && subjectAcademicYearInputBtn) {
      subjectAcademicYearInputBtn.classList.add("ring-2", "ring-red-400");
    }
    if (input === semesterInput && subjectSemesterInputBtn) {
      subjectSemesterInputBtn.classList.add("ring-2", "ring-red-400");
    }
    if (input === subjectMajorInput && subjectMajorInputBtn) {
      subjectMajorInputBtn.classList.add("ring-2", "ring-red-400");
    }
    const error = document.createElement("p");
    error.setAttribute("data-inline-error", "true");
    error.className = "px-1 text-[11px] text-red-500";
    error.textContent = message;
    const messageAnchor = input === subjectMajorInput
      ? subjectMajorDropdown
      : input === creditsInput
      ? subjectCreditsDropdown
      : input === totalPeriodsInput
      ? subjectTotalPeriodsDropdown
      : input === courseTypeInput
      ? subjectCourseTypeDropdown
      : input === academicYearInput
      ? subjectAcademicYearDropdown
      : input === semesterInput
      ? subjectSemesterDropdown
      : input;
    if (messageAnchor) {
      messageAnchor.insertAdjacentElement("afterend", error);
    }
  }

  function clearSubjectFormValidation() {
    [
      codeInput,
      nameInput,
      creditsInput,
      totalPeriodsInput,
      courseTypeInput,
      academicYearInput,
      semesterInput,
      subjectMajorInput,
      prerequisitesInput,
      corequisitesInput,
    ]
      .filter(Boolean)
      .forEach(clearFieldError);
  }

  function validateSubjectForm() {
    clearSubjectFormValidation();

    const payload = {
      subject_code: codeInput ? codeInput.value.trim().toUpperCase() : "",
      subject_name: nameInput ? nameInput.value.trim() : "",
      credits: creditsInput ? Number(creditsInput.value) : 0,
      total_periods: totalPeriodsInput ? Number(totalPeriodsInput.value) : 0,
      course_type: courseTypeInput ? String(courseTypeInput.value || "BB").trim().toUpperCase() : "BB",
      academic_year: academicYearInput ? academicYearInput.value.trim() : "",
      semester: semesterInput ? Number(semesterInput.value) : 1,
      prerequisites: prerequisitesInput ? normalizeCodesForSubmit(prerequisitesInput.value) : "",
      corequisites: corequisitesInput ? normalizeCodesForSubmit(corequisitesInput.value) : "",
      knowledge_block: (document.querySelector("input[name='block']:checked") || {}).value || "dai_cuong",
      major: subjectMajorInput ? String(subjectMajorInput.value || "").trim() : "",
      description: "",
    };

    const validationErrors = [];
    if (!payload.subject_code) validationErrors.push({ input: codeInput, message: "Vui lòng nhập mã môn học." });
    if (!payload.subject_name) validationErrors.push({ input: nameInput, message: "Vui lòng nhập tên môn học." });
    if (!Number.isFinite(payload.total_periods) || payload.total_periods < 0) {
      validationErrors.push({ input: totalPeriodsInput, message: "Tổng số tiết không hợp lệ." });
    }
    if (!payload.academic_year) validationErrors.push({ input: academicYearInput, message: "Vui lòng nhập năm học CTDT." });
    if (!payload.semester || payload.semester <= 0) {
      validationErrors.push({ input: semesterInput, message: "Vui lòng nhập học kỳ hợp lệ." });
    }
    if (!payload.major) validationErrors.push({ input: subjectMajorInput, message: "Vui lòng chọn chuyên ngành." });

    validationErrors.forEach(function (item) {
      showFieldError(item.input, item.message);
    });

    if (validationErrors.length) {
      const firstInvalid = validationErrors[0] && validationErrors[0].input;
      if (firstInvalid && typeof firstInvalid.focus === "function") {
        firstInvalid.focus();
      }
      return null;
    }

    return payload;
  }

  function syncSubjectMajorDropdown() {
    syncCustomDropdown(subjectMajorInput, subjectMajorInputText, subjectMajorInputMenu, {
      placeholder: "Chọn chuyên ngành",
      button: subjectMajorInputBtn,
      arrow: subjectMajorInputArrow,
      maxWidth: 420,
    });
    if (subjectMajorInputBtn) {
      subjectMajorInputBtn.style.width = "100%";
    }
    if (subjectMajorInputMenu) {
      subjectMajorInputMenu.style.minWidth = "100%";
    }
  }

  function syncSubjectCreditsDropdown() {
    syncCustomDropdown(creditsInput, subjectCreditsInputText, subjectCreditsInputMenu, {
      placeholder: "Chọn số tín chỉ",
      button: subjectCreditsInputBtn,
      arrow: subjectCreditsInputArrow,
      maxWidth: 420,
    });
    if (subjectCreditsInputBtn) {
      subjectCreditsInputBtn.style.width = "100%";
    }
    if (subjectCreditsInputMenu) {
      subjectCreditsInputMenu.style.minWidth = "100%";
    }
  }

  function syncSubjectTotalPeriodsDropdown() {
    syncCustomDropdown(totalPeriodsInput, subjectTotalPeriodsInputText, subjectTotalPeriodsInputMenu, {
      placeholder: "Chọn tổng số tiết",
      button: subjectTotalPeriodsInputBtn,
      arrow: subjectTotalPeriodsInputArrow,
      maxWidth: 420,
    });
    if (subjectTotalPeriodsInputBtn) {
      subjectTotalPeriodsInputBtn.style.width = "100%";
    }
    if (subjectTotalPeriodsInputMenu) {
      subjectTotalPeriodsInputMenu.style.minWidth = "100%";
    }
  }

  function syncSubjectCourseTypeDropdown() {
    syncCustomDropdown(courseTypeInput, subjectCourseTypeInputText, subjectCourseTypeInputMenu, {
      placeholder: "Chọn loại học phần",
      button: subjectCourseTypeInputBtn,
      arrow: subjectCourseTypeInputArrow,
      maxWidth: 420,
    });
    if (subjectCourseTypeInputBtn) {
      subjectCourseTypeInputBtn.style.width = "100%";
    }
    if (subjectCourseTypeInputMenu) {
      subjectCourseTypeInputMenu.style.minWidth = "100%";
    }
  }

  function syncSubjectAcademicYearDropdown() {
    syncCustomDropdown(academicYearInput, subjectAcademicYearInputText, subjectAcademicYearInputMenu, {
      placeholder: "Chọn năm học CTDT",
      button: subjectAcademicYearInputBtn,
      arrow: subjectAcademicYearInputArrow,
      maxWidth: 420,
    });
    if (subjectAcademicYearInputBtn) {
      subjectAcademicYearInputBtn.style.width = "100%";
    }
    if (subjectAcademicYearInputMenu) {
      subjectAcademicYearInputMenu.style.minWidth = "100%";
    }
  }

  function syncSubjectSemesterDropdown() {
    syncCustomDropdown(semesterInput, subjectSemesterInputText, subjectSemesterInputMenu, {
      placeholder: "Chọn học kỳ",
      button: subjectSemesterInputBtn,
      arrow: subjectSemesterInputArrow,
      maxWidth: 420,
    });
    if (subjectSemesterInputBtn) {
      subjectSemesterInputBtn.style.width = "100%";
    }
    if (subjectSemesterInputMenu) {
      subjectSemesterInputMenu.style.minWidth = "100%";
    }
  }

  function getCsrfToken() {
    const csrfInput = document.querySelector("input[name='csrfmiddlewaretoken']");
    if (csrfInput && csrfInput.value) {
      return csrfInput.value;
    }

    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const cookie = cookies[i].trim()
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

  function normalizeListDisplay(rawValue) {
    if (!rawValue) return [];
    return rawValue
      .split(/[,;\n\r]+/)
      .map(function (item) {
        return item.trim().toUpperCase();
      })
      .filter(function (item, index, arr) {
        return item && item !== "NAN" && arr.indexOf(item) === index;
      });
  }

  function normalizeCodesForSubmit(rawValue) {
    return normalizeListDisplay(rawValue).join(",");
  }

  function createTagsCell(codes) {
    const cell = document.createElement("td");
    cell.className = "px-6 py-4";

    if (!codes.length) {
      const text = document.createElement("span");
      text.className = "text-xs text-[#617289] italic";
      text.textContent = "Không có";
      cell.appendChild(text);
      return cell;
    }

    const wrapper = document.createElement("div");
    wrapper.className = "flex flex-col items-start gap-1";

    codes.forEach(function (code) {
      const tag = document.createElement("span");
      tag.className =
        "px-2 py-0.5 bg-[#f0f2f4] dark:bg-gray-700 text-[#111418] dark:text-white text-[10px] rounded";
      tag.textContent = code;
      wrapper.appendChild(tag);
    });

    cell.appendChild(wrapper);
    return cell;
  }

  function createKnowledgeBlockBadge(subject) {
    const badge = document.createElement("span");
    const defaultClasses =
      "px-1.5 py-1 rounded text-[10px] font-bold uppercase bg-orange-100 text-orange-600 dark:bg-orange-900/30 dark:text-orange-400";
    const blockClassMap = {
      dai_cuong:
        "px-1.5 py-1 rounded text-[10px] font-bold uppercase bg-slate-100 text-slate-700 dark:bg-slate-700/40 dark:text-slate-200",
      co_so_nganh:
        "px-1.5 py-1 rounded text-[10px] font-bold uppercase bg-green-100 text-green-600 dark:bg-green-900/30 dark:text-green-400",
      chuyen_nganh: defaultClasses,
    };

    badge.className = blockClassMap[subject.knowledge_block] || defaultClasses;
    badge.textContent = subject.knowledge_block_display || "Chuyên ngành";
    return badge;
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

  function resetSubjectForm() {
    clearSubjectFormValidation();
    if (codeInput) codeInput.value = "";
    if (nameInput) nameInput.value = "";
    if (prerequisitesInput) prerequisitesInput.value = "";
    if (corequisitesInput) corequisitesInput.value = "";
    if (creditsInput) creditsInput.value = "3";
    if (totalPeriodsInput) totalPeriodsInput.value = "60";
    if (courseTypeInput) courseTypeInput.value = "BB";
    syncSubjectCreditsDropdown();
    syncSubjectTotalPeriodsDropdown();
    syncSubjectCourseTypeDropdown();
    if (academicYearInput) academicYearInput.value = "1";
    if (semesterInput) semesterInput.value = "1";
    syncSubjectAcademicYearDropdown();
    syncSubjectSemesterDropdown();
    if (subjectMajorInput) {
      const selectedMajorFilter = majorFilter ? String(majorFilter.value || "").trim() : "";
      setMajorSelectValueIfExists(subjectMajorInput, selectedMajorFilter || "");
      syncSubjectMajorDropdown();
    }
    if (blockRadios.length) blockRadios[0].checked = true;
    editingSubjectId = null;
    editingSubjectMajor = "";
    if (drawerTitle) drawerTitle.textContent = "Thêm môn học mới";
    if (saveButton) saveButton.textContent = "Lưu thông tin";
  }

  function openEditSubjectDrawer(subject) {
    editingSubjectId = subject.id;
    editingSubjectMajor = subject.major || "";
    if (drawerTitle) drawerTitle.textContent = "Cập nhật môn học";
    if (saveButton) saveButton.textContent = "Cập nhật thông tin";

    if (codeInput) codeInput.value = subject.subject_code || "";
    if (nameInput) nameInput.value = subject.subject_name || "";
    if (creditsInput) creditsInput.value = String(subject.credits || 3);
    if (totalPeriodsInput) {
      setSelectValueIfExists(totalPeriodsInput, String(subject.total_periods || ""));
      if (!String(totalPeriodsInput.value || "").trim()) {
        totalPeriodsInput.value = "60";
      }
    }
    if (courseTypeInput) courseTypeInput.value = String(subject.course_type || "BB").toUpperCase();
    syncSubjectCreditsDropdown();
    syncSubjectTotalPeriodsDropdown();
    syncSubjectCourseTypeDropdown();
    if (academicYearInput) academicYearInput.value = subject.academic_year || "";
    if (semesterInput) semesterInput.value = String(subject.semester || 1);
    syncSubjectAcademicYearDropdown();
    syncSubjectSemesterDropdown();
    if (subjectMajorInput) {
      setMajorSelectValueIfExists(subjectMajorInput, String(subject.major || "").trim());
      syncSubjectMajorDropdown();
    }
    if (prerequisitesInput) {
      prerequisitesInput.value = normalizeListDisplay(subject.prerequisites).join(", ");
    }
    if (corequisitesInput) {
      corequisitesInput.value = normalizeListDisplay(subject.corequisites).join(", ");
    }

    const selectedBlock = String(subject.knowledge_block || "dai_cuong");
    blockRadios.forEach(function (radio) {
      radio.checked = radio.value === selectedBlock;
    });

    window.openSubjectDrawer();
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
      renderSubjects(currentSubjects);
      persistPageState();
    });
    return button;
  }

  function createPaginationEllipsis() {
    const span = document.createElement("span");
    span.className = "px-2 text-[#617289]";
    span.textContent = "...";
    return span;
  }

  function normalizeMajorKey(value) {
    return String(value || "")
      .trim()
      .toLowerCase()
      .replace(/&/g, " va ")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/[^a-z0-9\s]/g, " ")
      .replace(/\s+/g, " ");
  }

  function canonicalMajorKey(value) {
    const rawValue = String(value || "").trim();
    if (rawValue === "__common__") {
      return "__common__";
    }
    const normalized = normalizeMajorKey(value);
    if (!normalized) return "";
    if (normalized === "ki thuat phan mem" || normalized === "ky thuat phan mem") {
      return "ky thuat phan mem";
    }
    if (
      normalized === "mang may tinh va an toan thong tin" ||
      normalized === "mang may tinh an toan thong tin"
    ) {
      return "mang may tinh va an toan thong tin";
    }
    return normalized;
  }

  function normalizeMajorDisplay(value) {
    const raw = String(value || "").trim();
    const canonical = canonicalMajorKey(raw);
    if (canonical === "mang may tinh va an toan thong tin") {
      return "Mạng máy tính & An toàn thông tin";
    }
    if (canonical === "ky thuat phan mem") {
      return "Kỹ thuật phần mềm";
    }
    if (isCommonMajorValue(raw)) {
      return "Môn học chung";
    }
    return raw;
  }

  function setMajorSelectValueIfExists(select, value) {
    if (!select) return;
    const nextValue = String(value || "").trim();
    if (!nextValue) return;

    const exactMatched = Array.from(select.options || []).some(function (option) {
      return String(option.value || "").trim() === nextValue;
    });
    if (exactMatched) {
      select.value = nextValue;
      return;
    }

    const expectedCanonical = canonicalMajorKey(nextValue);
    if (!expectedCanonical) return;

    if (isCommonMajorValue(nextValue)) {
      const commonOption = Array.from(select.options || []).find(function (option) {
        return isCommonMajorValue(option.value || "");
      });
      if (commonOption) {
        select.value = String(commonOption.value || "");
      }
      return;
    }

    const matchedOption = Array.from(select.options || []).find(function (option) {
      return canonicalMajorKey(option.value || "") === expectedCanonical;
    });
    if (matchedOption) {
      select.value = String(matchedOption.value || "");
    }
  }

  function isCommonMajorValue(value) {
    const normalized = canonicalMajorKey(value);
    return (
      !normalized ||
      normalized === "mon hoc chung" ||
      normalized === "chuong trinh chung"
    );
  }

  function renderPagination(totalPages) {
    if (!pageButtons || !prevPageButton || !nextPageButton) return;

    pageButtons.replaceChildren();

    prevPageButton.disabled = currentPage <= 1;
    prevPageButton.classList.toggle("opacity-50", currentPage <= 1);
    nextPageButton.disabled = currentPage >= totalPages;
    nextPageButton.classList.toggle("opacity-50", currentPage >= totalPages);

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
      const start = Math.max(2, currentPage - 1);
      const end = Math.min(totalPages - 1, currentPage + 1);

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
        pageButtons.appendChild(createPaginationButton(item, item, item === currentPage));
      } else {
        pageButtons.appendChild(createPaginationEllipsis());
      }
    });
  }

  function getFilteredSubjects() {
    const selectedMajor = canonicalMajorKey(majorFilter ? majorFilter.value : "");
    const selectedKnowledgeBlock = knowledgeBlockFilter ? knowledgeBlockFilter.value.trim() : "";

    const filtered = allSubjects.filter(function (subject) {
      const isActive = Boolean(subject.is_active);
      const matchesActiveState = showingInactiveOnly ? !isActive : isActive;
      const subjectMajor = canonicalMajorKey(subject.major || "");
      const matchesMajor = !selectedMajor
        ? true
        : (subjectMajor === selectedMajor || isCommonMajorValue(subject.major || ""));
      const matchesKnowledgeBlock =
        !selectedKnowledgeBlock || String(subject.knowledge_block || "").trim() === selectedKnowledgeBlock;
      return matchesActiveState && matchesMajor && matchesKnowledgeBlock;
    });

    if (!selectedMajor) {
      return aggregateSubjectsForAllMajors(filtered);
    }
    return filtered;
  }

  function applyClientFilters(resetPage) {
    if (resetPage) {
      currentPage = 1;
    }
    renderSubjects(getFilteredSubjects());
    syncInactiveToggleUi();
  }

  function buildSubjectAggregateKey(subject) {
    return [
      String(subject.subject_code || "").trim().toUpperCase(),
      String(subject.subject_name || "").trim().toLowerCase(),
      String(subject.credits || "").trim(),
      String(subject.total_periods || "").trim(),
      String(subject.course_type || "BB").trim().toUpperCase(),
      String(subject.knowledge_block || "").trim(),
      normalizeCodesForSubmit(subject.prerequisites || ""),
      normalizeCodesForSubmit(subject.corequisites || ""),
    ].join("|");
  }

  function aggregateSubjectsForAllMajors(subjects) {
    const COMMON_MAJOR_THRESHOLD = 6;
    const grouped = new Map();
    (subjects || []).forEach(function (subject) {
      const key = buildSubjectAggregateKey(subject);
      if (!grouped.has(key)) {
        grouped.set(
          key,
          Object.assign({}, subject, {
            merged_majors: [],
            merged_count: 0,
            merged_major_keys: [],
            has_common_major: false,
          })
        );
      }
      const bucket = grouped.get(key);
      const majorLabel = normalizeMajorDisplay(subject.major || "Môn học chung");
      if (bucket.merged_majors.indexOf(majorLabel) === -1) {
        bucket.merged_majors.push(majorLabel);
      }
      const majorKey = canonicalMajorKey(subject.major || majorLabel);
      if (isCommonMajorValue(majorLabel) || isCommonMajorValue(subject.major || "")) {
        bucket.has_common_major = true;
      } else if (majorKey && bucket.merged_major_keys.indexOf(majorKey) === -1) {
        bucket.merged_major_keys.push(majorKey);
      }
      bucket.merged_count += 1;
    });

    return Array.from(grouped.values())
      .map(function (subject) {
        const majorCount = Array.isArray(subject.merged_major_keys) ? subject.merged_major_keys.length : 0;
        if (subject.has_common_major || majorCount >= COMMON_MAJOR_THRESHOLD) {
          subject.merged_majors = ["Môn học chung"];
        }
        delete subject.merged_major_keys;
        delete subject.has_common_major;
        return subject;
      })
      .sort(function (a, b) {
        return String(a.subject_code || "").localeCompare(String(b.subject_code || ""), "vi");
      });
  }

  function renderSubjects(subjects) {
    if (!tableBody) return;

    const fragment = document.createDocumentFragment();
    currentSubjects = Array.isArray(subjects) ? subjects : [];
    const total = currentSubjects.length;
    const totalPages = Math.max(1, Math.ceil(total / SUBJECTS_PER_PAGE));
    if (currentPage > totalPages) {
      currentPage = totalPages;
    }
    const startIndex = (currentPage - 1) * SUBJECTS_PER_PAGE;
    const endIndex = startIndex + SUBJECTS_PER_PAGE;
    const visibleSubjects = currentSubjects.slice(startIndex, endIndex);

    if (!visibleSubjects.length) {
      const row = document.createElement("tr");
      row.className = "hover:bg-[#f0f2f4]/30 dark:hover:bg-gray-800/30 transition-colors";

      const cell = document.createElement("td");
      cell.colSpan = 12;
      cell.className = "px-6 py-8 text-center text-sm text-[#617289]";
      cell.textContent = "Chưa có dữ liệu môn học.";

      row.appendChild(cell);
      fragment.appendChild(row);
    } else {
      visibleSubjects.forEach(function (subject) {
        const row = document.createElement("tr");
        row.className = "hover:bg-[#f0f2f4]/30 dark:hover:bg-gray-800/30 transition-colors";

        const codeCell = document.createElement("td");
        codeCell.className = "px-6 py-4 text-xs font-bold text-primary";
        codeCell.textContent = subject.subject_code;

        const nameCell = document.createElement("td");
        nameCell.className = "px-6 py-4 text-sm font-medium";
        nameCell.textContent = subject.subject_name;

        const creditsCell = document.createElement("td");
        creditsCell.className = "px-6 py-4 text-sm text-center";
        creditsCell.textContent = subject.credits;

        const totalPeriodsCell = document.createElement("td");
        totalPeriodsCell.className = "px-6 py-4 text-sm text-center";
        totalPeriodsCell.textContent = String(subject.total_periods || 0);

        const courseTypeCell = document.createElement("td");
        courseTypeCell.className = "px-6 py-4 text-sm text-center";
        courseTypeCell.textContent = String(subject.course_type || "BB").toUpperCase();

        const academicYearCell = document.createElement("td");
        academicYearCell.className = "px-6 py-4 text-sm text-center";
        academicYearCell.textContent = subject.academic_year || "-";

        const semesterCell = document.createElement("td");
        semesterCell.className = "px-6 py-4 text-sm text-center";
        semesterCell.textContent = subject.semester ? String(subject.semester) : "-";

        const prerequisitesCell = createTagsCell(normalizeListDisplay(subject.prerequisites));
        const corequisitesCell = createTagsCell(normalizeListDisplay(subject.corequisites));

        const blockCell = document.createElement("td");
        blockCell.className = "px-6 py-4";
        blockCell.appendChild(createKnowledgeBlockBadge(subject));

        const majorCell = document.createElement("td");
        majorCell.className = "px-6 py-4";

        const majorValues =
          Array.isArray(subject.merged_majors) && subject.merged_majors.length
            ? subject.merged_majors
            : [normalizeMajorDisplay(subject.major || "Môn học chung")];
        const majorWrapper = document.createElement("div");
        majorWrapper.className = "flex flex-col items-start gap-1";
        majorValues.forEach(function (majorValue) {
          const majorBadge = document.createElement("span");
          majorBadge.className =
            "px-1.5 py-1 bg-primary/10 text-primary text-[10px] font-bold rounded uppercase";
          majorBadge.textContent = majorValue;
          majorWrapper.appendChild(majorBadge);
        });
        majorCell.appendChild(majorWrapper);

        const actionCell = document.createElement("td");
        actionCell.className = "px-6 py-4 text-right";

        const actionWrapper = document.createElement("div");
        actionWrapper.className = "flex justify-end gap-2";

        const isMergedRow = Number(subject.merged_count || 0) > 1;

        const editButton = createActionButton(
          "edit_square",
          "p-2 text-[#617289] hover:text-primary transition-colors",
          function () {
            if (isMergedRow) {
              showInternalAlert("Vui lòng chọn chuyên ngành cụ thể để chỉnh sửa môn học.");
              return;
            }
            openEditSubjectDrawer(subject);
          }
        );

        const deleteButton = createActionButton(
          "delete",
          "p-2 text-[#617289] hover:text-red-500 transition-colors",
          function () {
            if (isMergedRow) {
              showInternalAlert("Vui lòng chọn chuyên ngành cụ thể để xóa môn học.");
              return;
            }
            deleteSubject(subject.id);
          }
        );

        const toggleButton = createActionButton(
          subject.is_active ? "toggle_on" : "toggle_off",
          subject.is_active
            ? "p-2 text-emerald-600 hover:text-emerald-700 transition-colors"
            : "p-2 text-[#617289] hover:text-primary transition-colors",
          function () {
            if (isMergedRow) {
              showInternalAlert("Vui lòng chọn chuyên ngành cụ thể để đổi trạng thái môn học.");
              return;
            }
            toggleSubjectStatus(subject);
          }
        );

        actionWrapper.appendChild(toggleButton);
        actionWrapper.appendChild(editButton);
        actionWrapper.appendChild(deleteButton);
        actionCell.appendChild(actionWrapper);

        row.appendChild(codeCell);
        row.appendChild(nameCell);
        row.appendChild(creditsCell);
        row.appendChild(totalPeriodsCell);
        row.appendChild(courseTypeCell);
        row.appendChild(academicYearCell);
        row.appendChild(semesterCell);
        row.appendChild(prerequisitesCell);
        row.appendChild(corequisitesCell);
        row.appendChild(blockCell);
        row.appendChild(majorCell);
        row.appendChild(actionCell);

        fragment.appendChild(row);
      });
    }

    requestAnimationFrame(function () {
      tableBody.replaceChildren(fragment);
      const visibleCount = visibleSubjects.length;
      const startLabel = visibleCount ? startIndex + 1 : 0;
      const endLabel = visibleCount ? startIndex + visibleCount : 0;
      if (rangeLabel) {
        rangeLabel.textContent = visibleCount ? startLabel + " - " + endLabel : "0 - 0";
      }
      if (totalLabel) {
        totalLabel.textContent = String(total);
      }
      renderPagination(totalPages);
      persistPageState();
      applyRestoredScrollIfNeeded();
    });
  }

  function setSaveState(isSaving) {
    if (!saveButton) return;
    saveButton.disabled = isSaving;
    saveButton.classList.toggle("opacity-70", isSaving);
    if (isSaving) {
      saveButton.textContent = "Đang lưu...";
    } else {
      saveButton.textContent = editingSubjectId ? "Cập nhật thông tin" : "Lưu thông tin";
    }
  }

  function syncInactiveToggleUi() {
    if (!inactiveToggleButton || !inactiveToggleText) return;
    inactiveToggleText.textContent = showingInactiveOnly ? "Đang hoạt động" : "Ngưng hoạt động";
    inactiveToggleButton.classList.toggle("bg-primary/10", showingInactiveOnly);
    inactiveToggleButton.classList.toggle("text-primary", showingInactiveOnly);
  }

  function setInactiveToggleLoading(isLoading) {
    if (!inactiveToggleButton) return;
    inactiveToggleButton.disabled = isLoading;
    inactiveToggleButton.classList.toggle("opacity-70", isLoading);
    inactiveToggleButton.classList.toggle("cursor-wait", isLoading);
  }

  async function loadSubjects(searchValue) {
    if (!subjectsApiUrl) return;

    const url = new URL(subjectsApiUrl, window.location.origin);
    url.searchParams.set("include_inactive", "1");
    if (searchValue) {
      url.searchParams.set("q", searchValue);
    }

    const response = await fetch(url.toString(), {
      headers: {
        Accept: "application/json",
      },
      credentials: "same-origin",
    });

    if (!response.ok) {
      throw new Error("Không thể tải dữ liệu môn học.");
    }

    const data = await readJsonSafe(response);
    allSubjects = Array.isArray(data.subjects) ? data.subjects : [];
    applyClientFilters(false);
  }

  async function saveSubject() {
    if (!subjectsApiUrl) return;
    const payload = validateSubjectForm();
    if (!payload) return;

    setSaveState(true);

    try {
      const isEditing = Boolean(editingSubjectId);
      const saveUrl = isEditing ? subjectsApiUrl + editingSubjectId + "/" : subjectsApiUrl;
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

      if (!response.ok) {
        throw new Error(data.error || "Lưu môn học thất bại.");
      }

      resetSubjectForm();
      await loadSubjects(searchInput ? searchInput.value.trim() : "");
      window.closeSubjectDrawer();
    } catch (error) {
      await showInternalAlert(error.message || "Không thể lưu môn học.");
    } finally {
      setSaveState(false);
    }
  }

  async function toggleSubjectStatus(subject) {
    if (!subjectsApiUrl || !subject || !subject.id) return;
    const nextStatus = !Boolean(subject.is_active);
    const message = nextStatus
      ? "Mở môn học này và đồng bộ các lớp học phần của kỳ hiện tại?"
      : "Đóng môn học này và đồng bộ các lớp học phần của kỳ hiện tại?";
    if (!(await showInternalConfirm(message))) return;

    try {
      const response = await fetch(subjectsApiUrl + subject.id + "/", {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({
          subject_code: subject.subject_code,
          subject_name: subject.subject_name,
          credits: subject.credits,
          total_periods: subject.total_periods || 0,
          course_type: subject.course_type || "BB",
          academic_year: subject.academic_year,
          semester: subject.semester,
          prerequisites: subject.prerequisites,
          corequisites: subject.corequisites,
          knowledge_block: subject.knowledge_block,
          major: subject.major,
          description: subject.description || "",
          is_active: nextStatus,
        }),
      });
      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể cập nhật trạng thái môn học.");
      }
      await loadSubjects(searchInput ? searchInput.value.trim() : "");
    } catch (error) {
      await showInternalAlert(error.message || "Không thể cập nhật trạng thái môn học.");
    }
  }

  async function deleteSubject(subjectId) {
    if (!subjectsApiUrl || !subjectId) return;
    if (!(await showInternalConfirm("Bạn có chắc chắn muốn xóa môn học này?"))) return;

    try {
      const response = await fetch(subjectsApiUrl + subjectId + "/", {
        method: "DELETE",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        credentials: "same-origin",
      });

      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể xóa hoặc ngưng sử dụng môn học.");
      }
      await loadSubjects(searchInput ? searchInput.value.trim() : "");
    } catch (error) {
      await showInternalAlert(error.message || "Không thể xóa môn học.");
    }
  }

  async function importSubjectsFromExcel(file) {
    if (!subjectImportApiUrl || !file) return;

    const formData = new FormData();
    formData.append("file", file);

    const response = await fetch(subjectImportApiUrl, {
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
    message += "- Thêm mới: " + imported + "\n";
    message += "- Cập nhật: " + updated;
    if (errors.length) {
      message += "\n- Lỗi: " + errors.length + " dòng";
      message += "\nChi tiết:\n" + errors.slice(0, 5).join("\n");
      if (errors.length > 5) {
        message += "\n... và " + (errors.length - 5) + " lỗi khác";
      }
    }

    await showInternalAlert(message);
    await loadSubjects(searchInput ? searchInput.value.trim() : "");
  }

  window.openSubjectDrawer = function () {
    if (!overlay || !drawer) return;
    if (!editingSubjectId) {
      resetSubjectForm();
    }

    overlay.classList.remove("hidden");

    if (mainScrollArea) {
      mainScrollArea.style.overflow = "hidden";
    }
  };

  window.closeSubjectDrawer = function () {
    if (!overlay || !drawer) return;

    overlay.classList.add("hidden");

    if (mainScrollArea) {
      mainScrollArea.style.overflow = "auto";
    }
    resetSubjectForm();
  };

  const closeWhenBackdropClicked = function (event) {
    if (!overlay || !drawer) return;
    if (overlay.classList.contains("hidden")) return;
    if (!drawer.contains(event.target)) {
      window.closeSubjectDrawer();
    }
  };
  document.addEventListener("pointerdown", closeWhenBackdropClicked);

  if (saveButton) {
    saveButton.addEventListener("click", saveSubject);
  }

  if (inactiveToggleButton) {
    inactiveToggleButton.addEventListener("click", async function () {
      if (inactiveToggleButton.disabled) return;
      showingInactiveOnly = !showingInactiveOnly;
      persistPageState();
      const keyword = searchInput ? searchInput.value.trim() : "";
      setInactiveToggleLoading(true);
      await loadSubjects(keyword).catch(function (error) {
        showInternalAlert(error.message || "Không thể tải dữ liệu môn học.");
      }).finally(function () {
        setInactiveToggleLoading(false);
        syncInactiveToggleUi();
      });
    });
  }

  if (prevPageButton) {
    prevPageButton.addEventListener("click", function () {
      if (currentPage <= 1) return;
      currentPage -= 1;
      renderSubjects(currentSubjects);
      persistPageState();
    });
  }

  if (nextPageButton) {
    nextPageButton.addEventListener("click", function () {
      const totalPages = Math.max(1, Math.ceil(currentSubjects.length / SUBJECTS_PER_PAGE));
      if (currentPage >= totalPages) return;
      currentPage += 1;
      renderSubjects(currentSubjects);
      persistPageState();
    });
  }

  if (majorFilter) {
    majorFilter.addEventListener("change", function () {
      applyClientFilters(true);
      persistPageState();
      syncCustomDropdown(majorFilter, majorFilterText, majorFilterMenu, {
        placeholder: "Tất cả chuyên ngành",
        button: majorFilterBtn,
        arrow: majorFilterArrow,
        maxWidth: 220,
      });
    });
  }

  [
    codeInput,
    nameInput,
    totalPeriodsInput,
    courseTypeInput,
    academicYearInput,
    semesterInput,
    subjectMajorInput,
  ]
    .filter(Boolean)
    .forEach(function (field) {
      const clearEvent = field.tagName === "SELECT" ? "change" : "input";
      field.addEventListener(clearEvent, function () {
        clearFieldError(field);
      });
    });

  if (subjectMajorInput) {
    subjectMajorInput.addEventListener("change", function () {
      syncSubjectMajorDropdown();
    });
  }
  if (creditsInput) {
    creditsInput.addEventListener("change", function () {
      syncSubjectCreditsDropdown();
    });
  }
  if (totalPeriodsInput) {
    totalPeriodsInput.addEventListener("change", function () {
      syncSubjectTotalPeriodsDropdown();
    });
  }
  if (courseTypeInput) {
    courseTypeInput.addEventListener("change", function () {
      syncSubjectCourseTypeDropdown();
    });
  }
  if (academicYearInput) {
    academicYearInput.addEventListener("change", function () {
      syncSubjectAcademicYearDropdown();
    });
  }
  if (semesterInput) {
    semesterInput.addEventListener("change", function () {
      syncSubjectSemesterDropdown();
    });
  }

  if (knowledgeBlockFilter) {
    knowledgeBlockFilter.addEventListener("change", function () {
      applyClientFilters(true);
      persistPageState();
      syncCustomDropdown(knowledgeBlockFilter, knowledgeBlockFilterText, knowledgeBlockFilterMenu, {
        placeholder: "Tất cả khối kiến thức",
        button: knowledgeBlockFilterBtn,
        arrow: knowledgeBlockFilterArrow,
        maxWidth: 210,
      });
    });
  }

  function initCustomFilterDropdowns() {
    const closeAll = function () {
      closeDropdownMenu(majorFilterMenu, majorFilterArrow);
      closeDropdownMenu(knowledgeBlockFilterMenu, knowledgeBlockFilterArrow);
      closeDropdownMenu(subjectMajorInputMenu, subjectMajorInputArrow);
      closeDropdownMenu(subjectCreditsInputMenu, subjectCreditsInputArrow);
      closeDropdownMenu(subjectTotalPeriodsInputMenu, subjectTotalPeriodsInputArrow);
      closeDropdownMenu(subjectCourseTypeInputMenu, subjectCourseTypeInputArrow);
      closeDropdownMenu(subjectAcademicYearInputMenu, subjectAcademicYearInputArrow);
      closeDropdownMenu(subjectSemesterInputMenu, subjectSemesterInputArrow);
    };

    if (majorFilterBtn && majorFilterMenu) {
      majorFilterBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = majorFilterMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(majorFilterMenu, majorFilterArrow);
        }
      });
    }

    if (knowledgeBlockFilterBtn && knowledgeBlockFilterMenu) {
      knowledgeBlockFilterBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = knowledgeBlockFilterMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(knowledgeBlockFilterMenu, knowledgeBlockFilterArrow);
        }
      });
    }

    if (subjectMajorInputBtn && subjectMajorInputMenu) {
      subjectMajorInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectMajorInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectMajorInputMenu, subjectMajorInputArrow);
        }
      });
    }
    if (subjectCreditsInputBtn && subjectCreditsInputMenu) {
      subjectCreditsInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectCreditsInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectCreditsInputMenu, subjectCreditsInputArrow);
        }
      });
    }
    if (subjectTotalPeriodsInputBtn && subjectTotalPeriodsInputMenu) {
      subjectTotalPeriodsInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectTotalPeriodsInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectTotalPeriodsInputMenu, subjectTotalPeriodsInputArrow);
        }
      });
    }
    if (subjectCourseTypeInputBtn && subjectCourseTypeInputMenu) {
      subjectCourseTypeInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectCourseTypeInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectCourseTypeInputMenu, subjectCourseTypeInputArrow);
        }
      });
    }
    if (subjectAcademicYearInputBtn && subjectAcademicYearInputMenu) {
      subjectAcademicYearInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectAcademicYearInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectAcademicYearInputMenu, subjectAcademicYearInputArrow);
        }
      });
    }
    if (subjectSemesterInputBtn && subjectSemesterInputMenu) {
      subjectSemesterInputBtn.addEventListener("click", function (event) {
        event.stopPropagation();
        const willOpen = subjectSemesterInputMenu.classList.contains("hidden");
        closeAll();
        if (willOpen) {
          openDropdownMenu(subjectSemesterInputMenu, subjectSemesterInputArrow);
        }
      });
    }

    document.addEventListener("click", function (event) {
      if (majorFilterBtn && majorFilterBtn.contains(event.target)) return;
      if (knowledgeBlockFilterBtn && knowledgeBlockFilterBtn.contains(event.target)) return;
      if (subjectMajorInputBtn && subjectMajorInputBtn.contains(event.target)) return;
      if (subjectCreditsInputBtn && subjectCreditsInputBtn.contains(event.target)) return;
      if (subjectTotalPeriodsInputBtn && subjectTotalPeriodsInputBtn.contains(event.target)) return;
      if (subjectCourseTypeInputBtn && subjectCourseTypeInputBtn.contains(event.target)) return;
      if (subjectAcademicYearInputBtn && subjectAcademicYearInputBtn.contains(event.target)) return;
      if (subjectSemesterInputBtn && subjectSemesterInputBtn.contains(event.target)) return;
      if (majorFilterMenu && majorFilterMenu.contains(event.target)) return;
      if (knowledgeBlockFilterMenu && knowledgeBlockFilterMenu.contains(event.target)) return;
      if (subjectMajorInputMenu && subjectMajorInputMenu.contains(event.target)) return;
      if (subjectCreditsInputMenu && subjectCreditsInputMenu.contains(event.target)) return;
      if (subjectTotalPeriodsInputMenu && subjectTotalPeriodsInputMenu.contains(event.target)) return;
      if (subjectCourseTypeInputMenu && subjectCourseTypeInputMenu.contains(event.target)) return;
      if (subjectAcademicYearInputMenu && subjectAcademicYearInputMenu.contains(event.target)) return;
      if (subjectSemesterInputMenu && subjectSemesterInputMenu.contains(event.target)) return;
      closeAll();
    });

    syncCustomDropdown(majorFilter, majorFilterText, majorFilterMenu, {
      placeholder: "Tất cả chuyên ngành",
      button: majorFilterBtn,
      arrow: majorFilterArrow,
      maxWidth: 220,
    });
    syncCustomDropdown(knowledgeBlockFilter, knowledgeBlockFilterText, knowledgeBlockFilterMenu, {
      placeholder: "Tất cả khối kiến thức",
      button: knowledgeBlockFilterBtn,
      arrow: knowledgeBlockFilterArrow,
      maxWidth: 210,
    });
    syncSubjectMajorDropdown();
    syncSubjectCreditsDropdown();
    syncSubjectTotalPeriodsDropdown();
    syncSubjectCourseTypeDropdown();
    syncSubjectAcademicYearDropdown();
    syncSubjectSemesterDropdown();

    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(function () {
        syncCustomDropdown(majorFilter, majorFilterText, majorFilterMenu, {
          placeholder: "Tất cả chuyên ngành",
          button: majorFilterBtn,
          arrow: majorFilterArrow,
          maxWidth: 220,
        });
        syncCustomDropdown(knowledgeBlockFilter, knowledgeBlockFilterText, knowledgeBlockFilterMenu, {
          placeholder: "Tất cả khối kiến thức",
          button: knowledgeBlockFilterBtn,
          arrow: knowledgeBlockFilterArrow,
          maxWidth: 210,
        });
        syncSubjectMajorDropdown();
        syncSubjectCreditsDropdown();
        syncSubjectTotalPeriodsDropdown();
        syncSubjectCourseTypeDropdown();
        syncSubjectAcademicYearDropdown();
        syncSubjectSemesterDropdown();
      }).catch(function () {});
    }

    window.addEventListener("resize", function () {
      syncCustomDropdown(majorFilter, majorFilterText, majorFilterMenu, {
        placeholder: "Tất cả chuyên ngành",
        button: majorFilterBtn,
        arrow: majorFilterArrow,
        maxWidth: 220,
      });
      syncCustomDropdown(knowledgeBlockFilter, knowledgeBlockFilterText, knowledgeBlockFilterMenu, {
        placeholder: "Tất cả khối kiến thức",
        button: knowledgeBlockFilterBtn,
        arrow: knowledgeBlockFilterArrow,
        maxWidth: 210,
      });
      syncSubjectMajorDropdown();
      syncSubjectCreditsDropdown();
      syncSubjectTotalPeriodsDropdown();
      syncSubjectCourseTypeDropdown();
      syncSubjectAcademicYearDropdown();
      syncSubjectSemesterDropdown();
    });
  }

  if (importButton && excelFileInput) {
    importButton.addEventListener("click", function () {
      excelFileInput.click();
    });

    excelFileInput.addEventListener("change", function () {
      const file = excelFileInput.files && excelFileInput.files[0] ? excelFileInput.files[0] : null;
      if (!file) return;

      importSubjectsFromExcel(file).catch(function (error) {
        showInternalAlert(error.message || "Không thể nhập dữ liệu từ Excel.");
      }).finally(function () {
        excelFileInput.value = "";
      });
    });
  }

  if (searchInput) {
    let debounceTimer = null;
    searchInput.addEventListener("input", function () {
      const keyword = searchInput.value.trim();
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(function () {
        currentPage = 1;
        persistPageState();
        loadSubjects(keyword).catch(function (error) {
          showInternalAlert(error.message || "Không thể tìm kiếm môn học.");
        });
      }, 250);
    });
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      window.closeSubjectDrawer();
    }
  });

  document.addEventListener("click", function (event) {
    const anchor = event.target && event.target.closest ? event.target.closest('a[href="#"]') : null;
    if (anchor) {
      event.preventDefault();
    }
    const actionable = event.target && event.target.closest ? event.target.closest("a,button") : null;
    if (actionable) {
      persistScrollState();
    }
  });

  const persistedPageState = readPersistedPageState();
  if (persistedPageState) {
    if (searchInput) {
      searchInput.value = String(persistedPageState.search || "");
    }
    setMajorSelectValueIfExists(majorFilter, persistedPageState.major);
    setSelectValueIfExists(knowledgeBlockFilter, persistedPageState.knowledgeBlock);
    const persistedPage = Number.parseInt(String(persistedPageState.page || "1"), 10);
    if (Number.isFinite(persistedPage) && persistedPage > 0) {
      currentPage = persistedPage;
    }
    showingInactiveOnly = Boolean(persistedPageState.showingInactiveOnly);
  }
  syncInactiveToggleUi();

  initCustomFilterDropdowns();
  restoreScrollState();

  loadSubjects(searchInput ? searchInput.value.trim() : "").catch(function (error) {
    showInternalAlert(error.message || "Không thể tải dữ liệu môn học.");
  });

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

  window.addEventListener("beforeunload", function () {
    persistPageState();
    persistScrollState();
  });
  window.addEventListener("pagehide", persistScrollState);
  document.addEventListener("submit", persistScrollState, true);
});
