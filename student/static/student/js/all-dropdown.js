// =========================================================
// DROPDOWN: YEAR + SEMESTER (không cho mở cùng lúc)
// =========================================================
document.addEventListener("DOMContentLoaded", function () {
  if (document.body && document.body.dataset && document.body.dataset.disableGlobalDropdown === "true") {
    return;
  }

  const yearBtn = document.getElementById("yearBtn");
  const yearMenu = document.getElementById("yearMenu");
  const yearArrow = document.getElementById("yearArrow");
  const yearText = document.getElementById("yearText");
  const yearOptions = document.querySelectorAll(".year-option");

  const semesterBtn = document.getElementById("semesterBtn");
  const semesterMenu = document.getElementById("semesterMenu");
  const semesterArrow = document.getElementById("semesterArrow");
  const semesterText = document.getElementById("semesterText");
  const semesterOptions = document.querySelectorAll(".semester-option");

  if (
    !yearBtn ||
    !yearMenu ||
    !yearArrow ||
    !yearText ||
    !semesterBtn ||
    !semesterMenu ||
    !semesterArrow ||
    !semesterText
  ) {
    return;
  }


  // ===== HÀM ĐÓNG TẤT CẢ DROPDOWN =====
  function closeAllDropdowns() {
    yearMenu.classList.add("hidden");
    semesterMenu.classList.add("hidden");

    yearArrow.classList.remove("rotate-180");
    semesterArrow.classList.remove("rotate-180");
  }


  // =========================================================
  // YEAR DROPDOWN
  // =========================================================
  yearBtn.addEventListener("click", function (e) {
    e.stopPropagation();

    const isOpen = !yearMenu.classList.contains("hidden");

    closeAllDropdowns();

    if (!isOpen) {
      yearMenu.classList.remove("hidden");
      yearArrow.classList.add("rotate-180");
    }
  });

  yearOptions.forEach(option => {
    option.addEventListener("click", function () {
      const value = this.textContent.trim();

      yearText.innerHTML = `Năm học: <span class="text-primary">${value}</span>`;

      closeAllDropdowns();
    });
  });


  // =========================================================
  // SEMESTER DROPDOWN
  // =========================================================
  semesterBtn.addEventListener("click", function (e) {
    e.stopPropagation();

    const isOpen = !semesterMenu.classList.contains("hidden");

    closeAllDropdowns();

    if (!isOpen) {
      semesterMenu.classList.remove("hidden");
      semesterArrow.classList.add("rotate-180");
    }
  });

  semesterOptions.forEach(option => {
    option.addEventListener("click", function () {
      semesterText.textContent = this.textContent.trim();

      closeAllDropdowns();
    });
  });


  // =========================================================
  // CLICK OUTSIDE
  // =========================================================
  document.addEventListener("click", function () {
    closeAllDropdowns();
  });

});



