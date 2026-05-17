document.addEventListener("DOMContentLoaded", function () {


  const body = document.body;
  const endpoints = {
    dashboard: body.dataset.scoreDashboardApi || "",
    bulkSave: body.dataset.scoreBulkSaveApi || "",
    importTemplate: body.dataset.scoreImportTemplateApi || "",
    importPreview: body.dataset.scoreImportPreviewApi || "",
    importApply: body.dataset.scoreImportApplyApi || "",
  };
  const FILTER_STORAGE_KEY = "score-management.filters:" + String(window.location.pathname || "");
  const SCROLL_STORAGE_KEY = "score-management.scroll:" + String(window.location.pathname || "");
  const DRAFT_STORAGE_KEY_PREFIX = "score-management.draft:" + String(window.location.pathname || "");

  const el = {
    cohort: document.getElementById("scoreCohortFilter"),
    academicYear: document.getElementById("scoreAcademicYearFilter"),
    semester: document.getElementById("scoreSemesterFilter"),
    major: document.getElementById("scoreMajorFilter"),
    section: document.getElementById("scoreSectionFilter"),
    gradingType: document.getElementById("scoreGradingTypeFilter"),
    downloadTemplateButton: document.getElementById("scoreDownloadTemplateButton"),
    historyButton: document.getElementById("scoreHistoryButton"),
    importExcelButton: document.getElementById("scoreImportExcelButton"),
    importExcelInput: document.getElementById("scoreImportExcelInput"),
    saveAllButton: document.getElementById("scoreSaveAllButton"),
    tableBody: document.getElementById("scoreTableBody"),
    rangeLabel: document.getElementById("scoreRangeLabel"),
    pageButtons: document.getElementById("scorePageButtons"),
    pagePrevButton: document.getElementById("scorePagePrevButton"),
    pageNextButton: document.getElementById("scorePageNextButton"),
    sectionCodeBadge: document.getElementById("scoreSectionCodeBadge"),
    sectionNameLabel: document.getElementById("scoreSectionNameLabel"),
    processHeader: document.getElementById("scoreProcessHeader"),
    finalExamHeader: document.getElementById("scoreFinalExamHeader"),
    publishConfirmModal: document.getElementById("scorePublishConfirmModal"),
    publishConfirmCancel: document.getElementById("scorePublishConfirmCancel"),
    publishConfirmAccept: document.getElementById("scorePublishConfirmAccept"),
  };

  if (!endpoints.dashboard || !endpoints.bulkSave || !el.tableBody) {
    document.documentElement.classList.remove("score-hydrating");
    return;
  }

  const state = {
    payload: null,
    requestId: 0,
    controller: null,
    hydrated: false,
    saving: false,
    history: null,
    rowsSignature: "",
    restoredFilters: null,
    restoredFiltersApplied: false,
    currentPage: 1,
    pageSize: 10,
    restoredScrollTop: null,
    loading: false,
    canPublishScores: false,
    publishDisabledReason: "",
    termReadOnly: false,
    termReadOnlyReason: "",
    usedRestoredFiltersInLastRequest: false,
    restoredFallbackTried: false,
    gradingType: "30_70",
  };
  const dropdownState = {
    instances: new Map(),
    widthCache: new Map(),
  };

  function releaseHydration() {
    if (state.hydrated) return;
    state.hydrated = true;
    document.documentElement.classList.remove("score-hydrating");
  }

  function repairMojibakeText(value) {
    const input = String(value || "");
    if (!input) return "";
    if (!/[ÃÂÄÅÆÐÑØ]/.test(input)) return input;
    try {
      const bytes = new Uint8Array(input.length);
      for (let i = 0; i < input.length; i += 1) {
        bytes[i] = input.charCodeAt(i) & 0xff;
      }
      const decoded = new TextDecoder("utf-8", { fatal: false }).decode(bytes);
      if (decoded && decoded !== input && /[À-ỹĐđ]/.test(decoded)) {
        return decoded;
      }
    } catch (_error) {}
    return input;
  }

  function escapeHtml(value) {
    return repairMojibakeText(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function formatDateTime(value) {
    if (!value) return "--";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "--";
    return new Intl.DateTimeFormat("vi-VN", {
      hour12: false,
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(date);
  }

  function renderHistorySummary() {
    if (!el.historyButton) return;
    const history = state.history || {};
    const updatedRecords = Number(history.updated_records || 0);
    const lastUpdatedText = formatDateTime(history.last_updated_at);
    el.historyButton.title =
      "Số bản ghi đã nhập điểm: " + updatedRecords + "\nLần cập nhật gần nhất: " + lastUpdatedText;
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

  function setBusy(isBusy) {
    state.loading = Boolean(isBusy);
    el.tableBody.setAttribute("aria-busy", isBusy ? "true" : "false");
    document.documentElement.classList.toggle("score-busy", Boolean(isBusy));
    updatePublishButtonState();
  }

  function setSaving(isSaving) {
    state.saving = Boolean(isSaving);
    updatePublishButtonState();
    if (el.importExcelButton) {
      const disableImport = state.saving || state.termReadOnly;
      el.importExcelButton.disabled = disableImport;
      el.importExcelButton.classList.toggle("opacity-70", disableImport);
      el.importExcelButton.classList.toggle("cursor-not-allowed", disableImport);
      el.importExcelButton.title = state.termReadOnly ? (state.termReadOnlyReason || "Kỳ quá khứ đã kết thúc. Chỉ cho phép xem điểm.") : "";
    }
  }

  function scoreEquals(a, b) {
    if (a === null || a === undefined || a === "") return b === null || b === undefined || b === "";
    if (b === null || b === undefined || b === "") return false;
    return Number(a) === Number(b);
  }

  function hasLocalPublishableChanges() {
    if (state.termReadOnly) return false;
    if (!el.tableBody || !state.payload || !Array.isArray(state.payload.rows) || !state.payload.rows.length) {
      return false;
    }
    const baselineByStudentId = new Map();
    state.payload.rows.forEach(function (row) {
      baselineByStudentId.set(Number(row.student_id || 0), row || {});
    });

    const domRows = Array.from(el.tableBody.querySelectorAll("tr[data-student-id]"));
    for (let i = 0; i < domRows.length; i += 1) {
      const rowEl = domRows[i];
      const studentId = Number(rowEl.dataset.studentId || 0);
      const baseline = baselineByStudentId.get(studentId);
      if (!baseline) continue;
      const processInput = rowEl.querySelector('[data-score-field="process_score"]');
      const examInput = rowEl.querySelector('[data-score-field="final_exam_score"]');
      const process = state.gradingType === "0_100"
        ? { valid: true, value: null, normalized: "" }
        : normalizeScoreInput(processInput ? processInput.value : "");
      const exam = normalizeScoreInput(examInput ? examInput.value : "");
      if (!process.valid || !exam.valid) continue;
      if (state.gradingType === "0_100" && exam.value === null) continue;
      if (state.gradingType !== "0_100" && (process.value === null || exam.value === null)) continue;

      const baselineProcess = baseline.process_score === null || baseline.process_score === undefined
        ? null
        : Number(baseline.process_score);
      const baselineExam = baseline.final_exam_score === null || baseline.final_exam_score === undefined
        ? null
        : Number(baseline.final_exam_score);
      const isChanged = state.gradingType === "0_100"
        ? !scoreEquals(exam.value, baselineExam)
        : (!scoreEquals(process.value, baselineProcess) || !scoreEquals(exam.value, baselineExam));
      if (isChanged) {
        return true;
      }
    }
    return false;
  }

  function applyPublishMeta(meta) {
    const source = meta || {};
    state.canPublishScores = Boolean(source.can_publish_scores);
    state.publishDisabledReason = repairMojibakeText(String(source.publish_disabled_reason || "").trim());
    state.termReadOnly = Boolean(source.term_read_only);
    state.termReadOnlyReason = repairMojibakeText(String(source.term_read_only_reason || "").trim());
  }

  function updatePublishButtonState() {
    if (el.saveAllButton) {
      const localChangesReadyToPublish = hasLocalPublishableChanges();
      const canPublishNow = !state.termReadOnly && (state.canPublishScores || localChangesReadyToPublish);
      const shouldDisable = state.saving || state.loading || !canPublishNow;
      el.saveAllButton.disabled = shouldDisable;
      el.saveAllButton.classList.toggle("opacity-70", shouldDisable);
      el.saveAllButton.classList.toggle("cursor-not-allowed", shouldDisable);
      if (state.loading) {
        el.saveAllButton.title = "Đang tải dữ liệu điểm.";
      } else if (state.termReadOnly) {
        el.saveAllButton.title = repairMojibakeText(
          state.termReadOnlyReason || "Kỳ quá khứ đã kết thúc. Chỉ cho phép xem điểm."
        );
      } else if (state.saving) {
        el.saveAllButton.title = "Đang công bố điểm.";
      } else if (canPublishNow) {
        el.saveAllButton.title = "";
      } else {
        el.saveAllButton.title = repairMojibakeText(
          state.publishDisabledReason || "Không có điểm mới cần công bố."
        );
      }
    }
  }

  function readPersistedFilters() {
    try {
      const raw = window.sessionStorage.getItem(FILTER_STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_error) {
      return null;
    }
  }

  function getCurrentFilters() {
    function normalizeFilterValue(raw) {
      const text = String(raw || "").trim();
      if (!text) return "";
      const normalized = text.toLowerCase();
      if (
        normalized === "all"
        || normalized === "tất cả"
        || normalized === "tat ca"
        || normalized === "tất cả chuyên ngành"
        || normalized === "tat ca chuyen nganh"
        || normalized === "tất cả lớp học phần"
        || normalized === "tat ca lop hoc phan"
      ) {
        return "";
      }
      return text;
    }

    return {
      cohort: normalizeFilterValue(el.cohort ? el.cohort.value : ""),
      academic_year: normalizeFilterValue(el.academicYear ? el.academicYear.value : ""),
      semester: normalizeFilterValue(el.semester ? el.semester.value : ""),
      major: normalizeFilterValue(el.major ? el.major.value : ""),
      section_id: normalizeFilterValue(el.section ? el.section.value : ""),
      grading_type: normalizeFilterValue(el.gradingType ? el.gradingType.value : ""),
    };
  }

  function areParentFiltersAll(filters) {
    const source = filters || getCurrentFilters();
    return !String(source.cohort || "").trim()
      && !String(source.academic_year || "").trim()
      && !String(source.semester || "").trim()
      && !String(source.major || "").trim();
  }

  function persistFilters() {
    try {
      window.sessionStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(getCurrentFilters()));
    } catch (_error) {}
  }

  function getMainScrollArea() {
    return document.getElementById("mainContent");
  }

  function persistScrollPosition() {
    const mainScrollArea = getMainScrollArea();
    const top = mainScrollArea ? Number(mainScrollArea.scrollTop || 0) : Number(window.scrollY || 0);
    const safeTop = Number.isFinite(top) && top > 0 ? top : 0;
    state.restoredScrollTop = safeTop;
    try {
      window.sessionStorage.setItem(
        SCROLL_STORAGE_KEY,
        JSON.stringify({
          top: safeTop,
        }),
      );
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let rawValue = "";
    try {
      rawValue = window.sessionStorage.getItem(SCROLL_STORAGE_KEY);
    } catch (_error) {
      rawValue = "";
    }
    if (!rawValue) return;
    try {
      const parsed = JSON.parse(rawValue);
      const top = Number(parsed && parsed.top);
      if (!Number.isFinite(top) || top < 0) return;
      state.restoredScrollTop = top;
    } catch (_error) {}
  }

  function applyRestoredScrollIfNeeded() {
    if (!Number.isFinite(state.restoredScrollTop)) return;
    const top = Math.max(0, Number(state.restoredScrollTop || 0));
    const mainScrollArea = getMainScrollArea();
    if (mainScrollArea) {
      mainScrollArea.scrollTop = top;
      window.requestAnimationFrame(function () {
        mainScrollArea.scrollTop = top;
        window.requestAnimationFrame(function () {
          mainScrollArea.scrollTop = top;
        });
      });
      return;
    }
    window.scrollTo(0, top);
    window.requestAnimationFrame(function () {
      window.scrollTo(0, top);
    });
  }

  function closeAllDropdownMenus() {
    dropdownState.instances.forEach(function (instance) {
      if (!instance || !instance.menu || !instance.arrow) return;
      instance.menu.classList.add("hidden");
      instance.arrow.style.transform = "rotate(0deg)";
    });
  }

  function ensureDropdownInstance(select) {
    if (!select) return null;
    const cached = dropdownState.instances.get(select.id);
    if (cached) return cached;

    const parent = select.parentElement;
    if (!parent) return null;

    const wrapper = document.createElement("div");
    wrapper.className = "relative w-full min-w-0 max-w-full";
    if (select.classList.contains("mb-2")) {
      wrapper.classList.add("mb-2");
    }

    const button = document.createElement("button");
    button.type = "button";
    button.className =
      "box-border h-10 w-full min-w-0 max-w-full inline-flex items-center justify-between gap-2 border border-[#bfd8ff] bg-white rounded-[10px] text-sm font-semibold focus:outline-none focus:ring-1 focus:ring-primary px-3 overflow-hidden";

    const text = document.createElement("span");
    text.className = "text-[#1e63e9] truncate text-left";

    const arrow = document.createElement("span");
    arrow.className = "material-symbols-outlined text-[20px] text-slate-700 transition-transform";
    arrow.textContent = "expand_more";

    const menu = document.createElement("ul");
    menu.className =
      "score-filter-dropdown-menu absolute left-0 mt-2 w-full min-w-0 rounded-[10px] border border-[#dbeafe] bg-white shadow-[0_8px_24px_rgba(15,23,42,0.08)] text-sm hidden overflow-x-hidden overflow-y-auto max-h-80 z-50";

    button.appendChild(text);
    button.appendChild(arrow);
    wrapper.appendChild(button);
    wrapper.appendChild(menu);
    parent.insertBefore(wrapper, select.nextSibling);
    select.classList.add("hidden");

    const instance = { select: select, wrapper: wrapper, button: button, text: text, arrow: arrow, menu: menu };
    dropdownState.instances.set(select.id, instance);

    button.addEventListener("click", function (event) {
      event.stopPropagation();
      const willOpen = menu.classList.contains("hidden");
      closeAllDropdownMenus();
      if (willOpen) {
        menu.classList.remove("hidden");
        arrow.style.transform = "rotate(180deg)";
      }
    });

    return instance;
  }

  function syncDropdownFromSelect(select) {
    const instance = ensureDropdownInstance(select);
    if (!instance) return;
    const selectedValue = String(select.value || "");
    const selectedOption = select.options[select.selectedIndex] || null;
    const defaultOption = select.options.length ? select.options[0] : null;
    instance.text.textContent = selectedOption
      ? repairMojibakeText(String(selectedOption.textContent || "").trim())
      : (defaultOption ? repairMojibakeText(String(defaultOption.textContent || "").trim()) : "--");

    const fragment = document.createDocumentFragment();
    Array.from(select.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = repairMojibakeText(String(option.textContent || "").trim());
      const isSelected = optionValue === selectedValue;
      const item = document.createElement("li");
      item.className = [
        "px-4 py-2.5 text-sm font-medium transition-colors cursor-pointer",
        isSelected ? "bg-blue-50 text-primary" : "text-slate-700 hover:bg-slate-50 hover:text-slate-900",
      ].join(" ");
      item.textContent = optionLabel;
      item.addEventListener("click", function () {
        if (optionValue !== String(select.value || "")) {
          select.value = optionValue;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        }
        closeAllDropdownMenus();
        syncDropdownFromSelect(select);
      });
      fragment.appendChild(item);
    });
    instance.menu.replaceChildren(fragment);
    stabilizeDropdownWidth(instance);
  }

  function stabilizeDropdownWidth(instance) {
    if (!instance || !instance.select || !instance.button || !instance.text || !instance.arrow || !instance.menu) return;
    const labels = Array.from(instance.select.options || [])
      .map(function (option) {
        return String(option.textContent || "").trim();
      })
      .filter(Boolean);
    if (!labels.length) return;

    const style = window.getComputedStyle(instance.text);
    const probe = document.createElement("span");
    probe.style.position = "absolute";
    probe.style.visibility = "hidden";
    probe.style.whiteSpace = "nowrap";
    probe.style.fontFamily = style.fontFamily;
    probe.style.fontSize = style.fontSize;
    probe.style.fontWeight = style.fontWeight;
    probe.style.letterSpacing = style.letterSpacing;
    probe.style.lineHeight = style.lineHeight;
    document.body.appendChild(probe);

    let maxTextWidth = 0;
    labels.forEach(function (label) {
      probe.textContent = label;
      maxTextWidth = Math.max(maxTextWidth, probe.getBoundingClientRect().width);
    });
    document.body.removeChild(probe);

    const buttonStyle = window.getComputedStyle(instance.button);
    const paddingLeft = Number.parseFloat(buttonStyle.paddingLeft || "0") || 0;
    const paddingRight = Number.parseFloat(buttonStyle.paddingRight || "0") || 0;
    const iconWidth = instance.arrow.getBoundingClientRect().width || 20;
    const targetWidth = Math.ceil(maxTextWidth + paddingLeft + paddingRight + iconWidth + 8 + 2);

    const parentWidth = instance.wrapper.parentElement
      ? instance.wrapper.parentElement.getBoundingClientRect().width
      : targetWidth;
    const safeWidth = Math.max(96, Math.floor(parentWidth));

    instance.button.style.width = safeWidth + "px";
    instance.menu.style.minWidth = safeWidth + "px";
    instance.wrapper.style.width = "100%";
    instance.button.style.minWidth = "0";
    instance.button.style.maxWidth = "100%";
    instance.menu.style.width = safeWidth + "px";
  }

  function initCustomFilterDropdowns() {
    [el.cohort, el.academicYear, el.semester, el.major, el.section].forEach(function (select) {
      syncDropdownFromSelect(select);
    });

    document.addEventListener("click", function (event) {
      let insideMenu = false;
      dropdownState.instances.forEach(function (instance) {
        if (!instance || !instance.wrapper) return;
        if (instance.wrapper.contains(event.target)) insideMenu = true;
      });
      if (!insideMenu) closeAllDropdownMenus();
    });
    window.addEventListener("resize", function () {
      dropdownState.instances.forEach(function (instance) {
        stabilizeDropdownWidth(instance);
      });
    });
  }

  function refreshAllDropdownWidths() {
    dropdownState.instances.forEach(function (instance) {
      stabilizeDropdownWidth(instance);
    });
  }

  function formatScoreDisplay(value) {
    if (value === null || value === undefined || value === "") return "";
    const rounded = Math.round(Number(value) * 100) / 100;
    let output = String(rounded.toFixed(2)).replace(/0+$/, "").replace(/\.$/, "");
    if (output.indexOf(".") < 0) output += ".0";
    return output;
  }

  function normalizeScoreInput(rawValue) {
    const text = String(rawValue || "").trim().replace(",", ".");
    if (!text) return { valid: true, value: null, normalized: "" };

    let numberValue = null;
    const digitOnlyText = text.replace(/\s+/g, "");
    if (/^\d+$/.test(digitOnlyText)) {
      if (digitOnlyText.length === 1) {
        numberValue = Number(digitOnlyText);
      } else if (digitOnlyText.startsWith("10")) {
        if (digitOnlyText.length === 2) {
          numberValue = 10;
        } else {
          numberValue = Number("10." + digitOnlyText.slice(2));
        }
      } else {
        numberValue = Number(digitOnlyText.charAt(0) + "." + digitOnlyText.slice(1));
      }
    } else {
      numberValue = Number(text);
    }

    if (!Number.isFinite(numberValue) || numberValue < 0 || numberValue > 10) {
      return { valid: false, value: null, normalized: text };
    }
    return { valid: true, value: numberValue, normalized: formatScoreDisplay(numberValue) };
  }

  function getDraftStorageKey() {
    const sectionId = Number(el.section ? el.section.value : 0);
    if (sectionId <= 0) return "";
    return DRAFT_STORAGE_KEY_PREFIX + ":" + String(sectionId) + ":" + String(state.gradingType || "30_70");
  }

  function readDraftScores() {
    const key = getDraftStorageKey();
    if (!key) return {};
    try {
      const raw = window.sessionStorage.getItem(key);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (_error) {
      return {};
    }
  }

  function writeDraftScores(draftMap) {
    const key = getDraftStorageKey();
    if (!key) return;
    try {
      const safeDraft = draftMap && typeof draftMap === "object" ? draftMap : {};
      if (!Object.keys(safeDraft).length) {
        window.sessionStorage.removeItem(key);
        return;
      }
      window.sessionStorage.setItem(key, JSON.stringify(safeDraft));
    } catch (_error) {}
  }

  function upsertDraftScore(studentId, processNormalized, examNormalized) {
    const sid = Number(studentId || 0);
    if (sid <= 0) return;
    const draft = readDraftScores();
    draft[String(sid)] = {
      process_score: String(processNormalized || "").trim(),
      final_exam_score: String(examNormalized || "").trim(),
    };
    writeDraftScores(draft);
  }

  function clearDraftScores() {
    writeDraftScores({});
  }

  function applyDraftScoresToRows(rows) {
    if (!Array.isArray(rows) || !rows.length) return rows;
    const draft = readDraftScores();
    if (!draft || !Object.keys(draft).length) return rows;
    return rows.map(function (row) {
      const sid = String(Number((row || {}).student_id || 0));
      const draftRow = draft[sid];
      if (!draftRow) return row;
      const nextRow = Object.assign({}, row);
      if (state.gradingType !== "0_100") {
        const process = normalizeScoreInput(draftRow.process_score);
        if (process.valid) nextRow.process_score = process.value;
      }
      const exam = normalizeScoreInput(draftRow.final_exam_score);
      if (exam.valid) nextRow.final_exam_score = exam.value;
      const total = computeTotal(
        nextRow.process_score === null || nextRow.process_score === undefined ? null : Number(nextRow.process_score),
        nextRow.final_exam_score === null || nextRow.final_exam_score === undefined ? null : Number(nextRow.final_exam_score),
      );
      nextRow.total_score = total;
      nextRow.status = statusFromScores(
        nextRow.process_score === null || nextRow.process_score === undefined ? null : Number(nextRow.process_score),
        nextRow.final_exam_score === null || nextRow.final_exam_score === undefined ? null : Number(nextRow.final_exam_score),
        total,
      ).label;
      return nextRow;
    });
  }

  function computeTotal(processScore, finalExamScore) {
    if (state.gradingType === "0_100") {
      if (finalExamScore === null) return 0;
      return Math.round(finalExamScore * 10) / 10;
    }
    if (processScore === null || finalExamScore === null) return 0;
    return Math.round((processScore * 0.4 + finalExamScore * 0.6) * 10) / 10;
  }

  function statusFromScores(processScore, finalExamScore, totalScore) {
    if (state.gradingType === "0_100") {
      if (finalExamScore === null) {
        return {
          label: "Đang học",
          className: "px-3 py-1 bg-blue-100 text-blue-700 rounded-full text-[10px] font-bold uppercase",
        };
      }
      if (totalScore >= 4) {
        return {
          label: "Đạt",
          className: "px-3 py-1 bg-green-100 text-green-700 rounded-full text-[10px] font-bold uppercase",
        };
      }
      return {
        label: "Rớt",
        className: "px-3 py-1 bg-red-100 text-red-700 rounded-full text-[10px] font-bold uppercase",
      };
    }
    if (processScore === null && finalExamScore === null) {
      return {
        label: "Đang học",
        className: "px-3 py-1 bg-blue-100 text-blue-700 rounded-full text-[10px] font-bold uppercase",
      };
    }
    if (processScore === null || finalExamScore === null) {
      return {
        label: "Đang học",
        className: "px-3 py-1 bg-blue-100 text-blue-700 rounded-full text-[10px] font-bold uppercase",
      };
    }
    if (totalScore >= 4) {
      return {
        label: "Đạt",
        className: "px-3 py-1 bg-green-100 text-green-700 rounded-full text-[10px] font-bold uppercase",
      };
    }
    return {
      label: "Rớt",
      className: "px-3 py-1 bg-red-100 text-red-700 rounded-full text-[10px] font-bold uppercase",
    };
  }

  function setSelectOptions(select, values, formatter, keepValue, defaultLabelText) {
    if (!select) return;
    const previous = keepValue ? String(select.value || "") : "";
    const defaultLabel = String(defaultLabelText || "Tất cả");
    const options = [{ value: "", label: defaultLabel }];
    values.forEach(function (item) {
      const value = String(item || "").trim();
      if (!value) return;
      options.push({
        value: value,
        label: typeof formatter === "function" ? formatter(value) : value,
      });
    });
    select.innerHTML = options
      .map(function (option) {
        return '<option value="' + escapeHtml(option.value) + '">' + escapeHtml(option.label) + "</option>";
      })
      .join("");
    if (keepValue && options.some(function (option) { return option.value === previous; })) {
      select.value = previous;
    } else {
      select.value = "";
    }
  }

  function setSectionOptions(select, options, keepValue) {
    if (!select) return;
    const previous = keepValue ? String(select.value || "") : "";
    const list = [
      { value: "", label: "Tất cả lớp học phần" },
    ];
    (options || []).forEach(function (item) {
      const subjectName = String(item.subject_name || "").trim();
      const classCode = String(item.class_code || "").trim();
      const subjectCode = String(item.subject_code || "").trim();
      let label = subjectName;
      if (!label) {
        label = [classCode, subjectCode].filter(Boolean).join(" - ");
      }
      list.push({
        value: String(item.id || ""),
        label: label || "--",
      });
    });
    select.innerHTML = list
      .map(function (option) {
        return '<option value="' + escapeHtml(option.value) + '">' + escapeHtml(option.label) + "</option>";
      })
      .join("");
    if (keepValue && list.some(function (option) { return option.value === previous; })) {
      select.value = previous;
    } else {
      select.value = "";
    }
  }

  function renderSectionHeader(section) {
    if (el.sectionCodeBadge) {
      if (section && section.class_code) {
        const rawClassCode = String(section.class_code || "").trim();
        const compactClassCode = rawClassCode.replace(/^\d{8}\./, "");
        el.sectionCodeBadge.textContent = "Lớp học phần: " + (compactClassCode || rawClassCode || "--");
      } else {
        el.sectionCodeBadge.textContent = "Lớp học phần: --";
      }
    }
    if (el.sectionNameLabel) {
      const rawName = section && section.subject_name
        ? repairMojibakeText(section.subject_name)
        : "Chưa chọn lớp học phần";
      const markerMatch = rawName.match(/^(.*?)(\s*\(\*\*\)\s*)$/);
      if (markerMatch) {
        const mainName = String(markerMatch[1] || "").trim();
        const marker = "(**)";
        el.sectionNameLabel.innerHTML =
          escapeHtml(mainName) +
          ' <span class="text-[1em] font-semibold text-slate-500 align-middle">' +
          escapeHtml(marker) +
          "</span>";
      } else {
        el.sectionNameLabel.textContent = rawName;
      }
    }
  }

  function avatarSeed(fullName, fallback) {
    const parts = String(fullName || "").trim().split(/\s+/).filter(Boolean);
    if (!parts.length) return String(fallback || "").slice(0, 2).toUpperCase();
    return (parts[0][0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
  }

  function renderEmptyRow(message) {
    el.tableBody.innerHTML =
      '<tr><td colspan="6" class="px-6 py-8 text-center text-sm text-slate-500">' +
      escapeHtml(message) +
      "</td></tr>";
  }

  function setPaginationControlsEnabled(totalPages) {
    const hasPrev = state.currentPage > 1;
    const hasNext = state.currentPage < totalPages;
    if (el.pagePrevButton) {
      el.pagePrevButton.disabled = !hasPrev;
      el.pagePrevButton.classList.toggle("opacity-40", !hasPrev);
      el.pagePrevButton.classList.toggle("cursor-not-allowed", !hasPrev);
    }
    if (el.pageNextButton) {
      el.pageNextButton.disabled = !hasNext;
      el.pageNextButton.classList.toggle("opacity-40", !hasNext);
      el.pageNextButton.classList.toggle("cursor-not-allowed", !hasNext);
    }
  }

  function createPageButton(page, isActive) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.page = String(page);
    button.className = isActive
      ? "w-8 h-8 flex items-center justify-center rounded border-none bg-primary text-white text-[10px] font-black"
      : "w-8 h-8 flex items-center justify-center rounded border border-slate-200 bg-white text-[10px] font-bold text-slate-600 hover:bg-slate-50";
    button.textContent = String(page);
    return button;
  }

  function createEllipsis() {
    const span = document.createElement("span");
    span.className = "w-8 h-8 inline-flex items-center justify-center text-slate-400 text-xs font-bold";
    span.textContent = "...";
    return span;
  }

  function buildPageItems(currentPage, totalPages) {
    if (totalPages <= 5) {
      return Array.from({ length: totalPages }, function (_item, index) {
        return index + 1;
      });
    }
    const items = [1];
    const start = Math.max(2, currentPage - 1);
    const end = Math.min(totalPages - 1, currentPage + 1);
    if (start > 2) items.push("ellipsis-start");
    for (let page = start; page <= end; page += 1) items.push(page);
    if (end < totalPages - 1) items.push("ellipsis-end");
    items.push(totalPages);
    return items;
  }

  function renderPagination(totalItems) {
    const totalPages = Math.max(1, Math.ceil(totalItems / state.pageSize));
    state.currentPage = Math.min(Math.max(1, state.currentPage), totalPages);
    setPaginationControlsEnabled(totalPages);
    if (!el.pageButtons) return;
    el.pageButtons.replaceChildren();
    const pageItems = buildPageItems(state.currentPage, totalPages);
    pageItems.forEach(function (item) {
      if (typeof item === "number") {
        el.pageButtons.appendChild(createPageButton(item, item === state.currentPage));
      } else {
        el.pageButtons.appendChild(createEllipsis());
      }
    });
  }

  function renderRangeLabel(totalItems, startIndex, endIndex) {
    if (!el.rangeLabel) return;
    el.rangeLabel.textContent =
      "Hiển thị " + startIndex + " - " + endIndex + " trong tổng số " + totalItems + " môn học";
  }

  function renderRows(rows) {
    if (!Array.isArray(rows) || !rows.length) {
      state.rowsSignature = "__empty__";
      renderEmptyRow("Chưa có dữ liệu sinh viên cho bộ lọc hiện tại.");
      renderRangeLabel(0, 0, 0);
      renderPagination(0);
      return;
    }
    renderPagination(rows.length);
    const start = (state.currentPage - 1) * state.pageSize;
    const endExclusive = Math.min(start + state.pageSize, rows.length);
    const visibleRows = rows.slice(start, endExclusive);
    state.rowsSignature = JSON.stringify(
      visibleRows.map(function (row) {
        return [Number(row.student_id || 0), row.process_score, row.final_exam_score, row.total_score, row.status];
      }),
    );

    const html = visibleRows
      .map(function (row) {
        const inputDisabled = state.termReadOnly ? " disabled" : "";
        const inputReadOnlyClass = state.termReadOnly ? " opacity-70 cursor-not-allowed" : "";
        const processReadOnly = state.gradingType === "0_100";
        const processDisabled = processReadOnly || state.termReadOnly;
        const processExtraClass = processReadOnly ? " opacity-70 cursor-not-allowed" : "";
        const processValue = row.process_score === null || row.process_score === undefined ? "" : formatScoreDisplay(row.process_score);
        const examValue = row.final_exam_score === null || row.final_exam_score === undefined ? "" : formatScoreDisplay(row.final_exam_score);
        const totalScore = Number(row.total_score || 0);
        const status = statusFromScores(
          row.process_score === null || row.process_score === undefined ? null : Number(row.process_score),
          row.final_exam_score === null || row.final_exam_score === undefined ? null : Number(row.final_exam_score),
          totalScore,
        );

        return (
          '<tr class="hover:bg-slate-50/30 transition-colors" data-student-id="' +
          escapeHtml(row.student_id) +
          '">' +
          '<td class="px-6 py-4 text-sm font-bold text-primary">' +
          escapeHtml(row.student_code) +
          "</td>" +
          '<td class="px-6 py-4">' +
          '<div class="flex items-center gap-3">' +
          '<div class="w-8 h-8 rounded-full bg-slate-100 flex items-center justify-center text-[10px] font-bold text-slate-600">' +
          escapeHtml(row.avatar_seed || avatarSeed(row.full_name, row.student_code)) +
          "</div>" +
          '<span class="text-sm font-semibold text-slate-700">' +
          escapeHtml(row.full_name) +
          "</span>" +
          "</div>" +
          "</td>" +
          '<td class="px-6 py-4 text-center">' +
          (
            processReadOnly
              ? '<span class="inline-block w-16 mx-auto text-center font-bold text-sm text-slate-500">-</span>'
              : '<input data-score-field="process_score" class="score-input w-16 mx-auto text-center border-none bg-surface-container rounded font-bold text-sm focus:ring-1 focus:ring-primary py-1' + inputReadOnlyClass + processExtraClass + '" type="text"' + (processDisabled ? " disabled" : "") + ' value="' +
                escapeHtml(processValue) +
                '" placeholder="--" />'
          ) +
          "</td>" +
          '<td class="px-6 py-4 text-center">' +
          '<input data-score-field="final_exam_score" class="score-input w-16 mx-auto text-center border-none bg-surface-container rounded font-bold text-sm focus:ring-1 focus:ring-primary py-1' + inputReadOnlyClass + '" type="text"' + inputDisabled + ' value="' +
          escapeHtml(examValue) +
          '" placeholder="--" />' +
          "</td>" +
          '<td data-score-cell="total" class="px-6 py-4 text-center text-sm font-semibold tabular-nums ' +
          (totalScore < 4 && (state.gradingType === "0_100" ? (row.final_exam_score !== null) : (row.process_score !== null && row.final_exam_score !== null)) ? "text-red-600" : "text-slate-900") +
          '">' +
          totalScore.toFixed(1) +
          "</td>" +
          '<td class="px-6 py-4"><span data-score-cell="status" class="' +
          status.className +
          '">' +
          escapeHtml(status.label) +
          "</span></td>" +
          "</tr>"
        );
      })
      .join("");

    window.requestAnimationFrame(function () {
      el.tableBody.innerHTML = html;
      applyRestoredScrollIfNeeded();
    });
    renderRangeLabel(rows.length, start + 1, endExclusive);
  }

  function renderFromPayload(payload) {
    const filters = (payload && payload.filters) || {};
    const selected = filters.selected || {};
    setSelectOptions(el.cohort, filters.cohorts || [], null, true);
    setSelectOptions(el.academicYear, filters.academic_years || [], null, false);
    setSelectOptions(el.semester, filters.semesters || [], function (value) { return "HK" + value; }, false);
    setSelectOptions(el.major, filters.majors || [], null, true, "Tất cả chuyên ngành");
    setSectionOptions(el.section, filters.sections || [], true);

    if (el.cohort) el.cohort.value = String(selected.cohort || "");
    if (el.academicYear) el.academicYear.value = String(selected.academic_year || "");
    if (el.semester) el.semester.value = Number(selected.semester || 0) > 0 ? String(selected.semester) : "";
    if (el.major) el.major.value = String(selected.major || "");
    if (el.section) {
      el.section.value = Number(selected.section_id || 0) > 0 ? String(selected.section_id) : "";
    }
    syncDropdownFromSelect(el.cohort);
    syncDropdownFromSelect(el.academicYear);
    syncDropdownFromSelect(el.semester);
    syncDropdownFromSelect(el.major);
    syncDropdownFromSelect(el.section);
    persistFilters();
    state.restoredFiltersApplied = true;

    const payloadGradingType = String(payload && payload.meta ? (payload.meta.grading_type || "") : "").trim();
    if (payloadGradingType === "0_100" || payloadGradingType === "30_70") {
      state.gradingType = payloadGradingType;
    }
    if (el.gradingType) {
      el.gradingType.value = state.gradingType;
      syncDropdownFromSelect(el.gradingType);
    }
    if (el.processHeader) {
      el.processHeader.textContent = state.gradingType === "0_100" ? "Điểm quá trình" : "Điểm quá trình (40%)";
    }
    if (el.finalExamHeader) {
      el.finalExamHeader.textContent = state.gradingType === "0_100" ? "Điểm thi kết thúc" : "Điểm thi kết thúc (60%)";
    }

    renderSectionHeader(payload.section || {});
    applyPublishMeta(payload && payload.meta ? payload.meta : null);
    const rowsWithDraft = applyDraftScoresToRows(payload.rows || []);
    if (state.payload) {
      state.payload.rows = rowsWithDraft;
    }
    renderRows(rowsWithDraft);
    setSaving(state.saving);
    updatePublishButtonState();
    state.history = payload && payload.meta ? payload.meta.history || null : null;
    renderHistorySummary();
  }

  function buildDashboardUrl() {
    const url = new URL(endpoints.dashboard, window.location.origin);
    const current = getCurrentFilters();
    const restored = (!state.restoredFiltersApplied && state.restoredFilters) ? state.restoredFilters : null;
    state.usedRestoredFiltersInLastRequest = Boolean(restored);
    const cohort = String((restored && restored.cohort) || "").trim() || current.cohort;
    const academicYear = String((restored && restored.academic_year) || "").trim() || current.academic_year;
    const semester = String((restored && restored.semester) || "").trim() || current.semester;
    const major = String((restored && restored.major) || "").trim() || current.major;
    const sectionId = String((restored && restored.section_id) || "").trim() || current.section_id;
    const gradingType = String((restored && restored.grading_type) || "").trim() || state.gradingType;
    if (cohort) url.searchParams.set("cohort", cohort);
    if (academicYear) url.searchParams.set("academic_year", academicYear);
    if (semester) url.searchParams.set("semester", semester);
    if (major) url.searchParams.set("major", major);
    if (sectionId) url.searchParams.set("section_id", sectionId);
    url.searchParams.set("grading_type", gradingType);
    return url.toString();
  }

  function shouldRetryWithoutRestoredFilters(payload) {
    if (state.restoredFiltersApplied) return false;
    if (!state.usedRestoredFiltersInLastRequest) return false;
    if (state.restoredFallbackTried) return false;
    const filters = (payload && payload.filters) || {};
    const sections = Array.isArray(filters.sections) ? filters.sections : [];
    const rows = Array.isArray(payload && payload.rows) ? payload.rows : [];
    return sections.length === 0 && rows.length === 0;
  }

  async function fetchDashboard() {
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    state.requestId += 1;
    const requestId = state.requestId;
    setBusy(true);

    try {
      const response = await fetch(buildDashboardUrl(), {
        method: "GET",
        credentials: "same-origin",
        signal: state.controller.signal,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      if (requestId !== state.requestId) return;

      if (shouldRetryWithoutRestoredFilters(payload)) {
        state.restoredFallbackTried = true;
        state.restoredFilters = null;
        state.restoredFiltersApplied = true;
        if (state.controller) {
          state.controller.abort();
        }
        fetchDashboard();
        return;
      }

      state.payload = payload;
      renderFromPayload(payload);
    } catch (error) {
      if (error.name !== "AbortError") {
        if (!state.payload) {
          state.rowsSignature = "";
          renderEmptyRow("Không thể tải dữ liệu điểm lúc này.");
        }
      }
    } finally {
      if (requestId === state.requestId) {
        setBusy(false);
        releaseHydration();
      }
    }
  }

  function updateRowVisual(row) {
    if (!row) return true;
    const processInput = row.querySelector('[data-score-field="process_score"]');
    const examInput = row.querySelector('[data-score-field="final_exam_score"]');
    const totalCell = row.querySelector('[data-score-cell="total"]');
    const statusCell = row.querySelector('[data-score-cell="status"]');

    const process = state.gradingType === "0_100"
      ? { valid: true, value: null, normalized: "" }
      : normalizeScoreInput(processInput ? processInput.value : "");
    const exam = normalizeScoreInput(examInput ? examInput.value : "");

    [processInput, examInput].forEach(function (input) {
      if (!input) return;
      input.classList.remove("ring-2", "ring-red-400");
    });
    if (!process.valid && processInput) processInput.classList.add("ring-2", "ring-red-400");
    if (!exam.valid && examInput) examInput.classList.add("ring-2", "ring-red-400");

    if (!process.valid || !exam.valid) return false;

    const total = computeTotal(process.value, exam.value);
    const status = statusFromScores(process.value, exam.value, total);
    if (totalCell) {
      totalCell.textContent = total.toFixed(1);
      totalCell.classList.toggle("text-red-600", total < 4 && process.value !== null && exam.value !== null);
      totalCell.classList.toggle("text-slate-900", !(total < 4 && process.value !== null && exam.value !== null));
    }
    if (statusCell) {
      statusCell.className = status.className;
      statusCell.textContent = status.label;
    }
    return true;
  }

  function collectRowsForSave() {
    const rows = Array.from(el.tableBody.querySelectorAll("tr[data-student-id]"));
    const payloadRows = [];
    let valid = true;
    const baselineByStudentId = new Map();
    if (state.payload && Array.isArray(state.payload.rows)) {
      state.payload.rows.forEach(function (item) {
        baselineByStudentId.set(Number(item.student_id || 0), item || {});
      });
    }

    rows.forEach(function (row) {
      const isValidRow = updateRowVisual(row);
      if (!isValidRow) {
        valid = false;
      }
      const processInput = row.querySelector('[data-score-field="process_score"]');
      const examInput = row.querySelector('[data-score-field="final_exam_score"]');
      const process = state.gradingType === "0_100"
        ? { valid: true, value: null, normalized: "" }
        : normalizeScoreInput(processInput ? processInput.value : "");
      const exam = normalizeScoreInput(examInput ? examInput.value : "");
      const baseline = baselineByStudentId.get(Number(row.dataset.studentId || 0)) || {};
      const baselineProcess = baseline.process_score === null || baseline.process_score === undefined
        ? ""
        : Number(baseline.process_score).toFixed(1);
      payloadRows.push({
        student_id: Number(row.dataset.studentId || 0),
        process_score: state.gradingType === "0_100"
          ? baselineProcess
          : (process.value === null ? "" : process.normalized),
        final_exam_score: exam.value === null ? "" : exam.normalized,
      });
    });

    return { valid: valid, rows: payloadRows };
  }

  function requestPublishConfirmation() {
    if (!el.publishConfirmModal || !el.publishConfirmCancel || !el.publishConfirmAccept) {
      return Promise.resolve(window.confirm("Bạn có chắc muốn công bố toàn bộ điểm không?"));
    }

    return new Promise(function (resolve) {
      const modal = el.publishConfirmModal;
      const cancelButton = el.publishConfirmCancel;
      const acceptButton = el.publishConfirmAccept;
      let settled = false;

      function close(result) {
        if (settled) return;
        settled = true;
        modal.classList.add("hidden");
        modal.classList.remove("flex");
        modal.setAttribute("aria-hidden", "true");
        document.removeEventListener("keydown", onKeydown);
        modal.removeEventListener("click", onBackdropClick);
        cancelButton.removeEventListener("click", onCancel);
        acceptButton.removeEventListener("click", onAccept);
        resolve(Boolean(result));
      }

      function onKeydown(event) {
        if (event.key === "Escape") close(false);
      }

      function onBackdropClick(event) {
        if (event.target === modal) close(false);
      }

      function onCancel() {
        close(false);
      }

      function onAccept() {
        close(true);
      }

      modal.classList.remove("hidden");
      modal.classList.add("flex");
      modal.setAttribute("aria-hidden", "false");
      document.addEventListener("keydown", onKeydown);
      modal.addEventListener("click", onBackdropClick);
      cancelButton.addEventListener("click", onCancel);
      acceptButton.addEventListener("click", onAccept);
      acceptButton.focus();
    });
  }

  async function saveAllScores() {
    const sectionId = Number(el.section ? el.section.value : 0);
    if (!sectionId) {
      window.alert("Vui lòng chọn lớp học phần trước khi lưu điểm.");
      return;
    }
    const collected = collectRowsForSave();
    if (!collected.valid) {
      window.alert("Có điểm không hợp lệ. Vui lòng nhập điểm trong khoảng 0 đến 10.");
      return;
    }
    updatePublishButtonState();
    if (el.saveAllButton && el.saveAllButton.disabled) {
      return;
    }
    const confirmed = await requestPublishConfirmation();
    if (!confirmed) {
      return;
    }

    setSaving(true);
    try {
      const response = await fetch(endpoints.bulkSave, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        body: JSON.stringify({
          section_id: sectionId,
          major: String(el.major ? el.major.value : "").trim(),
          grading_type: state.gradingType,
          scores: collected.rows,
        }),
      });
      const data = await response.json().catch(function () { return {}; });
      if (!response.ok || data.success === false) {
        applyPublishMeta(data || {});
        updatePublishButtonState();
        throw new Error(data.message || data.error || "Không thể công bố điểm.");
      }

      if (state.payload) {
        state.payload.rows = Array.isArray(data.rows) ? data.rows : state.payload.rows;
        state.payload.meta = state.payload.meta || {};
        state.payload.meta.total_students = state.payload.rows.length;
        state.payload.meta.history = data.history || state.payload.meta.history || null;
        state.payload.meta.can_publish_scores = Boolean(data.can_publish_scores);
        state.payload.meta.publish_disabled_reason = String(data.publish_disabled_reason || "");
        state.payload.meta.valid_scored_students = Number(data.valid_scored_students || 0);
        state.payload.meta.pending_publish_students = Number(data.pending_publish_students || 0);
        state.history = state.payload.meta.history || null;
        applyPublishMeta(state.payload.meta);
        renderRows(state.payload.rows);
        clearDraftScores();
        updatePublishButtonState();
        renderHistorySummary();
      } else {
        await fetchDashboard();
      }
    } catch (error) {
      const message = String(error && error.message ? error.message : "").trim();
      if (message === "Không có điểm mới cần công bố.") {
        return;
      }
      window.alert(message || "Không thể lưu điểm lúc này.");
    } finally {
      setSaving(false);
    }
  }

  function resetImportInput() {
    if (el.importExcelInput) {
      el.importExcelInput.value = "";
    }
  }

  function formatImportErrors(errors) {
    if (!Array.isArray(errors) || !errors.length) return "";
    const lines = errors.slice(0, 8);
    const suffix = errors.length > lines.length ? "\n..." : "";
    return lines.join("\n") + suffix;
  }

  async function importScoresFromExcel(file) {
    if (!file) return;
    const sectionId = Number(el.section ? el.section.value : 0);
    const selectedMajor = String(el.major ? el.major.value : "").trim();
    if (!sectionId) {
      window.alert("Vui lòng chọn lớp học phần trước khi nhập điểm từ Excel.");
      resetImportInput();
      return;
    }
    if (!endpoints.importPreview || !endpoints.importApply) {
      window.alert("Chức năng nhập Excel chưa được cấu hình.");
      resetImportInput();
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    formData.append("section_id", String(sectionId));
    formData.append("major", selectedMajor);

    setSaving(true);
    try {
      const previewResponse = await fetch(endpoints.importPreview, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        body: formData,
      });
      const previewData = await previewResponse.json().catch(function () { return {}; });
      if (!previewResponse.ok) {
        const errorSummary = formatImportErrors(previewData.errors || []);
        const message = (previewData.error || "File nhập điểm không hợp lệ.") + (errorSummary ? "\n\n" + errorSummary : "");
        throw new Error(message);
      }

      const rows = Array.isArray(previewData.rows) ? previewData.rows : [];
      if (!rows.length) {
        throw new Error("Không có dòng dữ liệu hợp lệ để nhập.");
      }

      const applyResponse = await fetch(endpoints.importApply, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json; charset=UTF-8",
          "X-CSRFToken": getCsrfToken(),
          Accept: "application/json",
        },
        body: JSON.stringify({
          section_id: sectionId,
          major: selectedMajor,
          rows: rows,
          has_process_score_column: Boolean(previewData.has_process_score_column),
          has_final_exam_score_column: Boolean(previewData.has_final_exam_score_column),
        }),
      });
      const applyData = await applyResponse.json().catch(function () { return {}; });
      if (!applyResponse.ok) {
        throw new Error(applyData.error || "Không thể nhập điểm từ Excel.");
      }

      if (state.payload) {
        state.payload.rows = Array.isArray(applyData.rows) ? applyData.rows : state.payload.rows;
        state.payload.meta = state.payload.meta || {};
        state.payload.meta.total_students = state.payload.rows.length;
        state.payload.meta.history = applyData.history || state.payload.meta.history || null;
        state.payload.meta.can_publish_scores = Boolean(applyData.can_publish_scores);
        state.payload.meta.publish_disabled_reason = String(applyData.publish_disabled_reason || "");
        state.payload.meta.valid_scored_students = Number(applyData.valid_scored_students || 0);
        state.payload.meta.pending_publish_students = Number(applyData.pending_publish_students || 0);
        state.history = state.payload.meta.history || null;
        applyPublishMeta(state.payload.meta);
        renderRows(state.payload.rows);
        clearDraftScores();
        updatePublishButtonState();
        renderHistorySummary();
      } else {
        await fetchDashboard();
      }
    } catch (error) {
      window.alert(error.message || "Không thể nhập điểm từ Excel.");
    } finally {
      setSaving(false);
      resetImportInput();
    }
  }

  function bindEvents() {
    [el.cohort, el.academicYear, el.semester, el.major, el.section, el.gradingType].forEach(function (select) {
      if (!select) return;
      select.addEventListener("change", function () {
        state.currentPage = 1;
        const isParentFilter =
          select === el.cohort || select === el.academicYear || select === el.semester || select === el.major;
        syncDropdownFromSelect(select);
        if (select === el.gradingType) {
          const selectedGradingType = String(el.gradingType.value || "30_70").trim();
          state.gradingType = selectedGradingType === "0_100" ? "0_100" : "30_70";
          if (el.processHeader) {
            el.processHeader.textContent = state.gradingType === "0_100" ? "Điểm quá trình" : "Điểm quá trình (40%)";
          }
          if (el.finalExamHeader) {
            el.finalExamHeader.textContent = state.gradingType === "0_100" ? "Điểm thi kết thúc" : "Điểm thi kết thúc (60%)";
          }
        }
        persistFilters();
        if (!state.saving) {
          fetchDashboard();
        }
      });
    });

    if (el.saveAllButton) {
      el.saveAllButton.addEventListener("click", function () {
        if (state.saving) return;
        saveAllScores();
      });
    }

    if (el.downloadTemplateButton) {
      el.downloadTemplateButton.addEventListener("click", function (event) {
        event.preventDefault();
        if (!endpoints.importTemplate) return;
        const sectionId = Number(el.section ? el.section.value : 0);
        const selectedMajor = String(el.major ? el.major.value : "").trim();
        const url = new URL(endpoints.importTemplate, window.location.origin);
        if (sectionId > 0) {
          url.searchParams.set("section_id", String(sectionId));
        }
        if (selectedMajor) {
          url.searchParams.set("major", selectedMajor);
        }
        window.location.href = url.toString();
      });
    }

    if (el.importExcelButton && el.importExcelInput) {
      el.importExcelButton.addEventListener("click", function () {
        if (state.saving || state.termReadOnly) return;
        el.importExcelInput.click();
      });
      el.importExcelInput.addEventListener("change", function (event) {
        const input = event.target;
        const file = input && input.files && input.files[0] ? input.files[0] : null;
        if (!file) return;
        importScoresFromExcel(file);
      });
    }

    if (el.pagePrevButton) {
      el.pagePrevButton.addEventListener("click", function () {
        if (state.currentPage <= 1 || !state.payload || !Array.isArray(state.payload.rows)) return;
        state.currentPage -= 1;
        renderRows(state.payload.rows || []);
      });
    }
    if (el.pageNextButton) {
      el.pageNextButton.addEventListener("click", function () {
        if (!state.payload || !Array.isArray(state.payload.rows)) return;
        const totalPages = Math.max(1, Math.ceil((state.payload.rows.length || 0) / state.pageSize));
        if (state.currentPage >= totalPages) return;
        state.currentPage += 1;
        renderRows(state.payload.rows || []);
      });
    }
    if (el.pageButtons) {
      el.pageButtons.addEventListener("click", function (event) {
        const button = event.target.closest("button[data-page]");
        if (!button || !state.payload || !Array.isArray(state.payload.rows)) return;
        const nextPage = Number(button.dataset.page || 1);
        if (!Number.isFinite(nextPage) || nextPage < 1 || nextPage === state.currentPage) return;
        state.currentPage = nextPage;
        renderRows(state.payload.rows || []);
      });
    }

    if (el.tableBody) {
      el.tableBody.addEventListener("input", function (event) {
        const input = event.target.closest(".score-input");
        if (!input) return;
        const row = input.closest("tr[data-student-id]");
        if (row) {
          const processInput = row.querySelector('[data-score-field="process_score"]');
          const examInput = row.querySelector('[data-score-field="final_exam_score"]');
          const process = state.gradingType === "0_100"
            ? { valid: true, value: null, normalized: "" }
            : normalizeScoreInput(processInput ? processInput.value : "");
          const exam = normalizeScoreInput(examInput ? examInput.value : "");
          upsertDraftScore(row.dataset.studentId, process.valid ? process.normalized : "", exam.valid ? exam.normalized : "");
        }
        updateRowVisual(row);
        updatePublishButtonState();
      });
      el.tableBody.addEventListener("blur", function (event) {
        const input = event.target.closest(".score-input");
        if (!input) return;
        const normalized = normalizeScoreInput(input.value);
        if (normalized.valid) {
          input.value = normalized.value === null ? "" : normalized.normalized;
        }
        const row = input.closest("tr[data-student-id]");
        if (row) {
          const processInput = row.querySelector('[data-score-field="process_score"]');
          const examInput = row.querySelector('[data-score-field="final_exam_score"]');
          const process = state.gradingType === "0_100"
            ? { valid: true, value: null, normalized: "" }
            : normalizeScoreInput(processInput ? processInput.value : "");
          const exam = normalizeScoreInput(examInput ? examInput.value : "");
          upsertDraftScore(row.dataset.studentId, process.valid ? process.normalized : "", exam.valid ? exam.normalized : "");
        }
        updatePublishButtonState();
      }, true);
    }

    const mainScrollArea = getMainScrollArea();
    if (mainScrollArea) {
      let ticking = false;
      mainScrollArea.addEventListener(
        "scroll",
        function () {
          if (ticking) return;
          ticking = true;
          window.requestAnimationFrame(function () {
            persistScrollPosition();
            ticking = false;
          });
        },
        { passive: true },
      );
    } else {
      let ticking = false;
      window.addEventListener(
        "scroll",
        function () {
          if (ticking) return;
          ticking = true;
          window.requestAnimationFrame(function () {
            persistScrollPosition();
            ticking = false;
          });
        },
        { passive: true },
      );
    }

    document.addEventListener("submit", persistScrollPosition, true);
    document.addEventListener(
      "click",
      function (event) {
        const target = event.target;
        if (!(target instanceof Element)) return;
        const actionable = target.closest("a,button");
        if (!actionable) return;
        persistScrollPosition();
      },
      true,
    );
    window.addEventListener("beforeunload", persistScrollPosition, { passive: true });
    window.addEventListener("pagehide", persistScrollPosition);
  }

  renderEmptyRow("Đang tải dữ liệu điểm...");
  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }
  restoreScrollPosition();
  applyRestoredScrollIfNeeded();
  state.restoredFilters = readPersistedFilters();
  initCustomFilterDropdowns();
  bindEvents();
  if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === "function") {
    document.fonts.ready.then(function () {
      refreshAllDropdownWidths();
    });
  } else {
    window.addEventListener("load", function () {
      refreshAllDropdownWidths();
    });
  }
  updatePublishButtonState();
  fetchDashboard();
});





