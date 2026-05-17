# Báo Cáo Pre-Merge Resolution Subject Duplicate

## 1. Mục đích báo cáo
Báo cáo này dùng để lưu vết kiểm tra trước khi cleanup dữ liệu `Subject` bị duplicate theo `subject_code` trong phạm vi:
- `adminpanel/subject-management/`
- `adminpanel/training-management/`

Phạm vi bước này chỉ là phân tích pre-merge:
- Không apply cleanup
- Không cập nhật DB
- Không xóa dữ liệu
- Không sửa logic hệ thống

## 2. Tóm tắt kết quả dry-run
- Tổng `Subject duplicate`: **11**
- Tổng FK ảnh hưởng: **34**
- Tổng xung đột unique tiềm năng `TrainingProgramCourse(program, subject)`: **21**

## 3. Phân loại xung đột
- `safe_merge`: **18**
- `merge_with_metadata_transfer`: **0**
- `keep_separate_semantic`: **3**

## 4. Danh sách safe_merge
Các mã môn có thể đưa vào phạm vi cleanup an toàn (sau khi backup DB):
- `INF1063`
- `INF1073`
- `INF1143`
- `INF1473`
- `INF0653`
- `INF1303`

## 5. Danh sách không nên merge tự động
- `INF1203`
- Lý do:
  - `subject_id=795`: `academic_year=4`, `semester=1`
  - `subject_id=759`: `academic_year=3`, `semester=3`
  - Có khác biệt ngữ nghĩa theo học kỳ/năm học nên không nên merge tự động khi chưa chốt nghiệp vụ.

## 6. Kết luận
- Chỉ được apply cleanup cho nhóm `safe_merge` sau khi đã backup DB đầy đủ.
- `INF1203` cần chốt nghiệp vụ riêng trước khi xử lý.

## 7. Ghi chú triển khai
- Không tạo lệnh `--apply` trong bước này.
- Không sửa dữ liệu trong bước này.
