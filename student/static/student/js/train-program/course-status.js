document.addEventListener("DOMContentLoaded", function () {
  const body = document.body;
  const endpoint = body.dataset.courseStatusDashboardApi || "";

  const el = {
    studentName: document.getElementById("trainProgramStudentName"),
    studentCode: document.getElementById("trainProgramStudentCode"),
    metaLabel: document.getElementById("trainProgramMetaLabel"),
    completedCredits: document.getElementById("trainProgramCompletedCredits"),
    requiredCredits: document.getElementById("trainProgramRequiredCredits"),
    progressBar: document.getElementById("trainProgramProgressBar"),
    progressText: document.getElementById("trainProgramProgressText"),
    remainingText: document.getElementById("trainProgramRemainingText"),
    sectionsWrap: document.getElementById("trainProgramSections"),
    footerHeadline: document.getElementById("footerRemainingHeadline"),
    footerDescription: document.getElementById("footerRemainingDescription"),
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
    statusFilter: String(body.dataset.statusFilter || "all").trim().toLowerCase() || "all",
    collapsedSections: {
      dai_cuong: false,
      co_so_nganh: false,
      chuyen_nganh: false,
    },
  };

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
    document.documentElement.classList.remove("course-status-hydrating");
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
  }

  function buildDashboardUrl() {
    const url = new URL(endpoint, window.location.origin);
    if (state.statusFilter) {
      url.searchParams.set("status", state.statusFilter);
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
    if (!el.metaLabel) return;
    const academicYear = formatAcademicYear(program.academic_year || "");
    el.metaLabel.textContent =
      "Chuyên ngành: " +
      String(program.major || "--") +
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
    if (!courses.length) {
      coursesEl.innerHTML = '<div class="train-program-empty">Chưa có môn học trong nhóm này.</div>';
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

  function renderPayload(payload) {
    renderProfile(payload);
    renderMeta(payload);
    renderProgress(payload);
    renderSections(payload);
    applySectionCollapseState();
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

  initFilterDropdown();
  initSectionToggles();
  fetchDashboard();
});
