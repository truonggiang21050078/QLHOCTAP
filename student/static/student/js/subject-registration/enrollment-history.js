document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const dashboardApi = body.dataset.enrollmentHistoryDashboardApi || "";
  const backFallbackUrl = body.dataset.enrollmentHistoryBackFallbackUrl || "/student/subject-registration/";

  const backButton = document.getElementById("enrollmentHistoryBackButton");
  const academicYearFilter = document.getElementById("enrollmentHistoryAcademicYearFilter");
  const semesterFilter = document.getElementById("enrollmentHistorySemesterFilter");
  const academicYearBtn = document.getElementById("enrollmentHistoryAcademicYearBtn");
  const academicYearText = document.getElementById("enrollmentHistoryAcademicYearText");
  const academicYearArrow = document.getElementById("enrollmentHistoryAcademicYearArrow");
  const academicYearMenu = document.getElementById("enrollmentHistoryAcademicYearMenu");
  const semesterBtn = document.getElementById("enrollmentHistorySemesterBtn");
  const semesterText = document.getElementById("enrollmentHistorySemesterText");
  const semesterArrow = document.getElementById("enrollmentHistorySemesterArrow");
  const semesterMenu = document.getElementById("enrollmentHistorySemesterMenu");
  const tableBody = document.getElementById("enrollmentHistoryTableBody");

  let dashboardState = null;
  let expandedRegistrationId = null;

  async function readJsonSafe(response) {
    try {
      return await response.json();
    } catch (_error) {
      return {};
    }
  }

  function statusClass(status) {
    if (status === "confirmed") return "status-confirmed";
    if (status === "cancelled") return "status-cancelled";
    return "status-pending";
  }

  function normalizeAcademicYear(value) {
    return String(value || "").trim();
  }

  function normalizeSemester(value) {
    return String(value || "")
      .trim()
      .replace(/[^\d]/g, "");
  }

  function syncSelectOptions(selectEl, options, selectedValue, allLabel, formatter) {
    if (!selectEl) return;
    const values = Array.isArray(options) ? options : [];
    const normalizedSelected = String(selectedValue || "").trim();
    const fragment = document.createDocumentFragment();

    const allOption = document.createElement("option");
    allOption.value = "";
    allOption.textContent = allLabel;
    fragment.appendChild(allOption);

    values.forEach(function (item) {
      const value = String(item || "").trim();
      if (!value) return;
      const option = document.createElement("option");
      option.value = value;
      option.textContent = formatter ? formatter(value) : value;
      fragment.appendChild(option);
    });

    selectEl.replaceChildren(fragment);
    const hasSelected = values.some(function (item) {
      return String(item || "").trim() === normalizedSelected;
    });
    selectEl.value = hasSelected ? normalizedSelected : "";
  }

  function syncFilters(filters) {
    const payloadFilters = filters || {};
    const academicYears = Array.isArray(payloadFilters.academic_years) ? payloadFilters.academic_years : [];
    const semesters = Array.isArray(payloadFilters.semesters) ? payloadFilters.semesters : [];
    const selectedYear = normalizeAcademicYear(payloadFilters.academic_year);
    const selectedSemester = normalizeSemester(payloadFilters.semester);

    syncSelectOptions(academicYearFilter, academicYears, selectedYear, "Tất cả năm học", function (value) {
      return value;
    });
    syncSelectOptions(semesterFilter, semesters, selectedSemester, "Tất cả học kỳ", function (value) {
      return "Học kỳ " + value;
    });
    renderCustomDropdowns();
  }

  function closeMenus() {
    if (academicYearMenu) academicYearMenu.classList.add("hidden");
    if (semesterMenu) semesterMenu.classList.add("hidden");
    if (academicYearArrow) academicYearArrow.style.transform = "rotate(0deg)";
    if (semesterArrow) semesterArrow.style.transform = "rotate(0deg)";
  }

  function toggleMenu(menu, arrow) {
    if (!menu) return;
    const willOpen = menu.classList.contains("hidden");
    closeMenus();
    if (willOpen) {
      menu.classList.remove("hidden");
      if (arrow) arrow.style.transform = "rotate(180deg)";
    }
  }

  function createDropdownItem(label, onSelect, selected) {
    const li = document.createElement("li");
    li.className = [
      "px-4 py-2 rounded-xl text-sm leading-tight whitespace-nowrap cursor-pointer transition-colors",
      selected
        ? "bg-[#eaf3ff] text-primary font-semibold"
        : "text-[#0f172a] hover:bg-slate-100 font-medium",
    ].join(" ");
    li.textContent = label;
    li.addEventListener("click", function () {
      closeMenus();
      onSelect();
    });
    return li;
  }

  function buildMenuFromSelect(selectEl, menuEl, formatter) {
    if (!selectEl || !menuEl) return;
    const fragment = document.createDocumentFragment();
    const selectedValue = String(selectEl.value || "");
    Array.from(selectEl.options || []).forEach(function (option) {
      const value = String(option.value || "");
      const label = formatter ? formatter(option.textContent || "", value) : String(option.textContent || "");
      fragment.appendChild(
        createDropdownItem(
          label,
          function () {
            selectEl.value = value;
            renderCustomDropdowns();
            loadDashboard({});
          },
          value === selectedValue
        )
      );
    });
    menuEl.replaceChildren(fragment);
  }

  function renderCustomDropdowns() {
    if (academicYearText && academicYearFilter) {
      const selectedLabel =
        academicYearFilter.selectedOptions && academicYearFilter.selectedOptions[0]
          ? String(academicYearFilter.selectedOptions[0].textContent || "Tất cả năm học")
          : "Tất cả năm học";
      academicYearText.textContent = selectedLabel;
      academicYearText.classList.add("text-primary", "font-semibold");
    }
    if (semesterText && semesterFilter) {
      const selectedLabel =
        semesterFilter.selectedOptions && semesterFilter.selectedOptions[0]
          ? String(semesterFilter.selectedOptions[0].textContent || "Tất cả học kỳ")
          : "Tất cả học kỳ";
      semesterText.textContent = selectedLabel;
      semesterText.classList.add("text-primary", "font-semibold");
    }

    buildMenuFromSelect(academicYearFilter, academicYearMenu);
    buildMenuFromSelect(semesterFilter, semesterMenu);
  }

  function getFilters() {
    const selectedYearOption =
      academicYearFilter && academicYearFilter.selectedOptions ? academicYearFilter.selectedOptions[0] : null;
    const selectedSemesterOption =
      semesterFilter && semesterFilter.selectedOptions ? semesterFilter.selectedOptions[0] : null;

    const academicYear =
      selectedYearOption && selectedYearOption.hidden
        ? ""
        : academicYearFilter
          ? String(academicYearFilter.value || "").trim()
          : "";
    const semester =
      selectedSemesterOption && selectedSemesterOption.hidden
        ? ""
        : normalizeSemester(semesterFilter ? semesterFilter.value : "");
    return { academic_year: academicYear, semester: semester };
  }

  function createDetailsContent(details) {
    const items = Array.isArray(details) ? details : [];
    const wrapper = document.createElement("div");
    wrapper.className = "space-y-2";

    const title = document.createElement("p");
    title.className = "text-xs font-bold uppercase tracking-wider text-[#617289] dark:text-[#97a5b6]";
    title.textContent = "Danh sách môn học trong giao dịch";
    wrapper.appendChild(title);

    if (!items.length) {
      const empty = document.createElement("p");
      empty.className = "text-sm text-[#617289]";
      empty.textContent = "Không có môn học trong đợt đăng ký này.";
      wrapper.appendChild(empty);
      return wrapper;
    }

    const list = document.createElement("div");
    list.className = "grid grid-cols-1 gap-2";
    items.forEach(function (item) {
      const row = document.createElement("div");
      row.className =
        "bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2";
      row.innerHTML = `
        <div class="min-w-0">
          <p class="text-sm font-bold break-words">${item.subject_name || "--"}</p>
          <p class="mt-1 text-xs text-[#617289]">
            ${item.subject_code || "--"} • Nhóm lớp: ${item.class_code || "--"} • ${item.credits || 0} tín chỉ
          </p>
        </div>
        <div class="shrink-0 text-left sm:text-right">
          <p class="text-sm font-bold text-primary">${item.fee_text || "0đ"}</p>
          <p class="text-[10px] uppercase font-bold text-[#617289]">${item.transition_text || "Đã đăng ký"}</p>
        </div>`;
      list.appendChild(row);
    });
    wrapper.appendChild(list);
    return wrapper;
  }

  function renderHistoryRows(rows) {
    if (!tableBody) return;
    const items = Array.isArray(rows) ? rows : [];
    const fragment = document.createDocumentFragment();
    const selectedRegistrationId = Number(expandedRegistrationId || 0);
    const selectedDetails = Array.isArray(dashboardState?.details) ? dashboardState.details : [];

    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 7;
      td.className = "px-6 py-8 text-sm text-center text-[#617289]";
      td.textContent = "Chưa có lịch sử đăng ký môn học.";
      tr.appendChild(td);
      fragment.appendChild(tr);
    } else {
      items.forEach(function (item) {
        const isSelected = item.id === selectedRegistrationId;
        const tr = document.createElement("tr");
        tr.className = "hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors cursor-pointer";
        if (isSelected) {
          tr.classList.add("bg-blue-50/50", "dark:bg-blue-900/10", "border-l-4", "border-l-primary");
        }
        tr.innerHTML = `
          <td class="px-6 py-5 font-mono text-sm font-bold ${isSelected ? "text-primary" : ""}">
            ${item.transaction_code || "--"}
          </td>
          <td class="px-6 py-5 text-sm">
            <div>${item.created_at_text || "--"}</div>
            <div class="mt-1 text-xs text-[#617289]">${item.term_label || "--"}</div>
            <div class="mt-1 text-[11px] text-emerald-700 dark:text-emerald-300">${item.workflow_text || ""}</div>
            ${item.approved_at_text ? `<div class="mt-1 text-[10px] text-[#617289]">Duyệt mở lớp: ${item.approved_at_text}</div>` : ""}
          </td>
          <td class="px-6 py-5 text-sm text-center">${item.total_subjects || 0}</td>
          <td class="px-6 py-5 text-sm text-center font-bold">${item.total_credits || 0}</td>
          <td class="px-6 py-5 text-sm font-bold">${item.tuition_amount_text || "0đ"}</td>
          <td class="px-6 py-5">
            <span class="px-3 py-1 rounded-full text-[11px] font-bold uppercase ${statusClass(item.status)}">${item.status_label || "--"}</span>
          </td>
          <td class="px-6 py-5 text-right">
            <div class="flex justify-end gap-2 opacity-40">
              <span class="p-2"><span class="material-symbols-outlined text-xl">receipt_long</span></span>
              <span class="p-2"><span class="material-symbols-outlined text-xl">print</span></span>
            </div>
          </td>`;
        tr.addEventListener("click", function () {
          if (selectedRegistrationId > 0 && item.id === selectedRegistrationId) {
            expandedRegistrationId = 0;
            renderHistoryRows(dashboardState?.history || []);
            return;
          }
          loadDashboard({ registration_id: item.id });
        });
        fragment.appendChild(tr);

        if (isSelected) {
          const detailTr = document.createElement("tr");
          detailTr.className = "bg-slate-50/70 dark:bg-slate-800/30";
          const detailTd = document.createElement("td");
          detailTd.colSpan = 7;
          detailTd.className = "px-6 py-4";
          detailTd.appendChild(createDetailsContent(selectedDetails));
          detailTr.appendChild(detailTd);
          fragment.appendChild(detailTr);
        }
      });
    }

    tableBody.replaceChildren(fragment);
  }

  function renderAll(payload) {
    dashboardState = payload || {};
    const payloadSelectedId = Number((dashboardState.selected_registration || {}).id || 0);
    const historyItems = Array.isArray(dashboardState.history) ? dashboardState.history : [];
    const hasExpandedInHistory = historyItems.some(function (item) {
      return Number(item.id || 0) === Number(expandedRegistrationId || 0);
    });
    if (expandedRegistrationId === null || (!hasExpandedInHistory && payloadSelectedId > 0)) {
      expandedRegistrationId = payloadSelectedId;
    }
    syncFilters(dashboardState.filters || {});
    renderHistoryRows(historyItems);
  }

  async function loadDashboard(extraParams) {
    if (!dashboardApi) return;
    const url = new URL(dashboardApi, window.location.origin);
    const filters = getFilters();
    if (filters.academic_year) url.searchParams.set("academic_year", filters.academic_year);
    if (filters.semester) url.searchParams.set("semester", filters.semester);
    if (extraParams && extraParams.registration_id) {
      url.searchParams.set("registration_id", String(extraParams.registration_id));
    }

    try {
      const response = await fetch(url.toString(), {
        method: "GET",
        headers: { Accept: "application/json" },
        credentials: "same-origin",
      });
      const data = await readJsonSafe(response);
      if (!response.ok) throw new Error(data.error || "Không thể tải lịch sử đăng ký.");
      renderAll(data);
    } catch (error) {
      window.alert(error.message || "Không thể tải lịch sử đăng ký.");
    }
  }

  if (backButton) {
    backButton.addEventListener("click", function () {
      if (window.history.length > 1) {
        window.history.back();
      } else {
        window.location.href = backFallbackUrl;
      }
    });
  }

  if (academicYearBtn) {
    academicYearBtn.addEventListener("pointerdown", function (event) {
      event.preventDefault();
      event.stopPropagation();
      toggleMenu(academicYearMenu, academicYearArrow);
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
    if (academicYearBtn && academicYearBtn.contains(event.target)) return;
    if (semesterBtn && semesterBtn.contains(event.target)) return;
    closeMenus();
  });

  loadDashboard({});
});
