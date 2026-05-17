document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const settingsApi = body.dataset.generalSettingsApi || "";

  const el = {
    pageHeader: document.querySelector("header"),
    academicYearMode: document.getElementById("generalAcademicYearMode"),
    currentAcademicYear: document.getElementById("generalCurrentAcademicYear"),
    currentAcademicYearOptions: document.getElementById("generalCurrentAcademicYearOptions"),
    currentAcademicYearHint: document.getElementById("generalCurrentAcademicYearHint"),
    defaultSemester: document.getElementById("generalDefaultSemester"),
    semesterButtons: Array.from(document.querySelectorAll(".general-semester-btn")),
    registrationDeadline: document.getElementById("generalRegistrationDeadline"),
    tuitionPerCredit: document.getElementById("generalTuitionPerCredit"),
    warningLv3: document.getElementById("generalWarningLv3"),
    warningLv2: document.getElementById("generalWarningLv2"),
    warningLv1: document.getElementById("generalWarningLv1"),
    maintenanceMode: document.getElementById("generalMaintenanceMode"),
    maintenanceGuideStatus: document.getElementById("generalMaintenanceGuideStatus"),
    sessionTimeout: document.getElementById("generalSessionTimeoutMinutes"),
    resetSecurityBtn: document.getElementById("generalResetSecurityBtn"),
    saveBtn: document.getElementById("generalSaveBtn"),
    cancelBtn: document.getElementById("generalCancelBtn"),
    status: document.getElementById("generalSaveStatus"),
    statusMessage: document.getElementById("generalSaveStatusMessage"),
    statusClose: document.getElementById("generalSaveStatusClose"),
  };

  let state = {
    snapshot: null,
    busy: false,
  };
  let statusHideTimer = null;
  let statusLeaveTimer = null;
  let academicYearModeDropdown = null;
  let sessionTimeoutDropdown = null;

  function parseInitialPayload() {
    const node = document.getElementById("generalInitialSettingsPayload");
    if (!node || !node.textContent) return null;
    try {
      return JSON.parse(node.textContent);
    } catch (_error) {
      return null;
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

  function readJsonSafe(response) {
    return response.json().catch(function () {
      return {};
    });
  }

  function normalizeAcademicYear(value) {
    return String(value || "")
      .trim()
      .replace(/[–—]/g, "-")
      .replace(/\s*-\s*/g, "-");
  }

  function parseCurrencyNumber(value) {
    const digits = String(value || "").replace(/[^\d]/g, "");
    if (!digits) return 0;
    return Number.parseInt(digits, 10) || 0;
  }

  function formatCurrencyWithDots(value) {
    const numberValue = Number.parseInt(value, 10) || 0;
    if (numberValue <= 0) return "";
    return String(numberValue).replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function buildManualAcademicYearOptions() {
    const currentYear = new Date().getFullYear();
    const options = [];
    for (let year = currentYear - 5; year <= currentYear + 5; year += 1) {
      options.push(String(year) + "-" + String(year + 1));
    }
    return options.sort().reverse();
  }

  function renderAcademicYearOptions(selectedValue) {
    if (!el.currentAcademicYear) return;
    const selected = normalizeAcademicYear(selectedValue || "");
    const mode = String(el.academicYearMode ? el.academicYearMode.value : "auto").trim() || "auto";
    el.currentAcademicYear.disabled = mode !== "manual";
    el.currentAcademicYear.placeholder = mode === "manual" ? "YYYY-YYYY" : "Theo thời gian hệ thống";

    const manualOptions = buildManualAcademicYearOptions();
    if (selected && !manualOptions.includes(selected)) {
      manualOptions.unshift(selected);
    }

    if (mode === "auto") {
      el.currentAcademicYear.value = "";
    } else if (selected) {
      el.currentAcademicYear.value = selected;
    }

    if (el.currentAcademicYearOptions) {
      const fragment = document.createDocumentFragment();
      manualOptions.forEach(function (year) {
        const option = document.createElement("option");
        option.value = year;
        fragment.appendChild(option);
      });
      el.currentAcademicYearOptions.replaceChildren(fragment);
    }
  }

  function renderAcademicYearHint(settings) {
    if (!el.currentAcademicYearHint) return;
    const configuredYear = normalizeAcademicYear(settings.current_academic_year || "");
    const effectiveYear = normalizeAcademicYear(settings.effective_current_academic_year || "");
    const mode = String(el.academicYearMode ? el.academicYearMode.value : "auto").trim() || "auto";
    if (mode === "manual") {
      const year = normalizeAcademicYear(el.currentAcademicYear ? el.currentAcademicYear.value : configuredYear);
      if (year) {
        el.currentAcademicYearHint.textContent = "Đang override thủ công theo năm học: " + year + ".";
      } else {
        el.currentAcademicYearHint.textContent = "Nhập năm học theo định dạng YYYY-YYYY để override thủ công.";
      }
      return;
    }
    if (effectiveYear) {
      el.currentAcademicYearHint.textContent = "Đang tự động theo thời gian hệ thống: " + effectiveYear + ".";
      return;
    }
    el.currentAcademicYearHint.textContent = "Đang tự động theo thời gian hệ thống.";
  }

  function renderSemesterButtons() {
    const selected = String(el.defaultSemester ? el.defaultSemester.value : "1");
    el.semesterButtons.forEach(function (button) {
      const active = String(button.dataset.semester || "") === selected;
      button.classList.toggle("bg-white", active);
      button.classList.toggle("dark:bg-slate-700", active);
      button.classList.toggle("shadow-sm", active);
      button.classList.toggle("font-bold", active);
      button.classList.toggle("font-medium", !active);
      button.classList.toggle("text-slate-500", !active);
    });
  }

  function renderMaintenanceGuide() {
    if (!el.maintenanceGuideStatus) return;
    const isEnabled = Boolean(el.maintenanceMode && el.maintenanceMode.checked);
    el.maintenanceGuideStatus.textContent = isEnabled ? "Đang bật bảo trì" : "Đang tắt bảo trì";
    el.maintenanceGuideStatus.classList.toggle("text-primary", !isEnabled);
    el.maintenanceGuideStatus.classList.toggle("text-amber-600", isEnabled);
    el.maintenanceGuideStatus.classList.toggle("dark:text-amber-400", isEnabled);
  }

  function closeAcademicYearModeMenu() {
    if (!academicYearModeDropdown || !academicYearModeDropdown.menu || !academicYearModeDropdown.arrow) return;
    academicYearModeDropdown.menu.classList.add("hidden");
    academicYearModeDropdown.arrow.style.transform = "rotate(0deg)";
  }

  function syncAcademicYearModeDropdownFromSelect() {
    if (!el.academicYearMode || !academicYearModeDropdown) return;
    const selectedValue = String(el.academicYearMode.value || "");
    const selectedOption = el.academicYearMode.options[el.academicYearMode.selectedIndex] || null;
    academicYearModeDropdown.label.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "Theo thời gian hệ thống";

    const fragment = document.createDocumentFragment();
    Array.from(el.academicYearMode.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;

      const button = document.createElement("button");
      button.type = "button";
      button.className = [
        "w-full text-left rounded-xl px-3 py-2.5 text-[15px] leading-5 font-semibold transition-colors",
        isSelected ? "bg-[#2f66da] text-white" : "text-[#1f4fcf] hover:bg-white/70",
      ].join(" ");
      button.textContent = optionLabel;
      button.addEventListener("click", function (event) {
        event.preventDefault();
        if (optionValue !== String(el.academicYearMode.value || "")) {
          el.academicYearMode.value = optionValue;
          el.academicYearMode.dispatchEvent(new Event("change", { bubbles: true }));
        }
        syncAcademicYearModeDropdownFromSelect();
        closeAcademicYearModeMenu();
      });
      fragment.appendChild(button);
    });
    academicYearModeDropdown.menu.replaceChildren(fragment);
  }

  function initAcademicYearModeDropdown() {
    if (!el.academicYearMode || academicYearModeDropdown) return;
    const select = el.academicYearMode;
    const parent = select.parentElement;
    if (!parent) return;

    const wrap = document.createElement("div");
    wrap.className = "relative";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "w-full h-12 flex items-center justify-between rounded-2xl border-2 border-[#bfd8ff] bg-[#f6f8fb] px-4 text-[15px] leading-5 font-semibold text-[#1f4fcf] shadow-[0_1px_2px_rgba(15,23,42,0.08)] focus:outline-none focus:ring-2 focus:ring-[#2f66da]/25";

    const label = document.createElement("span");
    label.className = "truncate";

    const arrow = document.createElement("span");
    arrow.className = "material-symbols-outlined text-[22px] text-[#1f4fcf] transition-transform";
    arrow.textContent = "expand_more";

    const menu = document.createElement("div");
    menu.className = "hidden absolute left-0 right-0 z-40 mt-3 rounded-2xl border border-[#dbeafe] bg-[#ededed] p-2 shadow-[0_12px_30px_rgba(15,23,42,0.14)]";

    trigger.appendChild(label);
    trigger.appendChild(arrow);
    wrap.appendChild(trigger);
    wrap.appendChild(menu);
    parent.insertBefore(wrap, select.nextSibling);
    select.classList.add("hidden");

    academicYearModeDropdown = {
      wrap: wrap,
      trigger: trigger,
      label: label,
      arrow: arrow,
      menu: menu,
    };

    trigger.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      const willOpen = menu.classList.contains("hidden");
      closeAcademicYearModeMenu();
      if (willOpen) {
        menu.classList.remove("hidden");
        arrow.style.transform = "rotate(180deg)";
      }
    });

    document.addEventListener("click", function (event) {
      if (!academicYearModeDropdown || !academicYearModeDropdown.wrap) return;
      if (academicYearModeDropdown.wrap.contains(event.target)) return;
      closeAcademicYearModeMenu();
    });

    syncAcademicYearModeDropdownFromSelect();
  }

  function closeSessionTimeoutMenu() {
    if (!sessionTimeoutDropdown || !sessionTimeoutDropdown.menu || !sessionTimeoutDropdown.arrow) return;
    sessionTimeoutDropdown.menu.classList.add("hidden");
    sessionTimeoutDropdown.arrow.style.transform = "rotate(0deg)";
  }

  function syncSessionTimeoutDropdownFromSelect() {
    if (!el.sessionTimeout || !sessionTimeoutDropdown) return;
    const selectedValue = String(el.sessionTimeout.value || "");
    const selectedOption = el.sessionTimeout.options[el.sessionTimeout.selectedIndex] || null;
    sessionTimeoutDropdown.label.textContent = selectedOption
      ? String(selectedOption.textContent || "").trim()
      : "3 phút";

    const fragment = document.createDocumentFragment();
    Array.from(el.sessionTimeout.options || []).forEach(function (option) {
      const optionValue = String(option.value || "");
      const optionLabel = String(option.textContent || "").trim();
      const isSelected = optionValue === selectedValue;

      const button = document.createElement("button");
      button.type = "button";
      button.className = [
        "w-full text-left rounded-xl px-3 py-2.5 text-[15px] leading-5 font-semibold transition-colors",
        isSelected
          ? "bg-[#2f66da] text-white"
          : "text-[#1f4fcf] hover:bg-white/70",
      ].join(" ");
      button.textContent = optionLabel;
      button.addEventListener("click", function (event) {
        event.preventDefault();
        if (optionValue !== String(el.sessionTimeout.value || "")) {
          el.sessionTimeout.value = optionValue;
          el.sessionTimeout.dispatchEvent(new Event("change", { bubbles: true }));
        }
        syncSessionTimeoutDropdownFromSelect();
        closeSessionTimeoutMenu();
      });
      fragment.appendChild(button);
    });
    sessionTimeoutDropdown.menu.replaceChildren(fragment);
  }

  function initSessionTimeoutDropdown() {
    if (!el.sessionTimeout || sessionTimeoutDropdown) return;
    const select = el.sessionTimeout;
    const parent = select.parentElement;
    if (!parent) return;

    const wrap = document.createElement("div");
    wrap.className = "relative";

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "w-full h-12 flex items-center justify-between rounded-2xl border-2 border-[#bfd8ff] bg-[#f6f8fb] px-4 text-[15px] leading-5 font-semibold text-[#1f4fcf] shadow-[0_1px_2px_rgba(15,23,42,0.08)] focus:outline-none focus:ring-2 focus:ring-[#2f66da]/25";

    const label = document.createElement("span");
    label.className = "truncate";

    const arrow = document.createElement("span");
    arrow.className = "material-symbols-outlined text-[22px] text-[#1f4fcf] transition-transform";
    arrow.textContent = "expand_more";

    const menu = document.createElement("div");
    menu.className = "hidden absolute left-0 right-0 z-40 mt-3 rounded-2xl border border-[#dbeafe] bg-[#ededed] p-2 shadow-[0_12px_30px_rgba(15,23,42,0.14)]";

    trigger.appendChild(label);
    trigger.appendChild(arrow);
    wrap.appendChild(trigger);
    wrap.appendChild(menu);
    parent.insertBefore(wrap, select.nextSibling);
    select.classList.add("hidden");

    sessionTimeoutDropdown = {
      wrap: wrap,
      trigger: trigger,
      label: label,
      arrow: arrow,
      menu: menu,
    };

    trigger.addEventListener("click", function (event) {
      event.preventDefault();
      event.stopPropagation();
      const willOpen = menu.classList.contains("hidden");
      closeSessionTimeoutMenu();
      if (willOpen) {
        menu.classList.remove("hidden");
        arrow.style.transform = "rotate(180deg)";
      }
    });

    document.addEventListener("click", function (event) {
      if (!sessionTimeoutDropdown || !sessionTimeoutDropdown.wrap) return;
      if (sessionTimeoutDropdown.wrap.contains(event.target)) return;
      closeSessionTimeoutMenu();
    });

    syncSessionTimeoutDropdownFromSelect();
  }

  function renderSettings(settings) {
    const data = settings || {};
    const configuredYear = normalizeAcademicYear(data.current_academic_year || "");
    const source = String(data.current_academic_year_source || "").trim();
    const isManualMode = source === "manual" && Boolean(configuredYear);
    if (el.academicYearMode) {
      el.academicYearMode.value = isManualMode ? "manual" : "auto";
    }
    syncAcademicYearModeDropdownFromSelect();
    renderAcademicYearOptions(configuredYear);
    renderAcademicYearHint(data);
    if (el.defaultSemester) {
      const semester = Number.parseInt(data.default_semester, 10);
      el.defaultSemester.value = String(semester >= 1 && semester <= 3 ? semester : 1);
    }
    renderSemesterButtons();

    if (el.registrationDeadline) {
      el.registrationDeadline.value = String(data.registration_deadline || "");
    }
    if (el.tuitionPerCredit) {
      const tuitionValue = Number.parseInt(data.tuition_per_credit, 10) || 650000;
      el.tuitionPerCredit.value = formatCurrencyWithDots(tuitionValue);
    }
    if (el.warningLv3) {
      el.warningLv3.value = String(data.warning_level_3_gpa != null ? data.warning_level_3_gpa : 1.0);
    }
    if (el.warningLv2) {
      el.warningLv2.value = String(data.warning_level_2_gpa != null ? data.warning_level_2_gpa : 1.5);
    }
    if (el.warningLv1) {
      el.warningLv1.value = String(data.warning_level_1_gpa != null ? data.warning_level_1_gpa : 2.0);
    }
    if (el.maintenanceMode) {
      el.maintenanceMode.checked = Boolean(data.maintenance_mode);
    }
    renderMaintenanceGuide();
    if (el.sessionTimeout) {
      const timeout = String(data.session_timeout_minutes != null ? data.session_timeout_minutes : 3);
      const existingOptions = Array.from(el.sessionTimeout.options || []).map(function (option) {
        return String(option.value || "");
      });
      if (!existingOptions.includes(timeout) && Number.parseInt(timeout, 10) > 0) {
        const dynamicOption = document.createElement("option");
        dynamicOption.value = timeout;
        dynamicOption.textContent = timeout + " phút";
        el.sessionTimeout.appendChild(dynamicOption);
      }
      el.sessionTimeout.value = String(timeout || "3");
      syncSessionTimeoutDropdownFromSelect();
    }

    state.snapshot = collectPayload();
  }

  function showStatus(message, type) {
    if (!el.status) return;
    syncStatusPosition();
    if (statusHideTimer) {
      window.clearTimeout(statusHideTimer);
      statusHideTimer = null;
    }
    if (statusLeaveTimer) {
      window.clearTimeout(statusLeaveTimer);
      statusLeaveTimer = null;
    }
    el.status.classList.add("hidden");
    el.status.classList.remove("show", "success", "error");
    if (el.statusMessage) {
      el.statusMessage.textContent = String(message || "");
    } else {
      el.status.textContent = String(message || "");
    }
    el.status.classList.remove("hidden");
    el.status.classList.add(type === "error" ? "error" : "success");
    window.requestAnimationFrame(function () {
      el.status.classList.add("show");
    });
    statusHideTimer = window.setTimeout(function () {
      clearStatus();
    }, 3200);
  }

  function syncStatusPosition() {
    if (!el.status) return;
    const fallbackTop = 20;
    if (!el.pageHeader) {
      el.status.style.top = String(fallbackTop) + "px";
      return;
    }
    const rect = el.pageHeader.getBoundingClientRect();
    const computedTop = Math.max(fallbackTop, Math.round(rect.bottom + 10));
    el.status.style.top = String(computedTop) + "px";
  }

  function clearStatus() {
    if (!el.status) return;
    if (statusHideTimer) {
      window.clearTimeout(statusHideTimer);
      statusHideTimer = null;
    }
    if (statusLeaveTimer) {
      window.clearTimeout(statusLeaveTimer);
      statusLeaveTimer = null;
    }
    el.status.classList.remove("show");
    statusLeaveTimer = window.setTimeout(function () {
      el.status.classList.add("hidden");
      el.status.classList.remove("success", "error");
      if (el.statusMessage) {
        el.statusMessage.textContent = "";
      } else {
        el.status.textContent = "";
      }
      statusLeaveTimer = null;
    }, 340);
  }

  function setBusy(isBusy) {
    state.busy = Boolean(isBusy);
    if (el.saveBtn) {
      el.saveBtn.disabled = state.busy;
      el.saveBtn.classList.toggle("opacity-70", state.busy);
      el.saveBtn.classList.toggle("cursor-not-allowed", state.busy);
    }
  }

  function collectPayload() {
    const snapshot = state.snapshot || {};
    const snapshotMode =
      String(snapshot.current_academic_year_source || "").trim() === "manual" && Boolean(snapshot.current_academic_year)
        ? "manual"
        : "auto";
    const academicYearMode = String(el.academicYearMode ? el.academicYearMode.value : snapshotMode).trim() || "auto";
    const configuredYear = normalizeAcademicYear(
      el.currentAcademicYear ? el.currentAcademicYear.value : snapshot.current_academic_year || ""
    );
    const defaultSemester = Number.parseInt(
      el.defaultSemester ? el.defaultSemester.value : snapshot.default_semester || 1,
      10
    ) || 1;
    return {
      academic_year_mode: academicYearMode,
      current_academic_year: academicYearMode === "manual" ? configuredYear : "",
      default_semester: defaultSemester,
      registration_deadline: String(el.registrationDeadline ? el.registrationDeadline.value : "").trim(),
      tuition_per_credit: parseCurrencyNumber(el.tuitionPerCredit ? el.tuitionPerCredit.value : "650000"),
      warning_level_3_gpa: Number.parseFloat(el.warningLv3 ? el.warningLv3.value : "1.0") || 1.0,
      warning_level_2_gpa: Number.parseFloat(el.warningLv2 ? el.warningLv2.value : "1.5") || 1.5,
      warning_level_1_gpa: Number.parseFloat(el.warningLv1 ? el.warningLv1.value : "2.0") || 2.0,
      maintenance_mode: Boolean(el.maintenanceMode ? el.maintenanceMode.checked : false),
      session_timeout_minutes: Number.parseInt(el.sessionTimeout ? el.sessionTimeout.value : "3", 10) || 3,
    };
  }

  function validatePayload(payload) {
    if (String(payload.academic_year_mode || "auto") === "manual" && !payload.current_academic_year) {
      return "Vui lòng nhập năm học khi dùng chế độ thủ công.";
    }
    if (payload.current_academic_year) {
      if (!payload.current_academic_year.match(/^(\d{4})-(\d{4})$/)) {
        return "Niên khóa phải theo định dạng YYYY-YYYY.";
      }
      const years = payload.current_academic_year.split("-");
      if (Number.parseInt(years[1], 10) !== Number.parseInt(years[0], 10) + 1) {
        return "Niên khóa phải gồm 2 năm liên tiếp.";
      }
    }
    if (![1, 2, 3].includes(payload.default_semester)) {
      return "Học kỳ mặc định phải là 1, 2 hoặc 3.";
    }
    if (Number(payload.tuition_per_credit || 0) <= 0) {
      return "Đơn giá 1 tín chỉ phải lớn hơn 0.";
    }
    if (
      Number(payload.warning_level_3_gpa) > Number(payload.warning_level_2_gpa) ||
      Number(payload.warning_level_2_gpa) > Number(payload.warning_level_1_gpa)
    ) {
      return "Ngưỡng cảnh báo phải theo thứ tự Mức 3 <= Mức 2 <= Mức 1.";
    }
    return "";
  }

  async function fetchLatestSettings() {
    if (!settingsApi) return;
    try {
      const response = await fetch(settingsApi, {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = await readJsonSafe(response);
      if (!response.ok) return;
      if (data && data.settings) {
        renderSettings(data.settings);
      }
    } catch (_error) {}
  }

  async function saveSettings() {
    if (!settingsApi || state.busy) return;
    const payload = collectPayload();
    const validationError = validatePayload(payload);
    if (validationError) {
      showStatus(validationError, "error");
      return;
    }

    setBusy(true);
    clearStatus();
    try {
      const response = await fetch(settingsApi, {
        method: "PUT",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      const data = await readJsonSafe(response);
      if (!response.ok) {
        throw new Error(data.error || "Không thể lưu cấu hình.");
      }
      renderSettings(data.settings || payload);
      showStatus(data.message || "Đã lưu cấu hình hệ thống.", "success");
    } catch (error) {
      showStatus(error.message || "Không thể lưu cấu hình.", "error");
    } finally {
      setBusy(false);
    }
  }

  function resetSecurityDefaults() {
    if (el.sessionTimeout) el.sessionTimeout.value = "3";
    syncSessionTimeoutDropdownFromSelect();
    if (el.maintenanceMode) el.maintenanceMode.checked = false;
    renderMaintenanceGuide();
    clearStatus();
  }

  const initial = parseInitialPayload();
  if (initial) {
    renderSettings(initial);
  }

  initSessionTimeoutDropdown();
  initAcademicYearModeDropdown();

  el.semesterButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      if (el.defaultSemester) {
        el.defaultSemester.value = String(button.dataset.semester || "1");
      }
      renderSemesterButtons();
      clearStatus();
    });
  });

  [
    el.academicYearMode,
    el.currentAcademicYear,
    el.registrationDeadline,
    el.tuitionPerCredit,
    el.warningLv3,
    el.warningLv2,
    el.warningLv1,
    el.maintenanceMode,
    el.sessionTimeout,
  ].forEach(function (node) {
    if (!node) return;
    node.addEventListener("change", clearStatus);
    node.addEventListener("input", clearStatus);
  });

  if (el.maintenanceMode) {
    el.maintenanceMode.addEventListener("change", renderMaintenanceGuide);
  }

  if (el.academicYearMode) {
    el.academicYearMode.addEventListener("change", function () {
      const selectedYear = normalizeAcademicYear(el.currentAcademicYear ? el.currentAcademicYear.value : "");
      syncAcademicYearModeDropdownFromSelect();
      renderAcademicYearOptions(selectedYear);
      renderAcademicYearHint(state.snapshot || {});
      clearStatus();
    });
  }

  if (el.tuitionPerCredit) {
    el.tuitionPerCredit.addEventListener("input", function () {
      const parsed = parseCurrencyNumber(el.tuitionPerCredit.value);
      el.tuitionPerCredit.value = parsed > 0 ? formatCurrencyWithDots(parsed) : "";
      clearStatus();
    });
    el.tuitionPerCredit.addEventListener("blur", function () {
      const parsed = parseCurrencyNumber(el.tuitionPerCredit.value);
      el.tuitionPerCredit.value = parsed > 0 ? formatCurrencyWithDots(parsed) : "";
    });
  }

  if (el.saveBtn) {
    el.saveBtn.addEventListener("click", function (event) {
      event.preventDefault();
      saveSettings();
    });
  }

  if (el.cancelBtn) {
    el.cancelBtn.addEventListener("click", function (event) {
      event.preventDefault();
      if (state.snapshot) {
        renderSettings(state.snapshot);
      }
      showStatus("Đã hủy bỏ cấu hình hệ thống.", "error");
    });
  }

  if (el.resetSecurityBtn) {
    el.resetSecurityBtn.addEventListener("click", function (event) {
      event.preventDefault();
      resetSecurityDefaults();
    });
  }

  if (el.statusClose) {
    el.statusClose.addEventListener("click", function (event) {
      event.preventDefault();
      clearStatus();
    });
  }

  window.addEventListener("resize", syncStatusPosition);
  syncStatusPosition();

  renderMaintenanceGuide();
  fetchLatestSettings();
});
