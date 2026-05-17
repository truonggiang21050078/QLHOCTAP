# Rule Map: Academic Warning (Theo Code Hiện Tại)

Áp dụng cho trang `student/academic-warning/` và logic dùng chung warning.

## 1) Tính mức nền từ GPA tích lũy

Ngưỡng lấy từ cấu hình hệ thống:
- `warning_level_1_gpa` (mặc định 2.0)
- `warning_level_2_gpa` (mặc định 1.5)
- `warning_level_3_gpa` (mặc định 1.0)

Sau khi chuẩn hóa ngưỡng theo thứ tự tăng dần:
- GPA `< lv3` → `warning_level = 3` (Nguy hiểm học vụ)
- GPA `< lv2` → `warning_level = 2` (Nguy cơ học vụ)
- GPA `< lv1` → `warning_level = 1` (Cần theo dõi)
- Còn lại → `warning_level = 0` (An toàn)

## 2) Quy tắc nâng mức theo dõi

Nếu `warning_level <= 0` nhưng `failed_courses > 0`:
- Nâng lên `warning_level = 1`
- Gán nhãn `Cần theo dõi`

## 3) Mapping hiển thị mức

- `0` → An toàn
- `1` → Cần theo dõi
- `2` → Nguy cơ học vụ
- `>=3` → Nguy hiểm học vụ

## 4) Lưu ý hiện tại

- `failed_credits` đang dùng để giải thích/bổ sung thông tin, không tự nâng mức độc lập nếu không đi kèm rule trên.
- Điều kiện “tín chỉ chậm kế hoạch” chưa là một rule nâng mức riêng trong code hiện tại.
