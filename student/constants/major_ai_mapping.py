# Rule "đủ dữ liệu": cần tối thiểu 3 môn hợp lệ hoặc 8 tín chỉ hợp lệ.
FOUNDATION_DATA_MIN_VALID_SUBJECTS = 3
FOUNDATION_DATA_MIN_VALID_CREDITS = 8

FIT_LABEL_RULES = [
    {"min": 80, "label": "Phù hợp"},
    {"min": 60, "label": "Tiềm năng"},
    {"min": 0, "label": "Cân nhắc"},
]

NO_DATA_LABEL = "Chưa đủ dữ liệu"

MAJOR_SUBJECT_MAPPING = {
    "robotics_ai": {
        "label": "Robotics & Trí tuệ nhân tạo",
        "icon": "smart_toy",
        "subjects": [
            "INF0103",  # Nhập môn Trí tuệ nhân tạo
            "INF0992",  # Công nghệ IoT
            "INF0073",  # Cấu trúc dữ liệu và giải thuật
            "INF0433",  # Nhập môn lập trình
            "INF1133",  # Lập trình hệ thống
            "INF1393",  # Kiến trúc máy tính
            "NF0153",   # Hệ điều hành
        ],
        # Fallback chuyển tiếp: giữ tên môn cũ để tương thích dữ liệu chưa đồng bộ code.
        "legacy_subject_names": [
            "Nhập môn Trí tuệ nhân tạo",
            "Công nghệ IoT",
            "Cấu trúc dữ liệu và giải thuật",
            "Nhập môn lập trình",
            "Lập trình hệ thống",
            "Kiến trúc máy tính",
            "Hệ điều hành",
        ],
    },
    "data_science": {
        "label": "Khoa học dữ liệu",
        "icon": "bar_chart",
        "subjects": [
            "INF0083",  # Cơ sở dữ liệu
            "INF0073",  # Cấu trúc dữ liệu và giải thuật
            "INF0103",  # Nhập môn Trí tuệ nhân tạo
            "INF0433",  # Nhập môn lập trình
            "INF0203",  # Lập trình hướng đối tượng và ứng dụng
            "INF1383",  # Tin học cơ sở
        ],
        "legacy_subject_names": [
            "Cơ sở dữ liệu",
            "Cấu trúc dữ liệu và giải thuật",
            "Nhập môn Trí tuệ nhân tạo",
            "Nhập môn lập trình",
            "Lập trình hướng đối tượng và ứng dụng",
            "Tin học cơ sở",
        ],
    },
    "software_engineering": {
        "label": "Kỹ thuật phần mềm",
        "icon": "code",
        "subjects": [
            "INF0203",  # Lập trình hướng đối tượng và ứng dụng
            "INF1133",  # Lập trình hệ thống
            "INF1253",  # Công nghệ phần mềm tiên tiến
            "INF0243",  # Lập trình web
            "INF0823",  # Thiết kế web
            "INF1033",  # Xây dựng HTTT trên các framework
            "INF0283",  # Lập trình .NET và C#
            "INF0303",  # Lập trình trên thiết bị di động
            "INF0073",  # Cấu trúc dữ liệu và giải thuật
            "INF0083",  # Cơ sở dữ liệu
        ],
        "legacy_subject_names": [
            "Lập trình hướng đối tượng và ứng dụng",
            "Lập trình hệ thống",
            "Công nghệ phần mềm tiên tiến",
            "Lập trình web",
            "Thiết kế web",
            "Xây dựng HTTT trên các framework",
            "Lập trình .NET và C#",
            "Lập trình trên thiết bị di động",
            "Cấu trúc dữ liệu và giải thuật",
            "Cơ sở dữ liệu",
        ],
    },
    "graphic_design": {
        "label": "Thiết kế đồ họa",
        "icon": "palette",
        "subjects": [
            "INF0823",  # Thiết kế web
            "INF0243",  # Lập trình web
            "INF0322",  # Thương mại điện tử và ứng dụng
        ],
        "legacy_subject_names": [
            "Thiết kế web",
            "Lập trình web",
            "Thương mại điện tử và ứng dụng",
        ],
    },
    "network_security": {
        "label": "Mạng máy tính & An toàn thông tin",
        "icon": "security",
        "subjects": [
            "INF0263",  # Mạng máy tính
            "INF0912",  # An ninh mạng
            "NF0153",   # Hệ điều hành
            "INF1393",  # Kiến trúc máy tính
            "INF1133",  # Lập trình hệ thống
        ],
        "legacy_subject_names": [
            "Mạng máy tính",
            "An ninh mạng",
            "Hệ điều hành",
            "Kiến trúc máy tính",
            "Lập trình hệ thống",
        ],
    },
    "information_systems": {
        "label": "Hệ thống thông tin",
        "icon": "database",
        "subjects": [
            "INF0083",  # Cơ sở dữ liệu
            "INF1033",  # Xây dựng HTTT trên các framework
            "INF0243",  # Lập trình web
            "INF0823",  # Thiết kế web
            "INF0322",  # Thương mại điện tử và ứng dụng
            "INF1253",  # Công nghệ phần mềm tiên tiến
        ],
        "legacy_subject_names": [
            "Cơ sở dữ liệu",
            "Xây dựng HTTT trên các framework",
            "Lập trình web",
            "Thiết kế web",
            "Thương mại điện tử và ứng dụng",
            "Công nghệ phần mềm tiên tiến",
        ],
    },
}

MAJOR_AI_ORDER = [
    "robotics_ai",
    "data_science",
    "software_engineering",
    "graphic_design",
    "network_security",
    "information_systems",
]

MAJOR_AI_LABELS = [MAJOR_SUBJECT_MAPPING[key]["label"] for key in MAJOR_AI_ORDER]
