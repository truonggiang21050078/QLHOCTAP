document.addEventListener("DOMContentLoaded", function () {


  const body = document.body;
  const endpoint = body.dataset.scheduleDashboardApi || "";
  const saveSessionEndpoint = body.dataset.scheduleSessionSaveApi || "";
  const historyEndpoint = body.dataset.scheduleSessionHistoryApi || "";
  const publicationEndpoint = body.dataset.schedulePublicationApi || "";
  const FILTER_STORAGE_KEY = "schedule-management.filters:" + String(window.location.pathname || "");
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
  const VALID_ROOM_CODES = [
    "AI.1", "AI.2", "AI.3", "AI.4", "AI.5",
    "AII.1", "AII.2", "AII.3", "AII.4", "AII.5",
    "AIII.1", "AIII.2", "AIII.3", "AIII.4", "AIII.5",
    "BI.1", "BI.2", "BI.3", "BI.4", "BI.5", "BI.6",
    "BII.7", "BII.8", "BII.9", "BII.10",
    "BIII.11", "BIII.12", "BIII.13", "BIII.14", "BIII.15",
    "E1.1", "E1.2", "E1.3", "E1.4", "E1.5",
    "E2.6", "E2.7", "E2.8", "E2.9", "E2.10",
    "E3.11", "E3.12", "E3.13", "E3.14", "E3.15",
  ];
  const VALID_ROOM_MAP = new Map(
    VALID_ROOM_CODES.map(function (roomCode) {
      return [String(roomCode || "").trim().toUpperCase(), String(roomCode || "").trim()];
    })
  );
  const VALID_INSTRUCTOR_NAMES = [
    "ThS. Từ Thủy Thanh Trà",
    "ThS. Nguyễn Thúy Phượng",
    "ThS. Nguyễn Thành Hiệp",
    "ThS. Nguyễn Hữu Quyền",
    "ThS. Nguyễn Thanh Sơn",
    "ThS. Nguyễn Hồ Hải",
    "ThS. Trần Phú Vinh",
    "ThS. Lưu Duy Chân",
    "TS. Hoàng Trung",
    "ThS. Phạm Kim Dung",
    "Thượng tá Doãn Xuân Phi",
    "Đại tá Nguyễn Đình Dũng",
    "Đại tá Phan Bá Tuyết",
    "Thượng tá Bùi Đức Thanh",
    "ThS. Thái Thanh Hùng",
    "ThS. Nguyễn Thị Minh Phương",
    "TS. Hồ Thị Ngọc Sao",
    "ThS. Lê Thị Ngọc Điểm",
    "ThS. Nguyễn Văn Thành",
    "ThS. Huỳnh Quang Đức",
    "ThS. Ung Thị Út",
    "PGS.TS. Vũ Ngọc Bích",
    "ThS. Từ Hữu Công",
    "ThS. Nguyễn Thị Yến Liễu",
    "ThS. Trần Hữu Duật",
    "ThS. Nguyễn Trần An Tuấn",
    "TS. Ngô Bá Hưng",
    "ThS. Dương Anh Tuấn",
    "TS. Phan Trần Hồ Trúc",
    "ThS. Nguyễn Văn Hiệp",
    "ThS. Phạm Trần Quang Hưng",
    "ThS. Nguyễn Ngọc Chiến",
    "ThS. Dai Nguyên Thiện",
    "ThS. Nguyễn Thị Trúc Đào",
    "TS. Nguyễn Ngọc Thiên Kim",
    "ThS. Đinh Thị Thanh Hương",
    "Missi Narukge",
    "ThS. Nguyễn Thị Thu Nguyệt",
    "ThS. Na Jong Keun",
    "TS. Phạm Thuận",
    "ThS. Dương Thanh Linh",
    "ThS. Trần Xuân Thuyết",
    "ThS. Liệt Thoại Phương Lan",
    "ThS. Võ Phúc Anh",
    "TS. Trịnh Lương Quang",
    "TS. Vũ Mai Trang",
    "PGS.PTS.Trương Mỹ Dung",
    "TS. Nguyễn Vĩnh An",
    "ThS. Trần Hồng Hải",
    "ThS. Nguyễn Văn Đẫm",
    "ThS. Cáp Thị Bích",
    "ThS Lê Ngọc Nữ",
  ];
  const VALID_INSTRUCTOR_MAP = new Map(
    VALID_INSTRUCTOR_NAMES.map(function (instructorName) {
      return [String(instructorName || "").trim().toUpperCase(), String(instructorName || "").trim()];
    })
  );
  if (!endpoint) return;

  const el = {
    academicYear: document.getElementById("scheduleAcademicYearFilter"),
    semester: document.getElementById("scheduleSemesterFilter"),
    classCode: document.getElementById("scheduleClassFilter"),
    major: document.getElementById("scheduleMajorFilter"),
    gridBody: document.getElementById("scheduleGridBody"),
    feedback: document.getElementById("scheduleFeedback"),
    publicationBadge: document.getElementById("schedulePublicationBadge"),
    publishButton: document.getElementById("schedulePublishButton"),
    addSessionButton: document.getElementById("scheduleAddSessionButton"),
    modalOverlay: document.getElementById("scheduleClassModalOverlay"),
    modalPanel: document.getElementById("scheduleClassModal"),
    modalClose: document.getElementById("scheduleClassModalClose"),
    modalDelete: document.getElementById("scheduleClassModalDelete"),
    modalCancel: document.getElementById("scheduleClassModalCancel"),
    modalForm: document.getElementById("scheduleClassForm"),
    modalTitle: document.querySelector("#scheduleClassModal h3"),
    modalSlotHint: document.getElementById("scheduleModalSlotHint"),
    modalSectionId: document.getElementById("scheduleModalSectionId"),
    modalDayOfWeek: document.getElementById("scheduleModalDayOfWeek"),
    modalInputMode: document.getElementById("scheduleModalInputMode"),
    modalStartTime: document.getElementById("scheduleModalStartTime"),
    modalEndTime: document.getElementById("scheduleModalEndTime"),
    modalPeriodStart: document.getElementById("scheduleModalPeriodStart"),
    modalPeriodDuration: document.getElementById("scheduleModalPeriodDuration"),
    modalTimeModeStart: document.getElementById("scheduleModalTimeModeStart"),
    modalTimeModeEnd: document.getElementById("scheduleModalTimeModeEnd"),
    modalPeriodModeStart: document.getElementById("scheduleModalPeriodModeStart"),
    modalPeriodModeDuration: document.getElementById("scheduleModalPeriodModeDuration"),
    modalRoom: document.getElementById("scheduleModalRoom"),
    modalInstructor: document.getElementById("scheduleModalInstructor"),
    modalStartDate: document.getElementById("scheduleModalStartDate"),
    modalEndDate: document.getElementById("scheduleModalEndDate"),
    modalAutoEndDateHint: document.getElementById("scheduleAutoEndDateHint"),
    historyModalOverlay: document.getElementById("scheduleHistoryModalOverlay"),
    historyModal: document.getElementById("scheduleHistoryModal"),
    historyModalClose: document.getElementById("scheduleHistoryModalClose"),
    historyModalCloseBtn: document.getElementById("scheduleHistoryModalCloseBtn"),
    historySubtitle: document.getElementById("scheduleHistoryModalSubtitle"),
    historyLoading: document.getElementById("scheduleHistoryLoading"),
    historyList: document.getElementById("scheduleHistoryList"),
    historyEmpty: document.getElementById("scheduleHistoryEmpty"),
    publishConfirmOverlay: document.getElementById("schedulePublishConfirmModalOverlay"),
    publishConfirmModal: document.getElementById("schedulePublishConfirmModal"),
    publishConfirmTitle: document.getElementById("schedulePublishConfirmTitle"),
    publishConfirmMessage: document.getElementById("schedulePublishConfirmMessage"),
    publishConfirmCancel: document.getElementById("schedulePublishConfirmCancel"),
    publishConfirmSubmit: document.getElementById("schedulePublishConfirmSubmit"),
  };
  if (!el.gridBody) return;

  const state = {
    payload: null,
    requestId: 0,
    controller: null,
    persistedFilters: readPersistedFilters(),
    hydrated: false,
    canEditTerm: true,
    editBlockReason: "",
    publicationStatus: "draft",
    requiresRepublishNotice: false,
    modalMode: "create",
    editingSessionId: 0,
    slotHeight: 40,
    historyRequestId: 0,
    publicationActionLocked: false,
    publicationActionLockedReason: "",
    sectionTotalPeriodsById: {},
  };
  const filterDropdownState = new Map();
  const modalValidation = {
    section_id: { node: el.modalSectionId, message: "Vui lòng chọn lớp học phần." },
    day_of_week: { node: el.modalDayOfWeek, message: "Vui lòng chọn thứ." },
    room: { node: el.modalRoom, message: "Vui lòng chọn phòng học trong danh sách." },
    instructor_name: { node: el.modalInstructor, message: "Vui lòng chọn giảng viên trong danh sách." },
    start_date: { node: el.modalStartDate, message: "Vui lòng chọn ngày bắt đầu." },
    start_time: { node: el.modalStartTime, message: "Vui lòng nhập giờ bắt đầu." },
    end_time: { node: el.modalEndTime, message: "Vui lòng nhập giờ kết thúc." },
    period_start: { node: el.modalPeriodStart, message: "Vui lòng nhập tiết bắt đầu." },
    period_duration: { node: el.modalPeriodDuration, message: "Vui lòng nhập số tiết." },
  };

  function getModalFieldVisualNode(fieldNode) {
    if (!fieldNode) return null;
    if (
      fieldNode === el.modalSectionId ||
      fieldNode === el.modalDayOfWeek ||
      fieldNode === el.modalInputMode ||
      fieldNode === el.modalRoom ||
      fieldNode === el.modalInstructor
    ) {
      const wrapper = fieldNode.closest(".schedule-filter-dropdown");
      return wrapper ? wrapper.querySelector(".schedule-filter-trigger") : fieldNode;
    }
    return fieldNode;
  }

  function getModalFieldErrorNode(fieldNode) {
    if (!fieldNode) return null;
    const parent = fieldNode.parentElement;
    if (!parent) return null;
    let errorNode = parent.querySelector("[data-field-error-for='" + fieldNode.id + "']");
    if (!errorNode) {
      errorNode = document.createElement("p");
      errorNode.dataset.fieldErrorFor = fieldNode.id;
      errorNode.className = "mt-1 text-xs font-semibold text-red-600 hidden";
      parent.appendChild(errorNode);
    }
    return errorNode;
  }

  function setModalFieldError(fieldNode, message) {
    if (!fieldNode) return;
    const visualNode = getModalFieldVisualNode(fieldNode);
    const errorNode = getModalFieldErrorNode(fieldNode);
    if (visualNode) {
      visualNode.classList.add("border-red-400", "focus:ring-red-300", "ring-red-300");
    }
    if (errorNode) {
      errorNode.textContent = String(message || "Trường này là bắt buộc.");
      errorNode.classList.remove("hidden");
    }
  }

  function clearModalFieldError(fieldNode) {
    if (!fieldNode) return;
    const visualNode = getModalFieldVisualNode(fieldNode);
    const errorNode = getModalFieldErrorNode(fieldNode);
    if (visualNode) {
      visualNode.classList.remove("border-red-400", "focus:ring-red-300", "ring-red-300");
    }
    if (errorNode) {
      errorNode.textContent = "";
      errorNode.classList.add("hidden");
    }
  }

  function clearAllModalFieldErrors() {
    Object.keys(modalValidation).forEach(function (key) {
      const item = modalValidation[key];
      if (item && item.node) clearModalFieldError(item.node);
    });
  }

  function validateModalField(fieldKey) {
    const rule = modalValidation[fieldKey];
    if (!rule || !rule.node) return true;

    let value = "";
    if (rule.node.type === "number") value = String(rule.node.value || "").trim();
    else value = String(rule.node.value || "").trim();

    if (!value) {
      setModalFieldError(rule.node, rule.message);
      return false;
    }
    if (fieldKey === "room") {
      const normalizedRoomKey = String(value || "").trim().toUpperCase();
      if (!VALID_ROOM_MAP.has(normalizedRoomKey)) {
        setModalFieldError(rule.node, "Vui lòng chọn phòng học trong danh sách.");
        return false;
      }
      rule.node.value = VALID_ROOM_MAP.get(normalizedRoomKey) || value;
    }
    if (fieldKey === "instructor_name") {
      const normalizedInstructorKey = String(value || "").trim().toUpperCase();
      if (!VALID_INSTRUCTOR_MAP.has(normalizedInstructorKey)) {
        setModalFieldError(rule.node, "Vui lòng chọn giảng viên trong danh sách.");
        return false;
      }
      rule.node.value = VALID_INSTRUCTOR_MAP.get(normalizedInstructorKey) || value;
    }

    clearModalFieldError(rule.node);
    return true;
  }

  function validateModalForm() {
    const usePeriodMode = String(el.modalInputMode ? el.modalInputMode.value : "") === "period";
    let isValid = true;

    ["section_id", "day_of_week", "room", "instructor_name", "start_date"].forEach(function (fieldKey) {
      if (!validateModalField(fieldKey)) isValid = false;
    });

    if (usePeriodMode) {
      if (!validateModalField("period_start")) isValid = false;
      if (!validateModalField("period_duration")) isValid = false;

      const periodStart = Number.parseInt(el.modalPeriodStart ? el.modalPeriodStart.value : "", 10) || 0;
      const periodDuration = Number.parseInt(el.modalPeriodDuration ? el.modalPeriodDuration.value : "", 10) || 0;
      if (periodStart <= 0 || periodStart > 10) {
        setModalFieldError(el.modalPeriodStart, "Tiết bắt đầu phải từ 1 đến 10.");
        isValid = false;
      }
      if (periodDuration <= 0 || periodDuration > 10) {
        setModalFieldError(el.modalPeriodDuration, "Số tiết phải từ 1 đến 10.");
        isValid = false;
      }
      if (periodStart > 0 && periodDuration > 0 && periodStart + periodDuration - 1 > 10) {
        setModalFieldError(el.modalPeriodDuration, "Buổi học vượt quá tiết 10.");
        isValid = false;
      }
    } else {
      if (!validateModalField("start_time")) isValid = false;
      if (!validateModalField("end_time")) isValid = false;

      const startTime = String(el.modalStartTime ? el.modalStartTime.value : "").trim();
      const endTime = String(el.modalEndTime ? el.modalEndTime.value : "").trim();
      if (startTime && endTime && endTime <= startTime) {
        setModalFieldError(el.modalEndTime, "Giờ kết thúc phải lớn hơn giờ bắt đầu.");
        isValid = false;
      }
    }

    const startDate = String(el.modalStartDate ? el.modalStartDate.value : "").trim();
    const endDate = String(el.modalEndDate ? el.modalEndDate.value : "").trim();
    if (startDate && endDate && endDate < startDate) {
      setModalFieldError(el.modalEndDate, "Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu.");
      isValid = false;
    } else {
      clearModalFieldError(el.modalEndDate);
    }

    return isValid;
  }

  function normalizeRoomInputValue() {
    if (!el.modalRoom) return;
    const roomValue = String(el.modalRoom.value || "").trim();
    const normalizedRoomKey = roomValue.toUpperCase();
    if (VALID_ROOM_MAP.has(normalizedRoomKey)) {
      el.modalRoom.value = VALID_ROOM_MAP.get(normalizedRoomKey) || roomValue;
      clearModalFieldError(el.modalRoom);
    }
  }

  function normalizeInstructorInputValue() {
    if (!el.modalInstructor) return;
    const instructorValue = String(el.modalInstructor.value || "").trim();
    const normalizedInstructorKey = instructorValue.toUpperCase();
    if (VALID_INSTRUCTOR_MAP.has(normalizedInstructorKey)) {
      el.modalInstructor.value = VALID_INSTRUCTOR_MAP.get(normalizedInstructorKey) || instructorValue;
      clearModalFieldError(el.modalInstructor);
    }
  }

  function isSearchableDropdownSelectId(selectId) {
    const normalizedId = String(selectId || "").trim();
    return normalizedId === "scheduleModalRoom" || normalizedId === "scheduleModalInstructor";
  }

  function getSearchableDropdownMeta(selectId) {
    if (String(selectId || "").trim() === "scheduleModalInstructor") {
      return {
        searchPlaceholder: "Chọn giảng viên...",
        emptyMessage: "Không tìm thấy giảng viên phù hợp.",
      };
    }
    return {
      searchPlaceholder: "Tìm phòng học...",
      emptyMessage: "Không tìm thấy phòng học phù hợp.",
    };
  }

  function pickFilterValue(currentValue, persistedValue, hasPersistedKey) {
    const current = String(currentValue || "").trim();
    const persisted = String(persistedValue || "").trim();
    // Lần tải đầu ưu tiên tuyệt đối giá trị đã lưu (kể cả rỗng = "Tất cả")
    // để tránh option placeholder trong HTML ghi đè query thực tế.
    if (!state.hydrated && hasPersistedKey) return persisted;
    return current || persisted;
  }

  function normalizeMajorFilterValue(rawValue) {
    const normalized = String(rawValue || "").trim().toLowerCase();
    if (
      !normalized ||
      normalized === "all" ||
      normalized === "tat ca" ||
      normalized === "tất cả" ||
      normalized === "tat ca chuyen nganh" ||
      normalized === "tất cả chuyên ngành" ||
      normalized === "mon hoc chung" ||
      normalized === "môn học chung" ||
      normalized === "chuong trinh chung" ||
      normalized === "chương trình chung"
    ) {
      return "";
    }
    return String(rawValue || "").trim();
  }

  function releaseHydration() {
    if (state.hydrated) return;
    state.hydrated = true;
    document.documentElement.classList.remove("schedule-hydrating");
  }

  function escapeHtml(value) {
    return String(value || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  function closeAllFilterDropdowns(exceptSelectId) {
    filterDropdownState.forEach(function (instance, key) {
      if (exceptSelectId && key === exceptSelectId) return;
      instance.wrapper.classList.remove("is-open");
      instance.trigger.setAttribute("aria-expanded", "false");
      instance.menu.classList.add("hidden");
    });
  }

  function ensureFilterDropdown(select) {
    if (!select) return null;
    const selectId = String(select.id || "").trim();
    if (!selectId) return null;
    const cached = filterDropdownState.get(selectId);
    if (cached) return cached;

    const wrapper = document.createElement("div");
    const widthTokens = Array.from(select.classList).filter(function (token) {
      return token.startsWith("w-") || token.startsWith("min-w-") || token.startsWith("max-w-");
    });
    wrapper.className = "schedule-filter-dropdown";
    if (
      selectId === "scheduleModalSectionId" ||
      selectId === "scheduleModalDayOfWeek" ||
      selectId === "scheduleModalInputMode" ||
      selectId === "scheduleModalRoom" ||
      selectId === "scheduleModalInstructor"
    ) {
      wrapper.className += " schedule-filter-dropdown--modal-section";
    }
    if (widthTokens.length) {
      wrapper.className += " " + widthTokens.join(" ");
    }

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "schedule-filter-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", selectId + "CustomMenu");

    const triggerLabel = document.createElement("span");
    triggerLabel.className = "schedule-filter-trigger-label";

    const triggerArrow = document.createElement("span");
    triggerArrow.className = "material-symbols-outlined schedule-filter-trigger-arrow";
    triggerArrow.textContent = "expand_more";
    triggerArrow.setAttribute("aria-hidden", "true");

    trigger.appendChild(triggerLabel);
    trigger.appendChild(triggerArrow);

    const menu = document.createElement("div");
    menu.id = selectId + "CustomMenu";
    menu.className = "schedule-filter-dropdown-menu hidden";
    menu.setAttribute("role", "listbox");

    const parent = select.parentElement;
    if (!parent) return null;
    parent.insertBefore(wrapper, select);
    wrapper.appendChild(trigger);
    wrapper.appendChild(menu);
    wrapper.appendChild(select);

    select.classList.add("schedule-filter-select--native");
    select.setAttribute("tabindex", "-1");
    select.setAttribute("aria-hidden", "true");

    const instance = {
      select: select,
      wrapper: wrapper,
      trigger: trigger,
      triggerLabel: triggerLabel,
      menu: menu,
    };
    filterDropdownState.set(selectId, instance);
    return instance;
  }

  function syncFilterDropdown(select) {
    const instance = ensureFilterDropdown(select);
    if (!instance) return;

    const options = Array.from(select.options || []);
    const selectId = String(select.id || "").trim();
    const isSearchableSelect = isSearchableDropdownSelectId(selectId);
    const searchKeyword = isSearchableSelect ? String(instance.searchKeyword || "") : "";
    const normalizedSearchKeyword = String(searchKeyword || "").trim().toUpperCase();
    const hadFocusedSearch =
      isSearchableSelect &&
      document.activeElement &&
      document.activeElement.classList &&
      document.activeElement.classList.contains("schedule-filter-dropdown-search");
    const searchCaretStart = hadFocusedSearch ? document.activeElement.selectionStart : null;
    const searchCaretEnd = hadFocusedSearch ? document.activeElement.selectionEnd : null;
    const selectedValue = String(select.value || "");
    const selectedOption =
      options.find(function (option) {
        return String(option.value || "") === selectedValue;
      }) || options[0] || null;

    instance.triggerLabel.textContent = selectedOption ? String(selectedOption.textContent || "").trim() : "";
    instance.triggerLabel.classList.toggle("is-selected", Boolean(selectedValue));

    let renderOptions = options.slice();
    if (isSearchableSelect) {
      const placeholderOption =
        options.find(function (option) {
          return String(option.value || "").trim() === "";
        }) || null;
      const roomOptions = options.filter(function (option) {
        return String(option.value || "").trim() !== "";
      });
      if (normalizedSearchKeyword) {
        const matchedOptions = roomOptions
          .map(function (option) {
            const value = String(option.value || "").trim();
            const upperValue = value.toUpperCase();
            const startsWith = upperValue.indexOf(normalizedSearchKeyword) === 0;
            const includesAt = upperValue.indexOf(normalizedSearchKeyword);
            return { option: option, startsWith: startsWith, includesAt: includesAt };
          })
          .filter(function (item) {
            return item.includesAt >= 0;
          })
          .sort(function (a, b) {
            if (a.startsWith && !b.startsWith) return -1;
            if (!a.startsWith && b.startsWith) return 1;
            if (a.includesAt !== b.includesAt) return a.includesAt - b.includesAt;
            return String(a.option.value || "").localeCompare(String(b.option.value || ""));
          })
          .map(function (item) {
            return item.option;
          });
        renderOptions = matchedOptions;
      } else {
        renderOptions = placeholderOption ? [placeholderOption].concat(roomOptions) : roomOptions;
      }
    }

    const optionsHtml = renderOptions
      .map(function (option) {
        const value = String(option.value || "");
        const label = String(option.textContent || "").trim();
        const isActive = value === selectedValue;
        return (
          '<button type="button" class="schedule-filter-dropdown-option' +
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

    if (isSearchableSelect) {
      const searchableMeta = getSearchableDropdownMeta(selectId);
      const emptyMessage = normalizedSearchKeyword && !renderOptions.length
        ? '<p class="schedule-filter-dropdown-empty">' + escapeHtml(searchableMeta.emptyMessage) + "</p>"
        : "";
      instance.menu.innerHTML =
        '<div class="schedule-filter-dropdown-search-wrap">' +
        '<input type="text" class="schedule-filter-dropdown-search" autocomplete="off" placeholder="' +
        escapeHtml(searchableMeta.searchPlaceholder) +
        '" value="' +
        escapeHtml(searchKeyword) +
        '" />' +
        "</div>" +
        optionsHtml +
        emptyMessage;
      if (hadFocusedSearch) {
        const nextSearchInput = instance.menu.querySelector(".schedule-filter-dropdown-search");
        if (nextSearchInput) {
          nextSearchInput.focus({ preventScroll: true });
          if (searchCaretStart !== null && searchCaretEnd !== null) {
            nextSearchInput.setSelectionRange(searchCaretStart, searchCaretEnd);
          }
        }
      }
    } else {
      instance.menu.innerHTML = optionsHtml;
    }
  }

  function initFilterDropdown(select) {
    const instance = ensureFilterDropdown(select);
    if (!instance) return;

    if (!instance.wrapper.dataset.bound) {
      instance.wrapper.dataset.bound = "true";

      instance.trigger.addEventListener("click", function (event) {
        event.stopPropagation();
        const isOpen = instance.wrapper.classList.contains("is-open");
        closeAllFilterDropdowns(select.id);
        instance.wrapper.classList.toggle("is-open", !isOpen);
        instance.trigger.setAttribute("aria-expanded", !isOpen ? "true" : "false");
        instance.menu.classList.toggle("hidden", isOpen);
        if (!isOpen && isSearchableDropdownSelectId(select.id)) {
          const searchInput = instance.menu.querySelector(".schedule-filter-dropdown-search");
          if (searchInput) searchInput.focus();
        }
      });

      instance.menu.addEventListener("click", function (event) {
        event.stopPropagation();
        const option = event.target.closest(".schedule-filter-dropdown-option");
        if (!option) return;
        const nextValue = String(option.dataset.value || "");
        if (String(select.value || "") !== nextValue) {
          select.value = nextValue;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncFilterDropdown(select);
        }
        closeAllFilterDropdowns();
      });

      select.addEventListener("change", function () {
        if (isSearchableDropdownSelectId(select.id)) {
          instance.searchKeyword = "";
        }
        syncFilterDropdown(select);
      });

      instance.menu.addEventListener("input", function (event) {
        if (!isSearchableDropdownSelectId(select.id)) return;
        const target = event.target;
        if (!target || !target.classList || !target.classList.contains("schedule-filter-dropdown-search")) return;
        instance.searchKeyword = String(target.value || "");
        syncFilterDropdown(select);
      });

      instance.menu.addEventListener("keydown", function (event) {
        if (!isSearchableDropdownSelectId(select.id)) return;
        const target = event.target;
        if (!target || !target.classList || !target.classList.contains("schedule-filter-dropdown-search")) return;
        if (event.key !== "Enter") return;
        event.preventDefault();
        event.stopPropagation();
        const firstOption = instance.menu.querySelector(".schedule-filter-dropdown-option");
        if (!firstOption) return;
        const nextValue = String(firstOption.dataset.value || "");
        if (!nextValue) return;
        if (String(select.value || "") !== nextValue) {
          select.value = nextValue;
          select.dispatchEvent(new Event("change", { bubbles: true }));
        } else {
          syncFilterDropdown(select);
        }
        closeAllFilterDropdowns();
      });
    }

    syncFilterDropdown(select);
  }

  function initAllFilterDropdowns() {
    [
      el.academicYear,
      el.semester,
      el.classCode,
      el.major,
      el.modalSectionId,
      el.modalDayOfWeek,
      el.modalInputMode,
      el.modalRoom,
      el.modalInstructor,
    ].forEach(function (select) {
      if (!select) return;
      initFilterDropdown(select);
    });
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
      academic_year: String(el.academicYear ? el.academicYear.value : "").trim(),
      semester: String(el.semester ? el.semester.value : "").trim(),
      cohort: String(el.classCode ? el.classCode.value : "").trim(),
      major: normalizeMajorFilterValue(el.major ? el.major.value : ""),
    };
    state.persistedFilters = payload;
    try {
      window.localStorage.setItem(FILTER_STORAGE_KEY, JSON.stringify(payload));
    } catch (_error) {}
  }

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const c = cookies[i].trim();
      if (c.startsWith(name + "=")) return decodeURIComponent(c.slice(name.length + 1));
    }
    return "";
  }

  function repairMojibakeText(value) {
    const text = String(value == null ? "" : value);
    if (!text) return "";
    let repaired = text;
    try {
      repaired = decodeURIComponent(escape(text));
    } catch (_error) {
      repaired = text;
    }
    const normalized = String(repaired || "").trim();
    if (!normalized) return "";

    if (/h.?c k.?.*(c.ng b.).*xem l.?ch/i.test(normalized)) {
      return "Học kỳ đã công bố. Chỉ có thể xem lịch.";
    }
    if (/k.?.*(k.t th.).*(xem l.?ch)/i.test(normalized)) {
      return "Kỳ đã kết thúc. Chỉ cho phép xem lịch.";
    }
    if (/thi.?u session_id.*x.a bu.i h.c/i.test(normalized)) {
      return "Thiếu session_id để xóa buổi học.";
    }
    if (/kh.ng t.m th.y bu.i h.c.*x.a/i.test(normalized)) {
      return "Không tìm thấy buổi học để xóa.";
    }
    if (/kh.ng t.m th.y l.p h.c ph.n/i.test(normalized)) {
      return "Không tìm thấy lớp học phần.";
    }
    if (/kh.ng th. (ch.nh s.a|x.a) bu.i h.c/i.test(normalized)) {
      return "Học kỳ đã công bố. Không thể chỉnh sửa buổi học.";
    }
    if (/kh.ng th. ch.nh s.a th.i kh.a bi.u/i.test(normalized)) {
      return "Học kỳ đã công bố. Không thể chỉnh sửa thời khóa biểu.";
    }
    if (/d. x.a bu.i h.c/i.test(normalized)) {
      return "Đã xóa buổi học.";
    }
    if (/d. c.p nh.t bu.i h.c/i.test(normalized)) {
      return "Đã cập nhật buổi học.";
    }
    if (/d. luu bu.i h.c|d. l.u bu.i h.c/i.test(normalized)) {
      return "Đã lưu buổi học.";
    }
    if (/thi.?u section_id.*xem l.ch s./i.test(normalized)) {
      return "Thiếu section_id để xem lịch sử.";
    }
    if (/thi.?u n.m h.c.*h.c k.?.*c.p nh.t tr.ng th.i/i.test(normalized)) {
      return "Thiếu năm học hoặc học kỳ để cập nhật trạng thái.";
    }
    if (/v. tr.ng th.i nh.p.*c.ng b. l.i/i.test(normalized)) {
      return "Đã về trạng thái nháp. Vui lòng công bố lại sau khi chỉnh sửa.";
    }
    if (/d. c.ng b. th.i kh.a bi.u h.c k./i.test(normalized)) {
      return "Đã công bố thời khóa biểu học kỳ.";
    }
    return repaired;
  }

  function repairMojibakePayload(value) {
    if (Array.isArray(value)) {
      return value.map(function (item) { return repairMojibakePayload(item); });
    }
    if (value && typeof value === "object") {
      const next = {};
      Object.keys(value).forEach(function (key) {
        next[key] = repairMojibakePayload(value[key]);
      });
      return next;
    }
    if (typeof value === "string") return repairMojibakeText(value);
    return value;
  }

  function setFeedback(text, isError) {
    if (!el.feedback) return;
    el.feedback.textContent = repairMojibakeText(text || "");
    el.feedback.classList.toggle("text-red-500", Boolean(isError));
    el.feedback.classList.toggle("text-[#617289]", !isError);
  }

  function setBusy(isBusy) {
    el.gridBody.setAttribute("aria-busy", isBusy ? "true" : "false");
    el.gridBody.classList.toggle("opacity-80", Boolean(isBusy));
  }

  function setSelectOptions(select, values, formatter, keepValue) {
    if (!select) return;
    const previous = keepValue ? String(select.value || "") : "";
    const options = [{ value: "", label: select === el.major ? "Tất cả chuyên ngành" : "Tất cả" }];
    (values || []).forEach(function (item) {
      const value = String(item || "").trim();
      if (!value) return;
      options.push({ value: value, label: typeof formatter === "function" ? formatter(value) : value });
    });
    select.innerHTML = options
      .map(function (item) {
        return '<option value="' + escapeHtml(item.value) + '">' + escapeHtml(item.label) + "</option>";
      })
      .join("");
    if (keepValue && options.some(function (item) { return item.value === previous; })) {
      select.value = previous;
    }
    syncFilterDropdown(select);
  }

  function setSelectValueIfExists(select, value) {
    if (!select) return false;
    const normalized = String(value || "").trim();
    if (!normalized) return false;
    const matched = Array.from(select.options).some(function (option) {
      return String(option.value || "").trim() === normalized;
    });
    if (!matched) return false;
    select.value = normalized;
    syncFilterDropdown(select);
    return true;
  }

  function buildUrl() {
    const url = new URL(endpoint, window.location.origin);
    const persisted = state.persistedFilters || {};
    const hasPersisted = persisted && typeof persisted === "object";
    const academicYear = pickFilterValue(
      el.academicYear ? el.academicYear.value : "",
      persisted.academic_year,
      hasPersisted && Object.prototype.hasOwnProperty.call(persisted, "academic_year")
    );
    const semester = pickFilterValue(
      el.semester ? el.semester.value : "",
      persisted.semester,
      hasPersisted && Object.prototype.hasOwnProperty.call(persisted, "semester")
    );
    const cohort = pickFilterValue(
      el.classCode ? el.classCode.value : "",
      persisted.cohort,
      hasPersisted && Object.prototype.hasOwnProperty.call(persisted, "cohort")
    );
    const major = normalizeMajorFilterValue(
      pickFilterValue(
        el.major ? el.major.value : "",
        persisted.major,
        hasPersisted && Object.prototype.hasOwnProperty.call(persisted, "major")
      )
    );
    if (academicYear) url.searchParams.set("academic_year", academicYear);
    if (semester) url.searchParams.set("semester", semester);
    if (cohort) url.searchParams.set("cohort", cohort);
    if (major) url.searchParams.set("major", major);
    return url.toString();
  }

  function buildEventsByDay(rows) {
    const map = new Map();
    for (let day = 1; day <= 7; day += 1) map.set(day, []);
    (rows || []).forEach(function (row) {
      const day = Number.parseInt(row.day_of_week, 10) || 0;
      const start = Number.parseInt(row.period_start, 10) || 0;
      const end = Number.parseInt(row.period_end, 10) || 0;
      if (day < 1 || day > 7 || start <= 0 || end < start) return;
      const normalizedStart = Math.max(Math.min(start, 10), 1);
      const normalizedEnd = Math.max(Math.min(end, 10), normalizedStart);
      map.get(day).push({
        row: row,
        start: normalizedStart,
        end: normalizedEnd,
        duration: normalizedEnd - normalizedStart + 1,
      });
    });
    for (let day = 1; day <= 7; day += 1) {
      map.get(day).sort(function (a, b) {
        if (a.start !== b.start) return a.start - b.start;
        return (Number.parseInt(a.row.id, 10) || 0) - (Number.parseInt(b.row.id, 10) || 0);
      });
    }
    return map;
  }

  function renderClassCard(row, topPx, heightPx) {
    const sectionCode = String(row.class_code || "").trim();
    const subjectName = String(row.subject_name || "").trim() || "-";
    const subjectCode = String(row.subject_code || "").trim();
    const room = String(row.room || "").trim() || "-";
    const instructor = String(row.instructor_name || "").trim() || "-";
    const timeText = [row.start_time, row.end_time].filter(Boolean).join(" - ") || "--";
    const codeParts = sectionCode.split(".").filter(function (item) { return String(item || "").trim(); });
    const groupLabel = codeParts.length ? String(codeParts[codeParts.length - 1] || "").trim() : "--";
    const conflictBadge = row.is_conflict ? '<span class="bg-red-500 text-white text-[8px] px-1 rounded font-black">XUNG ĐỘT</span>' : "";
    const sessionId = Number.parseInt(row.id, 10) || 0;
    const subjectCodeHtml = subjectCode
      ? ' <span class="text-[9px] font-semibold align-middle">(' + escapeHtml(subjectCode) + ")</span>"
      : "";
    const editButtonLocked = !state.canEditTerm;
      const editButtonTitle = editButtonLocked
      ? String(state.editBlockReason || "Không thể chỉnh sửa lịch học ở thời điểm hiện tại.")
      : "Sửa buổi học";
    const actionButtons =
      '<div class="inline-flex items-center gap-1">' +
      '<button type="button" class="schedule-history-btn inline-flex items-center justify-center rounded-md border border-slate-200 bg-white/80 hover:bg-white text-slate-600 h-5 w-5 shrink-0" data-section-id="' + escapeHtml(row.section_id) + '" title="Lịch sử cập nhật" aria-label="Lịch sử cập nhật">' +
      '<span class="material-symbols-outlined text-[13px]">history</span>' +
      "</button>" +
      '<button type="button" class="schedule-edit-btn inline-flex items-center justify-center rounded-md border border-slate-200 bg-white/80 text-slate-600 h-5 w-5 shrink-0 ' +
      (editButtonLocked ? "opacity-60 cursor-not-allowed" : "hover:bg-white") +
      '" data-session-id="' + escapeHtml(sessionId) + '" title="' + escapeHtml(editButtonTitle) + '" aria-label="' + escapeHtml(editButtonTitle) + '"' + (editButtonLocked ? " disabled" : "") + ">" +
      '<span class="material-symbols-outlined text-[13px]">edit</span>' +
      "</button>" +
      "</div>";

    return (
      '<div class="schedule-class-card absolute left-1 right-1 rounded p-2 border-l-4 shadow-sm pointer-events-auto ' +
      (row.is_conflict ? "bg-red-50 border-red-500" : "bg-blue-50 border-primary") +
      '" style="top:' + String(topPx) + 'px;height:' + String(heightPx) + 'px;" data-session-id="' + escapeHtml(sessionId) + '" data-duration="' + escapeHtml((Number.parseInt(row.period_end, 10) || 1) - (Number.parseInt(row.period_start, 10) || 1) + 1) + '">' +
      '<div class="space-y-0.5">' +
      '<div class="flex items-start gap-2">' +
      '<p class="text-[11px] font-black leading-tight ' + (row.is_conflict ? "text-red-700" : "text-primary") + '">' +
      escapeHtml(subjectName) + subjectCodeHtml + "</p>" +
      "</div>" +
      '<p class="text-[10px] text-[#1d2b3a] font-medium">Nhóm: ' + escapeHtml(groupLabel || "--") + "</p>" +
      '<p class="text-[10px] text-[#1d2b3a] font-medium">Phòng: ' + escapeHtml(room) + "</p>" +
      '<p class="text-[10px] text-[#1d2b3a] font-medium">GV: ' + escapeHtml(instructor) + "</p>" +
      '<p class="text-[10px] text-[#617289] flex items-center gap-1"><span class="material-symbols-outlined text-[12px]">schedule</span>' + escapeHtml(timeText) + "</p>" +
      '<div class="mt-1 flex justify-end">' + actionButtons + "</div>" +
      "</div>" +
      (conflictBadge ? '<div class="mt-1 flex items-center gap-2 flex-wrap">' + conflictBadge + "</div>" : "") +
      "</div>"
    );
  }

  function renderGrid(rows) {
    const SLOT_HEIGHT = Number.parseInt(state.slotHeight, 10) > 0 ? Number.parseInt(state.slotHeight, 10) : 40;
    const TOTAL_PERIODS = PERIOD_TIME_RANGES.length;
    const eventsByDay = buildEventsByDay(rows || []);

    let leftColumn = "";
    for (let period = 1; period <= TOTAL_PERIODS; period += 1) {
      const timeRange = PERIOD_TIME_RANGES[period - 1] || "";
      leftColumn +=
        '<div class="flex flex-col items-center justify-center border-b border-outline bg-surface-container-low leading-tight" style="height:' + String(SLOT_HEIGHT) + 'px">' +
        '<span class="text-[11px] font-bold text-primary">Tiết ' + period + "</span>" +
        '<span class="text-[9px] font-semibold text-[#617289]">' + escapeHtml(timeRange) + "</span>" +
        "</div>";
    }

    let dayColumns = "";
    for (let day = 1; day <= 7; day += 1) {
      let gridRows = "";
      for (let period = 1; period <= TOTAL_PERIODS; period += 1) {
        gridRows +=
          '<div class="border-b border-outline schedule-cell" style="height:' + String(SLOT_HEIGHT) + 'px" data-day="' + day + '" data-period="' + period + '"></div>';
      }

      let cards = "";
      const dayEvents = eventsByDay.get(day) || [];
      dayEvents.forEach(function (item) {
        const topPx = (item.start - 1) * SLOT_HEIGHT + 3;
        const heightPx = item.duration * SLOT_HEIGHT - 6;
        cards += renderClassCard(item.row, topPx, heightPx);
      });

      dayColumns +=
        '<div class="relative ' + (day < 7 ? "border-r border-outline" : "") + '">' +
        gridRows +
        '<div class="absolute inset-0 pointer-events-none">' + cards + "</div>" +
        "</div>";
    }

    const html =
      '<div class="grid grid-cols-[100px_repeat(7,1fr)]">' +
      '<div class="border-r border-outline">' + leftColumn + "</div>" +
      dayColumns +
      "</div>";
    el.gridBody.innerHTML = html;
    window.requestAnimationFrame(adjustSlotHeightByContent);
  }

  function adjustSlotHeightByContent() {
    const cards = Array.from(el.gridBody.querySelectorAll(".schedule-class-card"));
    if (!cards.length) {
      if (state.slotHeight !== 40) {
        state.slotHeight = 40;
        renderGrid((state.payload && state.payload.rows) || []);
      }
      return;
    }

    let requiredSlotHeight = 40;
    cards.forEach(function (card) {
      const duration = Math.max(Number.parseInt(card.dataset.duration || "1", 10) || 1, 1);
      const contentHeight = Math.ceil(card.scrollHeight + 6);
      const heightPerSlot = Math.ceil(contentHeight / duration);
      if (heightPerSlot > requiredSlotHeight) requiredSlotHeight = heightPerSlot;
    });

    requiredSlotHeight = Math.max(40, Math.min(requiredSlotHeight, 160));
    if (Math.abs(requiredSlotHeight - state.slotHeight) > 1) {
      state.slotHeight = requiredSlotHeight;
      renderGrid((state.payload && state.payload.rows) || []);
    }
  }

  function renderSectionOptions(payload) {
    if (!el.modalSectionId) return;
    const options = Array.isArray(payload && payload.section_options) ? payload.section_options : [];
    const currentModalValue = String(el.modalSectionId.value || "").trim();

    let modalHtml = '<option value="">Chọn lớp học phần...</option>';

    options.forEach(function (item) {
      const label = [item.class_code_short || item.class_code, item.subject_name].filter(Boolean).join(" • ");
      const value = String(item.id || "");
      modalHtml += '<option value="' + escapeHtml(value) + '">' + escapeHtml(label) + "</option>";
    });
    state.sectionTotalPeriodsById = {};
    options.forEach(function (item) {
      const sectionId = Number.parseInt(item && item.id, 10) || 0;
      if (sectionId <= 0) return;
      state.sectionTotalPeriodsById[sectionId] = Number.parseInt(item && item.total_periods, 10) || 0;
    });

    el.modalSectionId.innerHTML = modalHtml;

    if (currentModalValue) {
      setSelectValueIfExists(el.modalSectionId, currentModalValue);
    } else {
      syncFilterDropdown(el.modalSectionId);
    }
  }

  function setAutoEndDateHint(messageText, isWarning) {
    if (!el.modalAutoEndDateHint) return;
    const text = String(messageText || "").trim();
    if (!text) {
      el.modalAutoEndDateHint.textContent = "";
      el.modalAutoEndDateHint.classList.add("hidden");
      return;
    }
    el.modalAutoEndDateHint.textContent = text;
    el.modalAutoEndDateHint.classList.remove("hidden");
    el.modalAutoEndDateHint.classList.toggle("text-amber-600", Boolean(isWarning));
    el.modalAutoEndDateHint.classList.toggle("dark:text-amber-400", Boolean(isWarning));
    el.modalAutoEndDateHint.classList.toggle("text-emerald-600", !Boolean(isWarning));
    el.modalAutoEndDateHint.classList.toggle("dark:text-emerald-400", !Boolean(isWarning));
  }

  function computeSessionsCountFromTotalPeriods(totalPeriods) {
    const normalized = Number.parseInt(totalPeriods, 10) || 0;
    if (normalized === 60) return Math.ceil(60 / 5);
    if (normalized === 45) return Math.ceil(45 / 4);
    if (normalized === 30) return Math.ceil(30 / 3);
    return 0;
  }

  function addDays(dateObj, days) {
    const nextDate = new Date(dateObj.getTime());
    nextDate.setDate(nextDate.getDate() + Number(days || 0));
    return nextDate;
  }

  function toIsoDate(dateObj) {
    const year = dateObj.getFullYear();
    const month = String(dateObj.getMonth() + 1).padStart(2, "0");
    const day = String(dateObj.getDate()).padStart(2, "0");
    return year + "-" + month + "-" + day;
  }

  function alignToDayOfWeek(startDateObj, targetDayOfWeek) {
    // targetDayOfWeek: 1..7 => Thứ 2..Chủ nhật
    const jsTarget = Number(targetDayOfWeek) === 7 ? 0 : Number(targetDayOfWeek);
    const current = startDateObj.getDay(); // 0..6
    const offset = (jsTarget - current + 7) % 7;
    return addDays(startDateObj, offset);
  }

  function autoFillEndDateByTotalPeriods() {
    if (!el.modalSectionId || !el.modalDayOfWeek || !el.modalStartDate || !el.modalEndDate) return;

    const sectionId = Number.parseInt(el.modalSectionId.value || "", 10) || 0;
    const dayOfWeek = Number.parseInt(el.modalDayOfWeek.value || "", 10) || 0;
    const startDateText = String(el.modalStartDate.value || "").trim();

    if (sectionId <= 0 || dayOfWeek <= 0 || !startDateText) {
      setAutoEndDateHint("", false);
      return;
    }

    const totalPeriods = Number.parseInt(state.sectionTotalPeriodsById[sectionId], 10) || 0;
    const sessionsCount = computeSessionsCountFromTotalPeriods(totalPeriods);
    if (sessionsCount <= 0) {
      setAutoEndDateHint(
        "Môn học chưa có tổng số tiết hợp lệ để tự tính ngày kết thúc.",
        true
      );
      return;
    }

    const startDateObj = new Date(startDateText + "T00:00:00");
    if (Number.isNaN(startDateObj.getTime())) {
      setAutoEndDateHint("", false);
      return;
    }

    const firstSessionDate = alignToDayOfWeek(startDateObj, dayOfWeek);
    const endDateObj = addDays(firstSessionDate, (sessionsCount - 1) * 7);
    el.modalEndDate.value = toIsoDate(endDateObj);
    clearModalFieldError(el.modalEndDate);
    setAutoEndDateHint(
      "Đã tự tính ngày kết thúc theo TS (" + totalPeriods + " tiết, " + sessionsCount + " buổi).",
      false
    );
  }

  function updatePublicationUI(publication) {
    const status = String((publication && publication.status) || "draft").toLowerCase();
    state.publicationStatus = status;
    if (status === "published") state.requiresRepublishNotice = false;
    state.canEditTerm = Boolean(publication && publication.can_edit);

    if (el.publicationBadge) {
      if (status === "published") {
        el.publicationBadge.textContent = "Đã công bố";
        el.publicationBadge.className = "inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-bold bg-emerald-100 text-emerald-700";
      } else {
        el.publicationBadge.textContent = "Nháp";
        el.publicationBadge.className = "inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-bold bg-amber-100 text-amber-700";
      }
    }

    if (el.publishButton) {
      const isPublished = status === "published";
      const lockPublicationAction = Boolean(state.publicationActionLocked);
      el.publishButton.disabled = lockPublicationAction;
      el.publishButton.classList.toggle("opacity-60", lockPublicationAction);
      el.publishButton.classList.toggle("cursor-not-allowed", lockPublicationAction);
      el.publishButton.innerHTML = isPublished
        ? (
          '<span class="material-symbols-outlined text-sm">edit_calendar</span>' +
          "Chỉnh sửa"
        )
        : (
          '<span class="material-symbols-outlined text-sm">publish</span>' +
          "Công bố"
        );
      if (lockPublicationAction) {
        el.publishButton.title = String(state.publicationActionLockedReason || "Không thể cập nhật công bố lịch học ở thời điểm hiện tại.");
      } else {
        el.publishButton.removeAttribute("title");
      }
    }

    if (el.addSessionButton) {
      el.addSessionButton.disabled = !state.canEditTerm;
      el.addSessionButton.classList.toggle("opacity-60", !state.canEditTerm);
      el.addSessionButton.classList.toggle("cursor-not-allowed", !state.canEditTerm);
    }
  }

  async function revertPublishedScheduleToDraft() {
    if (!publicationEndpoint) return false;
    const academicYear = String(el.academicYear ? el.academicYear.value : "").trim();
    const semester = Number.parseInt(el.semester ? el.semester.value : "", 10) || 0;
    const cohort = String(el.classCode ? el.classCode.value : "").trim();
    if (!academicYear || semester <= 0) {
      window.alert("Thiếu năm học hoặc học kỳ để cập nhật trạng thái.");
      return false;
    }

    try {
      const response = await fetch(publicationEndpoint, {
        method: "PUT",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify({ academic_year: academicYear, semester: semester, cohort: cohort }),
      });
      const data = repairMojibakePayload(await response.json().catch(function () { return {}; }));
      if (!response.ok) throw new Error(data.error || "Không thể chuyển về trạng thái nháp.");

      updatePublicationUI(data.publication || { status: "draft", can_edit: true });
      renderGrid((state.payload && state.payload.rows) || []);
      state.requiresRepublishNotice = true;
      setFeedback(
        data.message || "Đã về trạng thái nháp. Vui lòng công bố lại sau khi chỉnh sửa.",
        false
      );
      return true;
    } catch (error) {
      window.alert(repairMojibakeText(error.message || "Không thể chuyển về trạng thái nháp."));
      return false;
    }
  }

  async function ensureEditableForSessionEdit() {
    if (state.publicationStatus !== "published") return true;
    const confirmed = window.confirm(
      "Bạn đang chỉnh sửa thời khóa biểu đã công bố. Hệ thống sẽ chuyển về trạng thái nháp. Bạn có chắc không?"
    );
    if (!confirmed) return false;
    return await revertPublishedScheduleToDraft();
  }

  function renderFromPayload(payload) {
    state.payload = payload || {};
    const filters = state.payload.filters || {};
    const selected = filters.selected || {};
    const persisted = state.persistedFilters || {};

    setSelectOptions(el.academicYear, filters.academic_years || [], null, true);
    setSelectOptions(el.semester, filters.semesters || [], function (value) { return "Học kỳ " + value; }, true);
    setSelectOptions(el.classCode, filters.cohorts || [], null, true);
    setSelectOptions(el.major, filters.majors || [], null, true);

    if (!setSelectValueIfExists(el.academicYear, persisted.academic_year)) setSelectValueIfExists(el.academicYear, selected.academic_year);
    if (!setSelectValueIfExists(el.semester, persisted.semester)) setSelectValueIfExists(el.semester, selected.semester);
    if (!setSelectValueIfExists(el.classCode, persisted.cohort)) setSelectValueIfExists(el.classCode, selected.cohort);
    const normalizedPersistedMajor = normalizeMajorFilterValue(persisted.major);
    const normalizedSelectedMajor = normalizeMajorFilterValue(selected.major);
    if (!setSelectValueIfExists(el.major, normalizedPersistedMajor)) {
      if (!setSelectValueIfExists(el.major, normalizedSelectedMajor) && el.major) {
        el.major.value = "";
        syncFilterDropdown(el.major);
      }
    }

    const meta = state.payload.meta || {};
    const totalSections = Number(meta.total_sections || 0);
    const totalConflicts = Number(meta.total_conflicts || 0);
    const editBlockReason = repairMojibakeText(String(meta.edit_block_reason || "").trim());
    state.publicationActionLocked = Boolean(meta.publication_action_locked);
    state.publicationActionLockedReason = repairMojibakeText(String(meta.publication_action_locked_reason || "").trim());
    state.editBlockReason = editBlockReason;
    renderSectionOptions(state.payload);
    updatePublicationUI(state.payload.publication || { status: "draft", can_edit: true });
    renderGrid(state.payload.rows || []);
    if (!state.canEditTerm) {
      setFeedback(editBlockReason || "Học kỳ đã công bố. Chỉ có thể xem lịch.", false);
    } else {
      setFeedback(
        totalConflicts > 0
          ? "Có " + totalConflicts + " buổi học đang bị xung đột."
          : "Đang hiển thị " + totalSections + " buổi học.",
        false
      );
    }
    persistFilters();
  }

  async function fetchDashboard() {
    if (state.controller) state.controller.abort();
    state.controller = new AbortController();
    state.requestId += 1;
    const requestId = state.requestId;
    setBusy(true);
    try {
      const response = await fetch(buildUrl(), {
        method: "GET",
        credentials: "same-origin",
        signal: state.controller.signal,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = repairMojibakePayload(await response.json());
      if (requestId !== state.requestId) return;
      renderFromPayload(payload);
    } catch (error) {
      if (error.name === "AbortError") return;
      console.error("Cannot fetch schedule dashboard", error);
      renderGrid([]);
      setFeedback("Không thể tải dữ liệu lịch học lúc này.", true);
    } finally {
      if (requestId === state.requestId) {
        setBusy(false);
        releaseHydration();
      }
    }
  }

  function updateInputMode() {
    const isPeriodMode = String(el.modalInputMode ? el.modalInputMode.value : "") === "period";
    if (el.modalTimeModeStart) el.modalTimeModeStart.classList.toggle("hidden", isPeriodMode);
    if (el.modalTimeModeEnd) el.modalTimeModeEnd.classList.toggle("hidden", isPeriodMode);
    if (el.modalPeriodModeStart) el.modalPeriodModeStart.classList.toggle("hidden", !isPeriodMode);
    if (el.modalPeriodModeDuration) el.modalPeriodModeDuration.classList.toggle("hidden", !isPeriodMode);
    if (isPeriodMode) {
      clearModalFieldError(el.modalStartTime);
      clearModalFieldError(el.modalEndTime);
    } else {
      clearModalFieldError(el.modalPeriodStart);
      clearModalFieldError(el.modalPeriodDuration);
    }
  }

  function resetModal() {
    state.modalMode = "create";
    state.editingSessionId = 0;
    if (el.modalForm) el.modalForm.reset();
    if (el.modalInputMode) el.modalInputMode.value = "time";
    if (el.modalStartTime) el.modalStartTime.value = "07:00";
    if (el.modalEndTime) el.modalEndTime.value = "08:35";
    if (el.modalPeriodStart) el.modalPeriodStart.value = "1";
    if (el.modalPeriodDuration) el.modalPeriodDuration.value = "2";
    if (el.modalTitle) el.modalTitle.textContent = "Nhập thông tin lớp học";
    if (el.modalSlotHint) el.modalSlotHint.textContent = "Nhập thông tin buổi học theo form.";
    if (el.modalDelete) el.modalDelete.classList.add("hidden");
    setAutoEndDateHint("", false);
    clearAllModalFieldErrors();
    updateInputMode();
  }

  function openClassModal(seed, row) {
    if (!state.canEditTerm) {
      setFeedback(
        state.editBlockReason || "Học kỳ hiện tại chỉ cho phép xem lịch. Không thể chỉnh sửa.",
        false
      );
      return;
    }
    resetModal();

    if (row) {
      state.modalMode = "edit";
      state.editingSessionId = Number.parseInt(row.id, 10) || 0;
      if (el.modalTitle) el.modalTitle.textContent = "Chỉnh sửa buổi học";
      if (el.modalSectionId) el.modalSectionId.value = String(row.section_id || "");
      if (el.modalDayOfWeek) el.modalDayOfWeek.value = String(row.day_of_week || "");
      if (el.modalInputMode) el.modalInputMode.value = (row.start_time && row.end_time) ? "time" : "period";
      if (el.modalStartTime) el.modalStartTime.value = String(row.start_time || "07:00");
      if (el.modalEndTime) el.modalEndTime.value = String(row.end_time || "08:35");
      if (el.modalRoom) el.modalRoom.value = String(row.room || "");
      if (el.modalInstructor) el.modalInstructor.value = String(row.instructor_name || "");
      if (el.modalStartDate) el.modalStartDate.value = String(row.start_date || "");
      if (el.modalEndDate) el.modalEndDate.value = String(row.end_date || "");
      if (el.modalPeriodStart) el.modalPeriodStart.value = String(row.period_start || "1");
      if (el.modalPeriodDuration) {
        const duration = Math.max((Number.parseInt(row.period_end, 10) || 1) - (Number.parseInt(row.period_start, 10) || 1) + 1, 1);
        el.modalPeriodDuration.value = String(duration);
      }
      if (el.modalSlotHint) el.modalSlotHint.textContent = "Đang chỉnh sửa buổi học hiện có.";
      if (el.modalDelete) el.modalDelete.classList.remove("hidden");
    } else if (seed) {
      if (seed.day > 0 && el.modalDayOfWeek) el.modalDayOfWeek.value = String(seed.day);
      if (seed.period > 0 && el.modalPeriodStart) el.modalPeriodStart.value = String(seed.period);
      if (seed.period > 0 && el.modalPeriodDuration) el.modalPeriodDuration.value = "1";
      if (seed.period > 0) {
        const slotRange = String(PERIOD_TIME_RANGES[seed.period - 1] || "");
        if (slotRange) {
          const parts = slotRange.split("-");
          const startTimeText = String(parts[0] || "").trim();
          const endTimeText = String(parts[1] || "").trim();
          if (startTimeText && el.modalStartTime) el.modalStartTime.value = startTimeText;
          if (endTimeText && el.modalEndTime) el.modalEndTime.value = endTimeText;
        }
      }
      if (el.modalSlotHint) {
        const thu = seed.day < 7 ? seed.day + 1 : 8;
        el.modalSlotHint.textContent = "Gợi ý từ ô chọn: Thứ " + thu + " - Tiết " + seed.period;
      }
    }

    if (el.modalSectionId) {
      syncFilterDropdown(el.modalSectionId);
    }
    if (el.modalDayOfWeek) {
      syncFilterDropdown(el.modalDayOfWeek);
    }

    if (el.modalOverlay) {
      el.modalOverlay.classList.remove("opacity-0", "invisible");
      el.modalOverlay.classList.add("opacity-100", "visible");
    }
    if (el.modalPanel) {
      el.modalPanel.classList.remove("scale-95");
      el.modalPanel.classList.add("scale-100");
    }
    document.body.classList.add("overflow-hidden");
    updateInputMode();
    if (!row) autoFillEndDateByTotalPeriods();
  }

  function closeClassModal() {
    if (el.modalOverlay) {
      el.modalOverlay.classList.remove("opacity-100", "visible");
      el.modalOverlay.classList.add("opacity-0", "invisible");
    }
    if (el.modalPanel) {
      el.modalPanel.classList.remove("scale-100");
      el.modalPanel.classList.add("scale-95");
    }
    document.body.classList.remove("overflow-hidden");
  }

  function openHistoryModalBase(subtitle) {
    if (el.historySubtitle) el.historySubtitle.textContent = subtitle || "";
    if (el.historyLoading) el.historyLoading.classList.remove("hidden");
    if (el.historyList) {
      el.historyList.classList.add("hidden");
      el.historyList.replaceChildren();
    }
    if (el.historyEmpty) el.historyEmpty.classList.add("hidden");

    if (el.historyModalOverlay) {
      el.historyModalOverlay.classList.remove("opacity-0", "invisible");
      el.historyModalOverlay.classList.add("opacity-100", "visible");
    }
    if (el.historyModal) {
      el.historyModal.classList.remove("scale-95");
      el.historyModal.classList.add("scale-100");
    }
    document.body.classList.add("overflow-hidden");
  }

  function closeHistoryModal() {
    if (el.historyModalOverlay) {
      el.historyModalOverlay.classList.remove("opacity-100", "visible");
      el.historyModalOverlay.classList.add("opacity-0", "invisible");
    }
    if (el.historyModal) {
      el.historyModal.classList.remove("scale-100");
      el.historyModal.classList.add("scale-95");
    }
    document.body.classList.remove("overflow-hidden");
  }

  function openPublishConfirmModal() {
    if (el.publishConfirmOverlay) {
      el.publishConfirmOverlay.classList.remove("opacity-0", "invisible");
      el.publishConfirmOverlay.classList.add("opacity-100", "visible");
    }
    if (el.publishConfirmModal) {
      el.publishConfirmModal.classList.remove("scale-95");
      el.publishConfirmModal.classList.add("scale-100");
    }
    document.body.classList.add("overflow-hidden");
  }

  function closePublishConfirmModal() {
    if (el.publishConfirmOverlay) {
      el.publishConfirmOverlay.classList.remove("opacity-100", "visible");
      el.publishConfirmOverlay.classList.add("opacity-0", "invisible");
    }
    if (el.publishConfirmModal) {
      el.publishConfirmModal.classList.remove("scale-100");
      el.publishConfirmModal.classList.add("scale-95");
    }
    document.body.classList.remove("overflow-hidden");
  }

  function requestInternalConfirmation(titleText, messageText, confirmText) {
    if (
      !el.publishConfirmOverlay ||
      !el.publishConfirmModal ||
      !el.publishConfirmTitle ||
      !el.publishConfirmMessage ||
      !el.publishConfirmCancel ||
      !el.publishConfirmSubmit
    ) {
      return Promise.resolve(window.confirm(String(messageText || "")));
    }

    el.publishConfirmTitle.textContent = String(titleText || "Xác nhận");
    el.publishConfirmMessage.textContent = String(messageText || "");
    el.publishConfirmSubmit.textContent = String(confirmText || "Xác nhận");
    openPublishConfirmModal();
    return new Promise(function (resolve) {
      let done = false;

      function finish(confirmed) {
        if (done) return;
        done = true;
        closePublishConfirmModal();
        el.publishConfirmCancel.removeEventListener("click", onCancel);
        el.publishConfirmSubmit.removeEventListener("click", onConfirm);
        el.publishConfirmOverlay.removeEventListener("click", onBackdropClick);
        resolve(confirmed);
      }

      function onCancel() {
        finish(false);
      }

      function onConfirm() {
        finish(true);
      }

      function onBackdropClick(event) {
        if (el.publishConfirmModal && !el.publishConfirmModal.contains(event.target)) {
          finish(false);
        }
      }

      el.publishConfirmCancel.addEventListener("click", onCancel);
      el.publishConfirmSubmit.addEventListener("click", onConfirm);
      el.publishConfirmOverlay.addEventListener("click", onBackdropClick);
    });
  }

  function renderHistoryEntries(entries) {
    if (el.historyLoading) el.historyLoading.classList.add("hidden");
    if (!el.historyList || !el.historyEmpty) return;
    const rows = Array.isArray(entries) ? entries : [];
    if (!rows.length) {
      el.historyList.classList.add("hidden");
      el.historyEmpty.classList.remove("hidden");
      return;
    }

    const fragment = document.createDocumentFragment();
    rows.forEach(function (entry) {
      const item = document.createElement("div");
      item.className = "rounded-lg border border-slate-200 dark:border-slate-700 p-3 bg-white dark:bg-slate-900";

      const changes = Array.isArray(entry.changes) ? entry.changes : [];
      const changesHtml = changes.length
        ? changes.map(function (change) {
            return (
              '<li class="text-xs text-slate-600 dark:text-slate-300">' +
              '<span class="font-semibold">' + escapeHtml(change.label || "--") + ":</span> " +
              '<span class="text-slate-500">' + escapeHtml(change.before || "--") + "</span> " +
              '<span class="mx-1">→</span>' +
              '<span class="text-slate-900 dark:text-white font-medium">' + escapeHtml(change.after || "--") + "</span>" +
              "</li>"
            );
          }).join("")
        : '<li class="text-xs text-slate-500">Không có thay đổi chi tiết.</li>';

      const actorName = String(entry.actor_name || "").trim() || "Admin";
      const actorInitial = String(entry.actor_initial || "").trim() || "A";
      const changedAt = String(entry.changed_at_text || "").trim() || "--";
      const actionLabel = String(entry.action_label || "").trim() || "Cập nhật buổi học";
      const note = String(entry.note || "").trim();

      item.innerHTML =
        '<div class="flex items-start justify-between gap-3">' +
          '<div class="flex items-start gap-2">' +
            '<span class="mt-0.5 inline-flex h-6 w-6 items-center justify-center rounded-full bg-blue-100 text-blue-700 text-[11px] font-bold">' + escapeHtml(actorInitial) + "</span>" +
            '<div>' +
              '<p class="text-sm font-semibold text-slate-900 dark:text-white">' + escapeHtml(actionLabel) + "</p>" +
              '<p class="text-[11px] text-slate-500">' + escapeHtml(actorName) + " • " + escapeHtml(changedAt) + "</p>" +
            "</div>" +
          "</div>" +
        "</div>" +
        '<ul class="mt-2 space-y-1">' + changesHtml + "</ul>" +
        (note ? '<p class="mt-2 text-xs italic text-slate-500">' + escapeHtml(note) + "</p>" : "");

      fragment.appendChild(item);
    });

    el.historyList.replaceChildren(fragment);
    el.historyList.classList.remove("hidden");
    el.historyEmpty.classList.add("hidden");
  }

  async function openScheduleHistory(sectionId, row) {
    const normalizedSectionId = Number.parseInt(sectionId, 10) || 0;
    if (normalizedSectionId <= 0 || !historyEndpoint) return;
    const subtitle = [row && row.class_code, row && row.subject_name].filter(Boolean).join(" • ");
    openHistoryModalBase(subtitle);

    state.historyRequestId += 1;
    const requestId = state.historyRequestId;
    try {
      const url = new URL(historyEndpoint, window.location.origin);
      url.searchParams.set("section_id", String(normalizedSectionId));
      const response = await fetch(url.toString(), {
        method: "GET",
        credentials: "same-origin",
        headers: { Accept: "application/json" },
      });
      const data = repairMojibakePayload(await response.json().catch(function () { return {}; }));
      if (requestId !== state.historyRequestId) return;
      if (!response.ok) throw new Error(data.error || "Không thể tải lịch sử cập nhật.");

      const section = data && data.section ? data.section : null;
      if (section && el.historySubtitle) {
        const sub = [section.class_code, section.subject_name].filter(Boolean).map(repairMojibakeText).join(" • ");
        el.historySubtitle.textContent = sub || subtitle || "";
      }
      renderHistoryEntries(data.entries || []);
    } catch (error) {
      if (requestId !== state.historyRequestId) return;
      if (el.historyLoading) {
        el.historyLoading.classList.remove("hidden");
        el.historyLoading.textContent = repairMojibakeText(error.message || "Không thể tải lịch sử cập nhật.");
      }
      if (el.historyList) el.historyList.classList.add("hidden");
      if (el.historyEmpty) el.historyEmpty.classList.add("hidden");
    }
  }

  function findRowBySessionId(sessionId) {
    const rows = (state.payload && state.payload.rows) || [];
    const normalized = Number.parseInt(sessionId, 10) || 0;
    return rows.find(function (row) {
      return (Number.parseInt(row.id, 10) || 0) === normalized;
    }) || null;
  }

  async function saveSession(event) {
    event.preventDefault();
    if (!saveSessionEndpoint) return;
    const formValid = validateModalForm();
    if (!formValid) return;
    const usePeriodMode = String(el.modalInputMode ? el.modalInputMode.value : "") === "period";
    const payload = {
      section_id: Number.parseInt(el.modalSectionId ? el.modalSectionId.value : "", 10) || 0,
      day_of_week: Number.parseInt(el.modalDayOfWeek ? el.modalDayOfWeek.value : "", 10) || 0,
      cohort: String(el.classCode ? el.classCode.value : "").trim(),
      room: String(el.modalRoom ? el.modalRoom.value : "").trim(),
      instructor_name: String(el.modalInstructor ? el.modalInstructor.value : "").trim(),
      start_date: String(el.modalStartDate ? el.modalStartDate.value : "").trim(),
      end_date: String(el.modalEndDate ? el.modalEndDate.value : "").trim(),
      use_period_mode: usePeriodMode,
      start_time: String(el.modalStartTime ? el.modalStartTime.value : "").trim(),
      end_time: String(el.modalEndTime ? el.modalEndTime.value : "").trim(),
      period_start: Number.parseInt(el.modalPeriodStart ? el.modalPeriodStart.value : "", 10) || 0,
      period_duration: Number.parseInt(el.modalPeriodDuration ? el.modalPeriodDuration.value : "", 10) || 0,
    };

    const isEdit = state.modalMode === "edit" && state.editingSessionId > 0;
    if (isEdit) payload.session_id = state.editingSessionId;

    const submitBtn = document.getElementById("scheduleClassModalSave");
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.classList.add("opacity-70", "cursor-not-allowed");
    }
    try {
      const response = await fetch(saveSessionEndpoint, {
        method: isEdit ? "PUT" : "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      const data = repairMojibakePayload(await response.json().catch(function () { return {}; }));
      if (!response.ok) {
        if (data && data.conflict_debug) {
          try {
            console.error("Schedule conflict debug", data.conflict_debug);
          } catch (_error) {}
        }
        throw new Error(data.error || "Không thể lưu buổi học.");
      }
      closeClassModal();
      const baseMessage = data.message || (isEdit ? "Đã cập nhật buổi học." : "Đã lưu buổi học.");
      const message = state.requiresRepublishNotice
        ? (baseMessage + " Vui lòng công bố lại thời khóa biểu.")
        : baseMessage;
      setFeedback(message, false);
      await fetchDashboard();
    } catch (error) {
      window.alert(repairMojibakeText(error.message || "Không thể lưu buổi học."));
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.classList.remove("opacity-70", "cursor-not-allowed");
      }
    }
  }

  async function deleteSession(sessionId) {
    const normalizedId = Number.parseInt(sessionId, 10) || 0;
    if (normalizedId <= 0 || !saveSessionEndpoint) return false;
    const confirmed = window.confirm("Bạn muốn xóa buổi học này?");
    if (!confirmed) return false;

    try {
      const response = await fetch(saveSessionEndpoint, {
        method: "DELETE",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify({
          session_id: normalizedId,
          cohort: String(el.classCode ? el.classCode.value : "").trim(),
        }),
      });
      const data = repairMojibakePayload(await response.json().catch(function () { return {}; }));
      if (!response.ok) throw new Error(data.error || "Không thể xóa buổi học.");
      setFeedback(data.message || "Đã xóa buổi học.", false);
      await fetchDashboard();
      return true;
    } catch (error) {
      window.alert(repairMojibakeText(error.message || "Không thể xóa buổi học."));
      return false;
    }
  }

  async function publishSchedule() {
    if (state.publicationActionLocked) {
      window.alert(state.publicationActionLockedReason || "Không thể cập nhật công bố lịch học ở thời điểm hiện tại.");
      return;
    }
    if (state.publicationStatus === "published") {
      const confirmedReopen = await requestInternalConfirmation(
        "Xác nhận mở lại chỉnh sửa",
        "Mở lại chỉnh sửa thời khóa biểu đã công bố? Sau khi chỉnh sửa, vui lòng công bố lại."
      );
      if (!confirmedReopen) return;
      await revertPublishedScheduleToDraft();
      return;
    }

    if (!publicationEndpoint) return;
    const academicYear = String(el.academicYear ? el.academicYear.value : "").trim();
    const semester = Number.parseInt(el.semester ? el.semester.value : "", 10) || 0;
    const cohort = String(el.classCode ? el.classCode.value : "").trim();
    if (!academicYear || semester <= 0) {
      window.alert("Vui lòng chọn đúng năm học và học kỳ trước khi công bố.");
      return;
    }
    const confirmed = await requestInternalConfirmation(
      "Xác nhận công bố",
      "Công bố thời khóa biểu học kỳ này? Sau khi công bố sẽ không thể chỉnh sửa.",
      "Công bố"
    );
    if (!confirmed) return;

    try {
      const response = await fetch(publicationEndpoint, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          Accept: "application/json",
        },
        body: JSON.stringify({ academic_year: academicYear, semester: semester, cohort: cohort }),
      });
      const data = repairMojibakePayload(await response.json().catch(function () { return {}; }));
      if (!response.ok) throw new Error(data.error || "Không thể công bố thời khóa biểu.");
      setFeedback(data.message || "Đã công bố thời khóa biểu.", false);
      await fetchDashboard();
    } catch (error) {
      window.alert(repairMojibakeText(error.message || "Không thể công bố thời khóa biểu."));
    }
  }

  function bindEvents() {
    [el.academicYear, el.semester, el.classCode, el.major].forEach(function (node) {
      if (!node) return;
      node.addEventListener("change", function () {
        persistFilters();
        fetchDashboard();
      });
    });

    if (el.modalInputMode) {
      el.modalInputMode.addEventListener("change", function () {
        updateInputMode();
      });
    }
    [el.modalSectionId, el.modalDayOfWeek, el.modalStartDate].forEach(function (node) {
      if (!node) return;
      node.addEventListener("change", autoFillEndDateByTotalPeriods);
    });
    if (el.addSessionButton) {
      el.addSessionButton.addEventListener("click", function () {
        openClassModal(null, null);
      });
    }
    if (el.gridBody) {
      el.gridBody.addEventListener("click", function (event) {
        const historyButton = event.target.closest(".schedule-history-btn");
        if (historyButton) {
          event.preventDefault();
          event.stopPropagation();
          const sectionId = Number.parseInt(historyButton.dataset.sectionId || "0", 10) || 0;
          const row = ((state.payload && state.payload.rows) || []).find(function (item) {
            return (Number.parseInt(item.section_id, 10) || 0) === sectionId;
          }) || null;
          openScheduleHistory(sectionId, row);
          return;
        }

        const editButton = event.target.closest(".schedule-edit-btn");
        if (editButton) {
          event.preventDefault();
          event.stopPropagation();
          const row = findRowBySessionId(editButton.dataset.sessionId || "");
          if (!row) return;
          (async function () {
            const canProceed = await ensureEditableForSessionEdit();
            if (!canProceed) return;
            openClassModal(null, row);
          })();
          return;
        }

        const card = event.target.closest(".schedule-class-card");
        if (card) {
          event.preventDefault();
          event.stopPropagation();
          const row = findRowBySessionId(card.dataset.sessionId || "");
          if (!row) return;
          (async function () {
            const canProceed = await ensureEditableForSessionEdit();
            if (!canProceed) return;
            openClassModal(null, row);
          })();
          return;
        }

        const cell = event.target.closest(".schedule-cell");
        if (!cell) return;
        const day = Number.parseInt(cell.dataset.day || "0", 10) || 0;
        const period = Number.parseInt(cell.dataset.period || "0", 10) || 0;
        openClassModal({ day: day, period: period }, null);
      });
    }
    if (el.modalClose) el.modalClose.addEventListener("click", closeClassModal);
    if (el.modalCancel) el.modalCancel.addEventListener("click", closeClassModal);
    if (el.modalOverlay) {
      el.modalOverlay.addEventListener("click", function (event) {
        if (el.modalPanel && !el.modalPanel.contains(event.target)) closeClassModal();
      });
    }
    if (el.modalForm) el.modalForm.addEventListener("submit", saveSession);
    if (el.modalRoom) {
      el.modalRoom.addEventListener("change", function () {
        const roomValue = String(el.modalRoom.value || "").trim();
        if (!roomValue) {
          clearModalFieldError(el.modalRoom);
          return;
        }
        const normalizedRoomKey = roomValue.toUpperCase();
        if (VALID_ROOM_MAP.has(normalizedRoomKey)) {
          clearModalFieldError(el.modalRoom);
        }
        normalizeRoomInputValue();
      });
    }
    if (el.modalInstructor) {
      el.modalInstructor.addEventListener("change", function () {
        const instructorValue = String(el.modalInstructor.value || "").trim();
        if (!instructorValue) {
          clearModalFieldError(el.modalInstructor);
          return;
        }
        const normalizedInstructorKey = instructorValue.toUpperCase();
        if (VALID_INSTRUCTOR_MAP.has(normalizedInstructorKey)) {
          clearModalFieldError(el.modalInstructor);
        }
        normalizeInstructorInputValue();
      });
    }
    if (el.modalDelete) {
      el.modalDelete.addEventListener("click", async function () {
        if (!(state.modalMode === "edit" && state.editingSessionId > 0)) return;
        const deleted = await deleteSession(state.editingSessionId);
        if (deleted) closeClassModal();
      });
    }
    if (el.publishButton) {
      el.publishButton.addEventListener("click", publishSchedule);
    }
    if (el.historyModalClose) el.historyModalClose.addEventListener("click", closeHistoryModal);
    if (el.historyModalCloseBtn) el.historyModalCloseBtn.addEventListener("click", closeHistoryModal);
    if (el.historyModalOverlay) {
      el.historyModalOverlay.addEventListener("click", function (event) {
        if (el.historyModal && !el.historyModal.contains(event.target)) closeHistoryModal();
      });
    }
    document.addEventListener("click", function (event) {
      const target = event.target;
      if (!target || !target.closest || target.closest(".schedule-filter-dropdown")) return;
      closeAllFilterDropdowns();
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        closeAllFilterDropdowns();
        closeClassModal();
        closeHistoryModal();
      }
    });
  }

  renderGrid([]);
  initAllFilterDropdowns();
  bindEvents();
  fetchDashboard();
});









