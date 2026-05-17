import re

from django import forms

from .models import MajorSelectionPeriod


class MajorSelectionPeriodForm(forms.ModelForm):
    class Meta:
        model = MajorSelectionPeriod
        fields = [
            "academic_year",
            "semester",
            "class_name",
            "registration_open_at",
            "registration_close_at",
            "min_gpa",
            "min_credits",
            "max_preferences",
            "status",
        ]

    def clean_academic_year(self):
        text = str(self.cleaned_data.get("academic_year") or "").strip()
        if not text:
            raise forms.ValidationError("Năm học không được để trống.")
        normalized = text.replace("–", "-").replace("—", "-")
        normalized = re.sub(r"\s*-\s*", "-", normalized)
        match = re.fullmatch(r"(\d{4})-(\d{4})", normalized)
        if not match:
            raise forms.ValidationError("Năm học phải đúng định dạng YYYY-YYYY, ví dụ 2025-2026.")

        start_year = int(match.group(1))
        end_year = int(match.group(2))
        if end_year != start_year + 1:
            raise forms.ValidationError("Năm sau phải bằng năm trước cộng 1.")
        return normalized

    def clean_semester(self):
        semester = int(self.cleaned_data.get("semester") or 0)
        if semester not in {1, 2, 3}:
            raise forms.ValidationError("Học kỳ chỉ nhận các giá trị 1, 2 hoặc 3.")
        return semester

    def clean_class_name(self):
        class_name = str(self.cleaned_data.get("class_name") or "").strip().upper()
        if not class_name:
            raise forms.ValidationError("Lớp/khóa không được để trống.")
        return class_name

    def clean_min_gpa(self):
        min_gpa = self.cleaned_data.get("min_gpa")
        if min_gpa is None:
            min_gpa = 0
        if min_gpa < 0:
            raise forms.ValidationError("GPA tối thiểu không được âm.")
        return min_gpa

    def clean_min_credits(self):
        min_credits = int(self.cleaned_data.get("min_credits") or 0)
        if min_credits < 0:
            raise forms.ValidationError("Tín chỉ tối thiểu không được âm.")
        return min_credits

    def clean_max_preferences(self):
        max_preferences = int(self.cleaned_data.get("max_preferences") or 0)
        if max_preferences < 1:
            raise forms.ValidationError("Số nguyện vọng cho phép phải lớn hơn hoặc bằng 1.")
        return max_preferences

    def clean(self):
        cleaned_data = super().clean()
        open_at = cleaned_data.get("registration_open_at")
        close_at = cleaned_data.get("registration_close_at")

        if open_at and close_at and open_at >= close_at:
            self.add_error("registration_close_at", "Thời gian đóng đăng ký phải sau thời gian mở đăng ký.")

        return cleaned_data
