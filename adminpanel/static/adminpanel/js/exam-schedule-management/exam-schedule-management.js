(function () {
  const root = document.getElementById("examScheduleRoot");
  if (!root) return;

  const body = document.body;
  const dashboardApi = body.getAttribute("data-exam-dashboard-api") || "";
  const saveApi = body.getAttribute("data-exam-save-api") || "";
  const publishApi = body.getAttribute("data-exam-publish-api") || "";
  const deleteApi = body.getAttribute("data-exam-delete-api") || "";

  const totalStudentsEl = document.getElementById("examTotalStudents");
  const totalSubjectsEl = document.getElementById("examTotalSubjects");
  const arrangedCountEl = document.getElementById("examArrangedCount");
  const shiftCountEl = document.getElementById("examShiftCount");
  const recordsCountEl = document.getElementById("examRecordsCount");
  const completedFilterNoteEl = document.getElementById("examCompletedFilterNote");
  const semesterTextEl = document.getElementById("examSemesterText");

  const classSelect = document.getElementById("examClassNameInput");
  const subjectSelect = document.getElementById("examSubjectInput");
  const shiftInput = document.getElementById("examShiftInput");
  const shiftSuggestions = document.getElementById("examShiftSuggestions");
  const roomInput = document.getElementById("examRoomInput");
  const dateInput = document.getElementById("examDateInput");
  const tableBody = document.getElementById("examScheduleTableBody");
  const form = document.getElementById("examScheduleForm");
  const publishBtn = document.getElementById("examPublishButton");
  const resetBtn = document.getElementById("examResetButton");
  const saveBtn = form ? form.querySelector('button[type="submit"]') : null;
  const examTypeButtons = Array.from(document.querySelectorAll(".exam-type-btn"));
  const customDropdownInstances = [];

  let selectedExamType = "essay";
  let isLoading = false;
  const SHIFT_EXAMPLE_TEXT = "";
  const FORM_STATE_KEY = "examSchedule:formState";
  let hasHydratedFormState = false;
  let isHydratingFormState = false;
  const fieldErrorMap = new Map();

  function saveFormState(state) {
    try {
      window.sessionStorage.setItem(FORM_STATE_KEY, JSON.stringify(state || {}));
    } catch (_error) {}
  }

  function loadFormState() {
    try {
      const raw = window.sessionStorage.getItem(FORM_STATE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return null;
      return parsed;
    } catch (_error) {
      return null;
    }
  }

  function saveCurrentFormState() {
    saveFormState({
      class_name: classSelect ? String(classSelect.value || "").trim().toUpperCase() : "",
      subject_id: subjectSelect ? String(subjectSelect.value || "").trim() : "",
      exam_room: roomInput ? String(roomInput.value || "").trim() : "",
      exam_date: dateInput ? String(dateInput.value || "").trim() : "",
      exam_shift: shiftInput ? String(shiftInput.value || "").trim() : "",
      exam_type: selectedExamType,
    });
  }

  function ensureFieldErrorEl(fieldEl) {
    if (!fieldEl) return null;
    if (fieldErrorMap.has(fieldEl)) return fieldErrorMap.get(fieldEl);
    const errorEl = document.createElement("p");
    errorEl.className = "mt-1 text-xs text-red-600 hidden";
    errorEl.textContent = "";
    let container = fieldEl.parentElement;
    if (
      container &&
      container.classList &&
      container.classList.contains("exam-form-dropdown") &&
      container.parentElement
    ) {
      // Không chèn lỗi vào trong dropdown để tránh làm lệch vị trí mũi tên canh giữa.
      container = container.parentElement;
    }
    if (container) container.appendChild(errorEl);
    fieldErrorMap.set(fieldEl, errorEl);
    return errorEl;
  }

  function setFieldError(fieldEl, message) {
    if (!fieldEl) return;
    const errorEl = ensureFieldErrorEl(fieldEl);
    fieldEl.classList.add("border-red-500", "ring-1", "ring-red-200");
    if (errorEl) {
      errorEl.textContent = String(message || "").trim();
      errorEl.classList.remove("hidden");
    }
  }

  function clearFieldError(fieldEl) {
    if (!fieldEl) return;
    const errorEl = ensureFieldErrorEl(fieldEl);
    fieldEl.classList.remove("border-red-500", "ring-1", "ring-red-200");
    if (errorEl) {
      errorEl.textContent = "";
      errorEl.classList.add("hidden");
    }
  }

  function clearAllFieldErrors() {
    [classSelect, subjectSelect, roomInput, dateInput, shiftInput].forEach(function (fieldEl) {
      clearFieldError(fieldEl);
    });
  }

  function validateSchedulePayload(payload) {
    let valid = true;
    clearAllFieldErrors();
    if (!String(payload.class_name || "").trim()) {
      setFieldError(classSelect, "Vui lòng chọn khóa/lớp sinh viên.");
      valid = false;
    }
    if (!String(payload.subject_id || "").trim()) {
      setFieldError(subjectSelect, "Vui lòng chọn học phần cần lập lịch.");
      valid = false;
    }
    if (!String(payload.exam_room || "").trim()) {
      setFieldError(roomInput, "Vui lòng nhập phòng thi.");
      valid = false;
    }
    if (!String(payload.exam_date || "").trim()) {
      setFieldError(dateInput, "Vui lòng chọn ngày thi dự kiến.");
      valid = false;
    }
    if (!String(payload.exam_shift || "").trim()) {
      setFieldError(shiftInput, "Vui lòng nhập ca thi.");
      valid = false;
    }
    return valid;
  }

  function getCsrfToken() {
    const input = form ? form.querySelector("input[name='csrfmiddlewaretoken']") : null;
    return input ? input.value : "";
  }

  function setLoading(loading) {
    isLoading = loading;
    root.setAttribute("data-exam-loading", loading ? "true" : "false");
    // Giữ ổn định UI: không disable input/select (đặc biệt input date) để tránh nháy icon calendar trên Chrome.
    if (saveBtn) saveBtn.disabled = loading;
    if (publishBtn) publishBtn.disabled = loading;
    if (resetBtn) resetBtn.disabled = loading;
    document.querySelectorAll(".exam-delete-btn").forEach(function (btn) {
      btn.disabled = loading;
    });
  }

  function showToast(message, isError) {
    const id = "examScheduleToast";
    let toast = document.getElementById(id);
    if (!toast) {
      toast = document.createElement("div");
      toast.id = id;
      toast.className =
        "fixed top-20 right-4 sm:right-6 z-50 pointer-events-auto max-w-[min(92vw,28rem)] rounded-lg px-4 py-3 text-sm font-semibold shadow-lg overflow-hidden transition-[opacity,transform,max-height,margin,padding] duration-300 ease-out";
      const content = document.createElement("div");
      content.className = "flex items-start justify-between gap-3";

      const messageEl = document.createElement("span");
      messageEl.id = "examScheduleToastMessage";
      messageEl.className = "break-words";

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "inline-flex items-center justify-center rounded-md";
      closeBtn.title = "Đóng thông báo";
      closeBtn.innerHTML = '<span class="material-symbols-outlined text-[18px]">close</span>';

      content.appendChild(messageEl);
      content.appendChild(closeBtn);
      toast.appendChild(content);
      document.body.appendChild(toast);

      closeBtn.addEventListener("click", function () {
        window.clearTimeout(toast._timer);
        toast.style.opacity = "0";
        toast.style.transform = "translateY(-8px)";
        toast.style.maxHeight = "0px";
        toast.style.marginTop = "0px";
        toast.style.paddingTop = "0px";
        toast.style.paddingBottom = "0px";
        window.setTimeout(function () {
          if (toast && toast.parentNode) {
            toast.parentNode.removeChild(toast);
          }
        }, 320);
      });
    }
    toast.className =
      "fixed top-20 right-4 sm:right-6 z-50 pointer-events-auto max-w-[min(92vw,28rem)] rounded-lg px-4 py-3 text-sm font-semibold shadow-lg overflow-hidden transition-[opacity,transform,max-height,margin,padding] duration-300 ease-out " +
      (isError ? "bg-red-600 text-white" : "bg-emerald-600 text-white");
    const closeBtn = toast.querySelector("button");
    if (closeBtn) {
      closeBtn.className =
        "inline-flex items-center justify-center rounded-md " +
        (isError ? "text-red-100 hover:text-white" : "text-emerald-100 hover:text-white");
    }
    const messageEl = toast.querySelector("#examScheduleToastMessage");
    if (messageEl) {
      messageEl.textContent = String(message || "");
    }
    toast.style.opacity = "1";
    toast.style.transform = "translateY(0)";
    toast.style.maxHeight = "160px";
    toast.style.marginTop = "0px";
    window.clearTimeout(toast._timer);
    toast._timer = window.setTimeout(function () {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(-8px)";
      toast.style.maxHeight = "0px";
      toast.style.marginTop = "0px";
      toast.style.paddingTop = "0px";
      toast.style.paddingBottom = "0px";
      window.setTimeout(function () {
        if (toast && toast.parentNode) {
          toast.parentNode.removeChild(toast);
        }
      }, 320);
    }, 2800);
  }

  function setExamType(typeValue) {
    selectedExamType = typeValue === "multiple_choice" ? "multiple_choice" : "essay";
    examTypeButtons.forEach(function (btn) {
      const isActive = btn.getAttribute("data-exam-type") === selectedExamType;
      btn.classList.toggle("border-primary", isActive);
      btn.classList.toggle("text-primary", isActive);
      btn.classList.toggle("border-slate-200", !isActive);
      btn.classList.toggle("text-slate-900", !isActive);
    });
  }

  function fillSelect(selectEl, rows, labelFn, valueFn, emptyText, options) {
    if (!selectEl) return;
    const config = options || {};
    const currentValue = selectEl.value;
    selectEl.innerHTML = "";
    if (config.placeholderText) {
      const placeholderOpt = document.createElement("option");
      placeholderOpt.value = "";
      placeholderOpt.textContent = String(config.placeholderText);
      selectEl.appendChild(placeholderOpt);
    }
    if (!rows || !rows.length) {
      if (!config.placeholderText) {
        const opt = document.createElement("option");
        opt.value = "";
        opt.textContent = emptyText || "Không có dữ liệu";
        selectEl.appendChild(opt);
      }
      syncCustomDropdown(selectEl);
      return;
    }
    rows.forEach(function (row) {
      const opt = document.createElement("option");
      opt.value = String(valueFn(row));
      opt.textContent = String(labelFn(row));
      selectEl.appendChild(opt);
    });
    if (currentValue) {
      selectEl.value = currentValue;
    }
    if (!selectEl.value && rows.length && !config.keepEmptyWhenNoMatch) {
      selectEl.value = String(valueFn(rows[0]));
    }
    syncCustomDropdown(selectEl);
  }

  function createCustomDropdown(config) {
    const dropdownEl = config && config.dropdownEl;
    const triggerEl = config && config.triggerEl;
    const labelEl = config && config.labelEl;
    const menuEl = config && config.menuEl;
    const selectEl = config && config.selectEl;
    if (!dropdownEl || !triggerEl || !labelEl || !menuEl || !selectEl) return null;

    function close() {
      dropdownEl.classList.remove("is-open");
      menuEl.classList.add("hidden");
      triggerEl.setAttribute("aria-expanded", "false");
    }

    function open() {
      dropdownEl.classList.add("is-open");
      menuEl.classList.remove("hidden");
      triggerEl.setAttribute("aria-expanded", "true");
    }

    function render() {
      const isSubjectDropdown = String(selectEl.id || "") === "examSubjectInput";
      const emptyLabel = isSubjectDropdown ? "Không có học phần cần lập lịch" : "Không có dữ liệu";
      const options = Array.from(selectEl.options || []);
      const selectedValue = String(selectEl.value || "");
      const selectedOption = options.find(function (option) {
        return String(option.value || "") === selectedValue;
      });
      labelEl.textContent = selectedOption
        ? String(selectedOption.textContent || "").trim()
        : (options[0] ? String(options[0].textContent || "").trim() : emptyLabel);

      menuEl.innerHTML = "";
      if (!options.length) {
        const emptyEl = document.createElement("div");
        emptyEl.className = "exam-form-dropdown-empty";
        emptyEl.textContent = emptyLabel;
        menuEl.appendChild(emptyEl);
        return;
      }
      options.forEach(function (option) {
        const value = String(option.value || "");
        const text = String(option.textContent || "").trim();
        const button = document.createElement("button");
        button.type = "button";
        button.className = "exam-form-dropdown-option" + (value === selectedValue ? " is-active" : "");
        button.setAttribute("role", "option");
        button.setAttribute("aria-selected", value === selectedValue ? "true" : "false");
        button.textContent = text;
        button.addEventListener("click", function () {
          if (String(selectEl.value || "") !== value) {
            selectEl.value = value;
            selectEl.dispatchEvent(new Event("change", { bubbles: true }));
          }
          render();
          close();
        });
        menuEl.appendChild(button);
      });
    }

    triggerEl.addEventListener("click", function () {
      if (menuEl.classList.contains("hidden")) {
        customDropdownInstances.forEach(function (instance) {
          if (instance !== api) instance.close();
        });
        open();
      } else {
        close();
      }
    });
    selectEl.addEventListener("change", render);

    const api = { selectEl: selectEl, render: render, close: close, open: open, dropdownEl: dropdownEl };
    render();
    return api;
  }

  function syncCustomDropdown(selectEl) {
    customDropdownInstances.forEach(function (instance) {
      if (instance && instance.selectEl === selectEl) instance.render();
    });
  }

  function formatDate(isoText) {
    if (!isoText) return "--";
    const parts = String(isoText).split("-");
    if (parts.length !== 3) return isoText;
    return parts[2] + "/" + parts[1] + "/" + parts[0];
  }

  async function parseApiResponseSafely(response) {
    const contentType = String(response.headers.get("content-type") || "").toLowerCase();
    const rawText = await response.text();
    if (!rawText) return {};

    const trimmed = rawText.trim();
    const shouldParseJson = contentType.indexOf("application/json") >= 0 || trimmed.startsWith("{") || trimmed.startsWith("[");
    if (shouldParseJson) {
      try {
        return JSON.parse(trimmed);
      } catch (_error) {
        if (!response.ok) {
          throw new Error("Máy chủ trả về dữ liệu lỗi không hợp lệ.");
        }
        throw new Error("Dữ liệu phản hồi không hợp lệ.");
      }
    }

    if (!response.ok) {
      throw new Error(trimmed.replace(/\s+/g, " ") || "Không thể xử lý yêu cầu lúc này.");
    }
    return {};
  }

  function renderTable(rows) {
    if (!tableBody) return;
    tableBody.innerHTML = "";
    const safeRows = Array.isArray(rows) ? rows : [];
    if (!safeRows.length) {
      const tr = document.createElement("tr");
      tr.innerHTML = '<td colspan="8" class="px-4 py-6 text-sm text-slate-500 text-center">Chưa có lịch thi được cấu hình.</td>';
      tableBody.appendChild(tr);
      return;
    }
    safeRows.forEach(function (row) {
      const tr = document.createElement("tr");
      tr.className = "border-t border-slate-100";
      tr.innerHTML =
        '<td class="px-4 py-3 text-sm font-semibold">' + (row.class_name || "--") + "</td>" +
        '<td class="px-4 py-3 text-sm">' + (row.subject_code || "--") + " - " + (row.subject_name || "--") + "</td>" +
        '<td class="px-4 py-3 text-sm">' + formatDate(row.exam_date) + "</td>" +
        '<td class="px-4 py-3 text-sm">' + (row.exam_shift || "--") + "</td>" +
        '<td class="px-4 py-3 text-sm">' + (row.exam_room || "--") + "</td>" +
        '<td class="px-4 py-3 text-sm">' + (row.exam_type_label || "--") + "</td>" +
        '<td class="px-4 py-3 text-sm">' +
        (row.is_published
          ? '<span class="inline-flex px-2 py-1 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-700">Đã công bố</span>'
          : '<span class="inline-flex px-2 py-1 rounded-full text-xs font-semibold bg-amber-100 text-amber-700">Nháp</span>') +
        "</td>" +
        '<td class="px-4 py-3 text-sm text-center">' +
        '<button type="button" class="exam-delete-btn inline-flex h-8 w-8 items-center justify-center rounded-md border border-red-200 text-red-600 hover:bg-red-50 transition-colors" data-row-id="' + String(row.id || "") + '" title="Xóa lịch thi">' +
        '<span class="material-symbols-outlined text-[18px]">delete</span>' +
        "</button>" +
        "</td>";
      tableBody.appendChild(tr);
    });
  }

  function renderRecordsCount(rows) {
    if (!recordsCountEl) return;
    const safeRows = Array.isArray(rows) ? rows : [];
    const total = safeRows.length;
    const published = safeRows.filter(function (row) { return Boolean(row && row.is_published); }).length;
    const draft = Math.max(total - published, 0);

    recordsCountEl.classList.remove(
      "text-slate-500", "text-amber-700", "text-emerald-700", "text-blue-600",
      "bg-slate-100", "bg-amber-100", "bg-emerald-100", "bg-blue-100",
      "px-2.5", "py-1", "rounded-full"
    );
    recordsCountEl.classList.add("px-2.5", "py-1", "rounded-full");
    if (total <= 0) {
      recordsCountEl.classList.add("text-slate-500", "bg-slate-100");
      recordsCountEl.textContent = "0 bản ghi";
      return;
    }
    if (published === total) {
      recordsCountEl.classList.add("text-emerald-700", "bg-emerald-100");
      recordsCountEl.textContent = String(total) + " bản đã công bố";
      return;
    }
    if (draft === total) {
      recordsCountEl.classList.add("text-amber-700", "bg-amber-100");
      recordsCountEl.textContent = String(total) + " bản nháp";
      return;
    }
    recordsCountEl.classList.add("text-blue-600", "bg-blue-100");
    recordsCountEl.textContent = String(total) + " bản ghi: " + String(draft) + " nháp, " + String(published) + " đã công bố";
  }

  async function deleteScheduleRow(rowId) {
    if (!deleteApi || isLoading) return;
    const id = Number(rowId || 0);
    if (!Number.isFinite(id) || id <= 0) {
      showToast("Bản ghi lịch thi không hợp lệ.", true);
      return;
    }
    const confirmed = window.confirm("Bạn có chắc muốn xóa lịch thi này không?");
    if (!confirmed) return;

    setLoading(true);
    try {
      const res = await fetch(deleteApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify({ id: id }),
      });
      const data = await parseApiResponseSafely(res);
      if (!res.ok) throw new Error(data.error || "Xóa lịch thi thất bại.");
      showToast(data.message || "Đã xóa lịch thi.", false);
      await loadDashboard(true);
    } catch (error) {
      showToast(error.message || "Xóa lịch thi thất bại.", true);
    } finally {
      setLoading(false);
    }
  }

  async function loadDashboard(forceReload, options) {
    if (!dashboardApi || (isLoading && !forceReload)) return;
    setLoading(true);
    try {
      const url = new URL(dashboardApi, window.location.origin);
      const selectedClass = classSelect ? String(classSelect.value || "").trim() : "";
      if (selectedClass) {
        url.searchParams.set("class_name", selectedClass);
      }
      const res = await fetch(url.toString(), { headers: { Accept: "application/json" } });
      const data = await parseApiResponseSafely(res);
      if (!res.ok) throw new Error(data.error || "Không thể tải dữ liệu.");

      const summary = data.summary || {};
      if (totalStudentsEl) totalStudentsEl.textContent = String(summary.total_students || 0);
      if (totalSubjectsEl) totalSubjectsEl.textContent = String(summary.total_subject_count || 0);
      if (arrangedCountEl) arrangedCountEl.textContent = String(summary.arranged_count || 0);
      if (shiftCountEl) shiftCountEl.textContent = String(summary.shift_count || 0);
      renderRecordsCount(data.rows || []);
      if (completedFilterNoteEl) {
        const hiddenCompletedCount = Number(data.hidden_completed_count || 0);
        completedFilterNoteEl.classList.toggle("hidden", !(Number.isFinite(hiddenCompletedCount) && hiddenCompletedCount > 0));
      }

      fillSelect(classSelect, data.class_options || [], function (v) { return v; }, function (v) { return v; }, "Chưa có lớp");
      const classOptionsReady = Array.isArray(data.class_options) ? data.class_options : [];
      const resolvedClass = classSelect ? String(classSelect.value || "").trim() : "";
      const didClassResync = Boolean(options && options.classResynced);
      if (!didClassResync && !selectedClass && resolvedClass && classOptionsReady.length > 0) {
        await loadDashboard(true, { classResynced: true });
        return;
      }
      fillSelect(
        subjectSelect,
        data.subject_options || [],
        function (v) { return (v.subject_code || "--") + " - " + (v.subject_name || "--"); },
        function (v) { return v.id; },
        "Không còn học phần cần lập lịch thi.",
        {
          placeholderText: "Chọn học phần cần lập lịch",
          keepEmptyWhenNoMatch: true
        }
      );
      if (!hasHydratedFormState && !isHydratingFormState) {
        const savedFormState = loadFormState();
        if (savedFormState) {
          const savedClass = String(savedFormState.class_name || "").trim().toUpperCase();
          if (savedClass && classSelect) {
            const hasClassOption = Array.from(classSelect.options || []).some(function (opt) { return String(opt.value || "") === savedClass; });
            if (hasClassOption && classSelect.value !== savedClass) {
              classSelect.value = savedClass;
              isHydratingFormState = true;
              try {
                await loadDashboard(true);
              } finally {
                isHydratingFormState = false;
              }
              return;
            }
          }
          if (subjectSelect) {
            const savedSubject = String(savedFormState.subject_id || "").trim();
            if (savedSubject) {
              const hasSubjectOption = Array.from(subjectSelect.options || []).some(function (opt) { return String(opt.value || "") === savedSubject; });
              if (hasSubjectOption) subjectSelect.value = savedSubject;
            }
          }
          if (roomInput) roomInput.value = String(savedFormState.exam_room || "");
          if (dateInput) dateInput.value = String(savedFormState.exam_date || "");
          if (shiftInput) shiftInput.value = String(savedFormState.exam_shift || "");
          setExamType(String(savedFormState.exam_type || "essay"));
        }
        hasHydratedFormState = true;
      }
      if (shiftSuggestions) {
        const currentShiftValue = shiftInput ? shiftInput.value : "";
        shiftSuggestions.innerHTML = "";
        (data.shift_options || []).forEach(function (shiftLabel) {
          const opt = document.createElement("option");
          opt.value = String(shiftLabel || "");
          shiftSuggestions.appendChild(opt);
        });
        if (shiftInput && (!currentShiftValue || currentShiftValue === SHIFT_EXAMPLE_TEXT)) {
          shiftInput.value = "";
        }
      }
      renderTable(data.rows || []);
      if (semesterTextEl) semesterTextEl.textContent = "--";
      saveCurrentFormState();
    } catch (error) {
      showToast(error.message || "Tải dữ liệu thất bại.", true);
    } finally {
      setLoading(false);
    }
  }

  async function saveSchedule(event) {
    event.preventDefault();
    if (!saveApi || isLoading) return;

    const payload = {
      class_name: classSelect ? classSelect.value : "",
      subject_id: subjectSelect ? subjectSelect.value : "",
      exam_room: roomInput ? roomInput.value : "",
      exam_date: dateInput ? dateInput.value : "",
      exam_shift: shiftInput ? shiftInput.value : "",
      exam_type: selectedExamType,
    };
    if (!validateSchedulePayload(payload)) {
      showToast("Vui lòng điền đầy đủ thông tin bắt buộc.", true);
      return;
    }

    setLoading(true);
    try {
      const res = await fetch(saveApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await parseApiResponseSafely(res);
      if (!res.ok) {
        const serverError = String(data.error || "").trim();
        if (serverError === "Vui lòng chọn khóa/lớp sinh viên.") setFieldError(classSelect, serverError);
        if (serverError === "Học phần không hợp lệ.") setFieldError(subjectSelect, serverError);
        if (serverError === "Vui lòng nhập phòng thi.") setFieldError(roomInput, serverError);
        if (serverError === "Vui lòng chọn ngày thi dự kiến.") setFieldError(dateInput, serverError);
        if (serverError === "Vui lòng chọn ca thi.") setFieldError(shiftInput, serverError);
        throw new Error(serverError || "Lưu dữ liệu thất bại.");
      }
      clearAllFieldErrors();
      showToast(data.message || "Lưu cấu hình lịch thi thành công.", false);
      saveCurrentFormState();
      await loadDashboard(true);
    } catch (error) {
      showToast(error.message || "Lưu dữ liệu thất bại.", true);
    } finally {
      setLoading(false);
    }
  }

  async function publishSchedule() {
    if (!publishApi || isLoading) return;
    setLoading(true);
    try {
      const payload = { class_name: classSelect ? classSelect.value : "" };
      const res = await fetch(publishApi, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await parseApiResponseSafely(res);
      if (!res.ok) throw new Error(data.error || "Công bố thất bại.");
      showToast(data.message || "Công bố lịch thi thành công.", false);
      await loadDashboard(true);
    } catch (error) {
      showToast(error.message || "Công bố thất bại.", true);
    } finally {
      setLoading(false);
    }
  }

  function resetForm() {
    if (roomInput) roomInput.value = "";
    if (dateInput) dateInput.value = "";
    if (shiftInput) shiftInput.value = "";
    setExamType("essay");
    saveCurrentFormState();
  }

  async function reloadSubjectOptionsByClass() {
    if (!dashboardApi) return;
    fillSelect(
      subjectSelect,
      [],
      function (v) { return (v.subject_code || "--") + " - " + (v.subject_name || "--"); },
      function (v) { return v.id; },
      "Không còn học phần cần lập lịch thi.",
      {
        placeholderText: "Chọn học phần cần lập lịch",
        keepEmptyWhenNoMatch: true
      }
    );
    try {
      const url = new URL(dashboardApi, window.location.origin);
      const selectedClass = classSelect ? String(classSelect.value || "").trim() : "";
      if (selectedClass) {
        url.searchParams.set("class_name", selectedClass);
      }
      const res = await fetch(url.toString(), { headers: { Accept: "application/json" } });
      const data = await parseApiResponseSafely(res);
      if (!res.ok) throw new Error(data.error || "Không thể tải danh sách học phần.");
      fillSelect(
        subjectSelect,
        data.subject_options || [],
        function (v) { return (v.subject_code || "--") + " - " + (v.subject_name || "--"); },
        function (v) { return v.id; },
        "Không còn học phần cần lập lịch thi.",
        {
          placeholderText: "Chọn học phần cần lập lịch",
          keepEmptyWhenNoMatch: true
        }
      );
    } catch (error) {
      fillSelect(
        subjectSelect,
        [],
        function (v) { return (v.subject_code || "--") + " - " + (v.subject_name || "--"); },
        function (v) { return v.id; },
        "Không còn học phần cần lập lịch thi.",
        {
          placeholderText: "Chọn học phần cần lập lịch",
          keepEmptyWhenNoMatch: true
        }
      );
      showToast(error.message || "Không thể tải danh sách học phần.", true);
    }
  }


  examTypeButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      setExamType(btn.getAttribute("data-exam-type") || "essay");
      saveCurrentFormState();
    });
  });

  if (form) form.addEventListener("submit", saveSchedule);
  if (publishBtn) publishBtn.addEventListener("click", publishSchedule);
  if (resetBtn) resetBtn.addEventListener("click", resetForm);
  if (classSelect) {
    classSelect.addEventListener("change", function () {
      clearFieldError(classSelect);
    });
    classSelect.addEventListener("change", async function () {
      if (subjectSelect) {
        subjectSelect.value = "";
      }
      saveCurrentFormState();
      await loadDashboard(true);
    });
  }
  if (subjectSelect) {
    subjectSelect.addEventListener("change", function () {
      clearFieldError(subjectSelect);
      saveCurrentFormState();
      loadDashboard();
    });
  }
  if (roomInput) {
    roomInput.addEventListener("input", function () {
      clearFieldError(roomInput);
      saveCurrentFormState();
    });
  }
  if (dateInput) {
    dateInput.addEventListener("change", function () {
      clearFieldError(dateInput);
      saveCurrentFormState();
    });
  }
  if (shiftInput) {
    shiftInput.addEventListener("input", function () {
      clearFieldError(shiftInput);
      saveCurrentFormState();
    });
  }
  if (tableBody) {
    tableBody.addEventListener("click", function (event) {
      const button = event.target.closest(".exam-delete-btn");
      if (!button) return;
      deleteScheduleRow(button.getAttribute("data-row-id"));
    });
  }

  const classDropdownInstance = createCustomDropdown({
    dropdownEl: document.getElementById("examClassDropdown"),
    triggerEl: document.getElementById("examClassDropdownTrigger"),
    labelEl: document.getElementById("examClassDropdownLabel"),
    menuEl: document.getElementById("examClassDropdownMenu"),
    selectEl: classSelect,
  });
  if (classDropdownInstance) customDropdownInstances.push(classDropdownInstance);

  const subjectDropdownInstance = createCustomDropdown({
    dropdownEl: document.getElementById("examSubjectDropdown"),
    triggerEl: document.getElementById("examSubjectDropdownTrigger"),
    labelEl: document.getElementById("examSubjectDropdownLabel"),
    menuEl: document.getElementById("examSubjectDropdownMenu"),
    selectEl: subjectSelect,
  });
  if (subjectDropdownInstance) customDropdownInstances.push(subjectDropdownInstance);

  document.addEventListener("click", function (event) {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const clickedInside = customDropdownInstances.some(function (instance) {
      return instance && instance.dropdownEl && instance.dropdownEl.contains(target);
    });
    if (clickedInside) return;
    customDropdownInstances.forEach(function (instance) {
      if (instance) instance.close();
    });
  });

  setExamType("essay");
  loadDashboard();
})();


