document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const endpoint = body.dataset.trainProgramDashboardApi || "";
  const pageStorageKey = "student-train-program-major-filter-v1";
  const scrollStorageKey = "student-train-program-scroll-v1";
  const currentPath = window.location.pathname;

  const el = {
    studentName: document.getElementById("trainProgramStudentName"),
    studentCode: document.getElementById("trainProgramStudentCode"),
    metaLabel: document.getElementById("trainProgramMetaLabel"),
    progressCard: document.getElementById("trainProgramProgressCard"),
    completedCredits: document.getElementById("trainProgramCompletedCredits"),
    requiredCredits: document.getElementById("trainProgramRequiredCredits"),
    progressBar: document.getElementById("trainProgramProgressBar"),
    progressText: document.getElementById("trainProgramProgressText"),
    remainingText: document.getElementById("trainProgramRemainingText"),
    sectionsWrap: document.getElementById("trainProgramSections"),
    footerHeadline: document.getElementById("footerRemainingHeadline"),
    footerDescription: document.getElementById("footerRemainingDescription"),
    majorBtn: document.getElementById("majorBtn"),
    majorText: document.getElementById("majorText"),
    majorArrow: document.getElementById("majorArrow"),
    majorMenu: document.getElementById("majorMenu"),
    filterBtn: document.getElementById("filterBtn"),
    filterDropdown: document.getElementById("filterDropdown"),
    filterArrow: document.getElementById("filterArrow"),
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
    selectedMajor: "",
    collapsedGroups: {},
    collapsedSpecializationGroups: {},
    collapsedSections: {
      dai_cuong: false,
      co_so_nganh: false,
      chuyen_nganh: false,
    },
    restoredScrollTop: null,
  };

  if ("scrollRestoration" in window.history) {
    window.history.scrollRestoration = "manual";
  }

  const scrollContainer =
    document.getElementById("mainContent") ||
    document.querySelector("main.flex-1.min-w-0.overflow-y-auto") ||
    document.querySelector("main");

  function getScrollTop() {
    if (!scrollContainer) return 0;
    return Number(scrollContainer.scrollTop || 0);
  }

  function applyScrollTop(nextTop) {
    if (!scrollContainer) return;
    const safeTop = Number.isFinite(nextTop) && nextTop >= 0 ? nextTop : 0;
    scrollContainer.scrollTop = safeTop;
  }

  function saveScrollPosition() {
    try {
      window.sessionStorage.setItem(
        scrollStorageKey,
        JSON.stringify({
          path: currentPath,
          top: getScrollTop(),
        }),
      );
    } catch (_error) {}
  }

  function restoreScrollPosition() {
    let raw = "";
    try {
      raw = window.sessionStorage.getItem(scrollStorageKey) || "";
    } catch (_error) {
      raw = "";
    }
    if (!raw) return;

    let parsed = null;
    try {
      parsed = JSON.parse(raw);
    } catch (_error) {
      parsed = null;
    }
    if (!parsed || String(parsed.path || "") !== currentPath) return;
    const top = Number(parsed.top);
    if (!Number.isFinite(top) || top < 0) return;
    state.restoredScrollTop = top;
    applyScrollTop(top);
    window.requestAnimationFrame(function () {
      applyScrollTop(top);
      window.requestAnimationFrame(function () {
        applyScrollTop(top);
      });
    });
  }

  function readPersistedState() {
    try {
      const raw = window.sessionStorage.getItem(pageStorageKey);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") return null;
      if (String(parsed.path || "") !== currentPath) return null;
      return parsed;
    } catch (_error) {
      return null;
    }
  }

  function persistState() {
    try {
      window.sessionStorage.setItem(
        pageStorageKey,
        JSON.stringify({
          path: currentPath,
          selectedMajor: String(state.selectedMajor || ""),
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
    document.documentElement.classList.remove("train-program-hydrating");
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
    return text.replace(/[–—]/g, "-").replace(/\s*-\s*/g, " - ");
  }

  function setBusy(isBusy) {
    if (el.sectionsWrap) {
      el.sectionsWrap.dataset.busy = isBusy ? "true" : "false";
    }
    if (el.majorBtn) {
      el.majorBtn.disabled = Boolean(isBusy);
      el.majorBtn.classList.toggle("opacity-70", Boolean(isBusy));
      el.majorBtn.classList.toggle("cursor-not-allowed", Boolean(isBusy));
    }
  }

  function buildGroupKey(sectionKey, group, groupIndex) {
    return [
      String(sectionKey || ""),
      String(group.group_type || ""),
      String(group.title || ""),
      String(group.required_credits || 0),
      String(group.actual_credits || 0),
      String(groupIndex || 0),
    ].join("::");
  }

  function isGroupCollapsed(groupKey) {
    return Boolean(state.collapsedGroups[String(groupKey || "")]);
  }

  function buildSpecializationGroupKey(groupKey, specializationIndex) {
    return [String(groupKey || ""), String(specializationIndex || 0)].join("::");
  }

  function isSpecializationGroupCollapsed(specializationGroupKey) {
    return Boolean(state.collapsedSpecializationGroups[String(specializationGroupKey || "")]);
  }

  function applyGroupCollapseState(scope) {
    const root = scope || document;
    const groupNodes = root.querySelectorAll("[data-train-program-group]");
    groupNodes.forEach(function (groupNode) {
      const groupKey = String(groupNode.dataset.groupKey || "");
      const collapsed = isGroupCollapsed(groupKey);
      const body = groupNode.querySelector("[data-train-program-group-body]");
      const icon = groupNode.querySelector("[data-train-program-group-icon]");
      if (body) {
        body.classList.toggle("hidden", collapsed);
      }
      if (icon) {
        icon.classList.toggle("rotate-180", !collapsed);
      }
    });
  }

  function applySpecializationCollapseState(scope) {
    const root = scope || document;
    const nodes = root.querySelectorAll("[data-specialization-group]");
    nodes.forEach(function (node) {
      const specializationGroupKey = String(node.dataset.specializationGroupKey || "");
      const collapsed = isSpecializationGroupCollapsed(specializationGroupKey);
      const body = node.querySelector("[data-specialization-group-body]");
      const icon = node.querySelector("[data-specialization-group-icon]");
      if (body) {
        body.classList.toggle("hidden", collapsed);
      }
      if (icon) {
        icon.classList.toggle("rotate-180", !collapsed);
      }
    });
  }

  function buildDashboardUrl() {
    const url = new URL(endpoint, window.location.origin);
    if (state.selectedMajor) {
      url.searchParams.set("major", state.selectedMajor);
    }
    return url.toString();
  }

  function renderProfile(payload) {
    const profile = (payload && payload.profile) || {};
    if (el.studentName) {
      el.studentName.textContent = String(profile.full_name || "Sinh viên");
    }
    if (el.studentCode) {
      el.studentCode.textContent = "MSSV: " + String(profile.student_code || "--");
    }
  }

  function renderMeta(payload) {
    const program = (payload && payload.program) || {};
    const profile = (payload && payload.profile) || {};
    if (!el.metaLabel) return;
    const academicYear = formatAcademicYear(program.academic_year || "");
    const headerMajor = String(profile.header_major || program.major || "--");
    el.metaLabel.textContent =
      "Chuyên ngành: " +
      headerMajor +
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
      if (remaining <= 0) {
        el.footerDescription.textContent =
          "Bạn đã hoàn thành đủ số tín chỉ theo khung chương trình. Tiếp tục theo dõi điều kiện tốt nghiệp để hoàn tất hồ sơ đúng hạn.";
      } else {
        el.footerDescription.textContent =
          "Hãy kiểm tra các môn học bắt buộc còn thiếu và xây dựng kế hoạch học kỳ tiếp theo để đảm bảo tiến độ tốt nghiệp đúng hạn.";
      }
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

  function groupSummaryHtml(group) {
    const groupType = String(group.group_type || "");
    if (groupType === "elective_group" || groupType === "mandatory_group") {
      return (
        "Đạt tối thiểu " +
        String(group.required_credits || 0) +
        " TC • " +
        String((group.courses || []).length) +
        " môn / " +
        String(group.actual_credits || 0) +
        " TC"
      );
    }
    return (
      String((group.courses || []).length) +
      " môn / " +
      String(group.actual_credits || 0) +
      " TC"
    );
  }

  function groupBadgeClass(groupType) {
    if (groupType === "mandatory_group") {
      return "bg-slate-100 text-slate-700 dark:bg-[#2d3748] dark:text-slate-200";
    }
    if (groupType === "mandatory") {
      return "bg-slate-100 text-slate-700 dark:bg-[#2d3748] dark:text-slate-200";
    }
    if (groupType === "ungrouped_elective") {
      return "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300";
    }
    return "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300";
  }

  function specializationSectionHtml(section, sectionKey, groupKey, specializationIndex) {
    const courses = Array.isArray(section.courses) ? section.courses : [];
    const specializationGroupKey = buildSpecializationGroupKey(groupKey, specializationIndex);
    return (
      '<div class="rounded-lg border border-[#eef2f6] dark:border-[#2d3748] p-3" data-specialization-group data-specialization-group-key="' +
      escapeHtml(specializationGroupKey) +
      '">' +
      '<div class="mb-2 flex flex-wrap items-center justify-between gap-2">' +
      '<div class="min-w-0">' +
      '<p class="text-sm font-semibold truncate">' +
      escapeHtml(section.title || "Chuyên ngành") +
      "</p>" +
      "</div>" +
      '<div class="flex items-center gap-2 shrink-0">' +
      '<span class="text-xs text-[#617289] dark:text-[#97a5b6]">' +
      String(courses.length) +
      " môn / " +
      String(section.actual_credits || 0) +
      " TC" +
      "</span>" +
      '<button type="button" class="inline-flex size-7 shrink-0 items-center justify-center rounded-md border border-[#dbe0e6] bg-white text-[#617289] transition-colors hover:bg-[#f8fafc] dark:border-[#2d3748] dark:bg-[#111827] dark:text-[#97a5b6] dark:hover:bg-[#1f2937]" aria-label="Mở rộng hoặc thu gọn chuyên ngành" data-specialization-toggle data-specialization-group-key="' +
      escapeHtml(specializationGroupKey) +
      '">' +
      '<span class="material-icons text-lg transition-transform duration-200" data-specialization-group-icon>expand_more</span>' +
      "</button>" +
      "</div>" +
      "</div>" +
      '<div data-specialization-group-body>' +
      (courses.length
        ? '<div class="grid gap-3">' +
          courses
            .map(function (course) {
              return courseItemHtml(course, sectionKey);
            })
            .join("") +
          "</div>"
        : '<div class="text-xs text-[#617289] dark:text-[#97a5b6]">Chưa có môn học trong chuyên ngành này.</div>') +
      "</div>" +
      "</div>"
    );
  }

  function renderGroupBlock(group, sectionKey, groupIndex) {
    const courses = Array.isArray(group.courses) ? group.courses : [];
    const specializationSections = Array.isArray(group.specialization_sections)
      ? group.specialization_sections
      : [];
    const groupKey = buildGroupKey(sectionKey, group, groupIndex);
    return (
      '<div class="train-program-group rounded-xl border border-[#f0f2f4] dark:border-[#2d3748] bg-white dark:bg-[#1a202c] overflow-hidden" data-train-program-group data-group-key="' +
      escapeHtml(groupKey) +
      '">' +
      '<div class="train-program-group__header flex items-start gap-3 border-b border-[#f0f2f4] dark:border-[#2d3748] px-4 py-3">' +
      '<div class="min-w-0 flex-1">' +
      '<div class="flex flex-wrap items-center gap-2">' +
      '<span class="inline-flex items-center rounded-full px-2.5 py-1 text-[11px] font-bold uppercase ' +
      groupBadgeClass(group.group_type) +
      '">' +
      escapeHtml(group.title || "Nhóm môn học") +
      "</span>" +
      "</div>" +
      '<p class="mt-1 text-xs text-[#617289] dark:text-[#97a5b6]">' +
      escapeHtml(groupSummaryHtml(group)) +
      "</p>" +
      "</div>" +
      '<div class="text-left text-xs font-semibold text-[#617289] dark:text-[#97a5b6] sm:text-right">' +
      "Hoàn thành " +
      escapeHtml(group.completed_credits || 0) +
      "/" +
      escapeHtml(group.actual_credits || 0) +
      " TC" +
      "</div>" +
      '<button type="button" class="train-program-group__toggle inline-flex size-9 shrink-0 items-center justify-center rounded-lg border border-[#dbe0e6] bg-white text-[#617289] transition-colors hover:bg-[#f8fafc] dark:border-[#2d3748] dark:bg-[#111827] dark:text-[#97a5b6] dark:hover:bg-[#1f2937]" aria-label="Mở rộng hoặc thu gọn nhóm môn học" data-group-toggle data-group-key="' +
      escapeHtml(groupKey) +
      '">' +
      '<span class="material-icons text-xl transition-transform duration-200" data-train-program-group-icon>expand_more</span>' +
      "</button>" +
      "</div>" +
      '<div class="grid gap-3 p-3" data-train-program-group-body>' +
      (specializationSections.length
        ? specializationSections
            .map(function (specializationSection, specializationIndex) {
              return specializationSectionHtml(
                specializationSection,
                sectionKey,
                groupKey,
                specializationIndex,
              );
            })
            .join("")
        : courses.length
        ? courses
            .map(function (course) {
              return courseItemHtml(course, sectionKey);
            })
            .join("")
        : '<div class="train-program-empty">Chưa có môn học trong nhóm này.</div>') +
      "</div>" +
      "</div>"
    );
  }

  function renderSectionBlock(section, subtitle, badgeEl, coursesEl) {
    if (!section || !badgeEl || !coursesEl) return;
    badgeEl.textContent =
      String(section.completed_credits || 0) +
      "/" +
      String(section.total_credits || 0) +
      " " +
      String(subtitle.creditText || "TC");

    if (subtitle.subtitleEl) {
      subtitle.subtitleEl.textContent = subtitle.label || "Hiển thị tất cả môn học";
    }

    const courses = Array.isArray(section.courses) ? section.courses : [];
    const groups = Array.isArray(section.groups) ? section.groups : [];
    if (!courses.length) {
      coursesEl.innerHTML = '<div class="train-program-empty">Chưa có môn học trong nhóm này.</div>';
      return;
    }
    if (groups.length) {
      coursesEl.innerHTML = groups
        .map(function (group, groupIndex) {
          return renderGroupBlock(group, section.key || "", groupIndex);
        })
        .join("");
      return;
    }
    coursesEl.innerHTML = courses
      .map(function (course) {
        return courseItemHtml(course, section.key || "");
      })
      .join("");
  }

  function renderSections(payload) {
    const sections = Array.isArray(payload && payload.sections) ? payload.sections : [];
    const summary = (payload && payload.summary) || {};

    const mapByKey = {};
    sections.forEach(function (item) {
      mapByKey[String(item.key || "")] = item;
    });

    renderSectionBlock(
      mapByKey.dai_cuong || { key: "dai_cuong", completed_credits: 0, total_credits: 0, courses: [] },
      { subtitleEl: el.sectionSubtitleDaiCuong, label: summary.semester_text, creditText: summary.credit_text },
      el.sectionBadgeDaiCuong,
      el.sectionCoursesDaiCuong,
    );

    renderSectionBlock(
      mapByKey.co_so_nganh || { key: "co_so_nganh", completed_credits: 0, total_credits: 0, courses: [] },
      { subtitleEl: el.sectionSubtitleCoSoNganh, label: summary.semester_text, creditText: summary.credit_text },
      el.sectionBadgeCoSoNganh,
      el.sectionCoursesCoSoNganh,
    );

    renderSectionBlock(
      mapByKey.chuyen_nganh || { key: "chuyen_nganh", completed_credits: 0, total_credits: 0, courses: [] },
      { subtitleEl: el.sectionSubtitleChuyenNganh, label: summary.semester_text, creditText: summary.credit_text },
      el.sectionBadgeChuyenNganh,
      el.sectionCoursesChuyenNganh,
    );
  }

  function closeMajorMenu() {
    if (!el.majorMenu || !el.majorArrow) return;
    el.majorMenu.classList.add("hidden");
    el.majorArrow.classList.remove("rotate-180");
  }

  function renderMajorOptions(payload) {
    if (!el.majorMenu || !el.majorText) return;
    const filters = (payload && payload.filters) || {};
    const majors = Array.isArray(filters.majors) ? filters.majors : [];
    const selectedMajor = String((filters.selected && filters.selected.major) || state.selectedMajor || "");
    state.selectedMajor = selectedMajor;
    persistState();

    const options = majors.map(function (major) {
      return { value: String(major || "").trim(), label: String(major || "").trim() };
    });

    el.majorMenu.innerHTML = options
      .map(function (option) {
        const isSelected = option.value === selectedMajor;
        return (
          '<li data-major-value="' +
          escapeHtml(option.value) +
          '" title="' +
          escapeHtml(option.label) +
          '" class="major-option px-4 py-2 hover:bg-gray-100 dark:hover:bg-[#2a3038] cursor-pointer whitespace-nowrap truncate ' +
          (isSelected ? "text-primary font-semibold" : "") +
          '">' +
          escapeHtml(option.label) +
          "</li>"
        );
      })
      .join("");

    const selectedLabel = options.find(function (option) {
      return option.value === selectedMajor;
    });
    const text = selectedLabel ? selectedLabel.label : (options[0] ? options[0].label : "Chưa có chuyên ngành");
    el.majorText.innerHTML = 'Chuyên ngành: <span class="text-primary">' + escapeHtml(text) + "</span>";
  }

  function renderPayload(payload) {
    renderProfile(payload);
    renderMeta(payload);
    renderMajorOptions(payload);
    renderProgress(payload);
    renderSections(payload);
    applySectionCollapseState();
    applyGroupCollapseState(el.sectionsWrap || document);
    applySpecializationCollapseState(el.sectionsWrap || document);
    persistState();
  }

  function renderFetchError() {
    if (el.sectionCoursesDaiCuong) {
      el.sectionCoursesDaiCuong.innerHTML =
        '<div class="train-program-empty">Không thể tải dữ liệu chương trình đào tạo lúc này.</div>';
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

    const scrollBeforeRender =
      state.restoredScrollTop !== null ? Number(state.restoredScrollTop) : getScrollTop();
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
      applyScrollTop(scrollBeforeRender);
      if (state.restoredScrollTop !== null) {
        state.restoredScrollTop = null;
      }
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

  function initMajorDropdown() {
    if (!el.majorBtn || !el.majorMenu || !el.majorArrow) return;

    el.majorBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      el.majorMenu.classList.toggle("hidden");
      el.majorArrow.classList.toggle("rotate-180");
    });

    el.majorMenu.addEventListener("click", function (event) {
      const item = event.target.closest("[data-major-value]");
      if (!item) return;
      const nextMajor = String(item.dataset.majorValue || "").trim();
      if (nextMajor === state.selectedMajor) {
        closeMajorMenu();
        return;
      }
      state.selectedMajor = nextMajor;
      persistState();
      closeMajorMenu();
      fetchDashboard();
    });

    document.addEventListener("click", function (event) {
      if (!el.majorMenu.contains(event.target) && !el.majorBtn.contains(event.target)) {
        closeMajorMenu();
      }
    });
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

  function initGroupToggles() {
    if (!el.sectionsWrap) return;
    el.sectionsWrap.addEventListener("click", function (event) {
      const specializationToggle = event.target.closest("[data-specialization-toggle]");
      if (specializationToggle) {
        const specializationGroupKey = String(specializationToggle.dataset.specializationGroupKey || "");
        if (!specializationGroupKey) return;
        state.collapsedSpecializationGroups[specializationGroupKey] =
          !isSpecializationGroupCollapsed(specializationGroupKey);
        applySpecializationCollapseState(el.sectionsWrap);
        return;
      }
      const toggle = event.target.closest("[data-group-toggle]");
      if (!toggle) return;
      const groupKey = String(toggle.dataset.groupKey || "");
      if (!groupKey) return;
      state.collapsedGroups[groupKey] = !isGroupCollapsed(groupKey);
      applyGroupCollapseState(el.sectionsWrap);
    });
  }

  initFilterDropdown();
  initMajorDropdown();
  initSectionToggles();
  initGroupToggles();
  const persistedState = readPersistedState();
  if (persistedState) {
    state.selectedMajor = String(persistedState.selectedMajor || "");
  }
  if (scrollContainer) {
    let ticking = false;
    scrollContainer.addEventListener(
      "scroll",
      function () {
        if (ticking) return;
        ticking = true;
        window.requestAnimationFrame(function () {
          saveScrollPosition();
          ticking = false;
        });
      },
      { passive: true },
    );
  }
  window.addEventListener("beforeunload", saveScrollPosition, { passive: true });
  window.addEventListener("pagehide", saveScrollPosition);
  restoreScrollPosition();
  fetchDashboard();
});


