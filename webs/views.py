from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.shortcuts import redirect, render

from adminpanel.models import Student as AdminStudent

from .models import Student


def signin(request):
    role = request.POST.get("role") or request.GET.get("role", "student")
    locked_notice = str(request.GET.get("locked", "")).strip() == "1"
    maintenance_notice = str(request.GET.get("maintenance", "")).strip() == "1"

    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()

        if not username or not password:
            return render(
                request,
                "webs/signin.html",
                {
                    "role": role,
                    "error": "Vui lòng nhập đầy đủ thông tin",
                },
            )

        user = authenticate(request, username=username, password=password)

        if user is None:
            return render(
                request,
                "webs/signin.html",
                {
                    "role": role,
                    "error": "Sai tài khoản hoặc mật khẩu",
                },
            )

        if role == "admin":
            if not user.is_staff:
                return render(
                    request,
                    "webs/signin.html",
                    {
                        "role": role,
                        "error": "Tài khoản không có quyền quản trị",
                    },
                )

            login(request, user)
            return redirect("adminpanel:home-admin")

        if user.is_staff:
            return render(
                request,
                "webs/signin.html",
                {
                    "role": role,
                    "error": "Vui lòng đăng nhập bằng trang quản trị",
                },
            )

        locked_student = AdminStudent.objects.filter(
            student_code__iexact=str(username or "").strip()
        ).first()
        if locked_student and str(locked_student.account_status or "").strip() == AdminStudent.ACCOUNT_STATUS_LOCKED:
            return render(
                request,
                "webs/signin.html",
                {
                    "role": role,
                    "error": "Tài khoản đã bị khóa. Vui lòng liên hệ phòng khoa.",
                },
            )

        login(request, user)
        return redirect("student:home")

    context = {"role": role}
    if locked_notice:
        context["error"] = "Tài khoản đã bị khóa. Vui lòng liên hệ phòng khoa."
    elif maintenance_notice and role != "admin":
        context["error"] = "Hệ thống đang bật chế độ bảo trì. Vui lòng thử lại sau."
    return render(request, "webs/signin.html", context)


def signup(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip().upper()
        password = request.POST.get("password", "").strip()
        password2 = request.POST.get("password2", "").strip()

        if not username or not password or not password2:
            return render(
                request,
                "webs/signup.html",
                {"error": "Vui lòng nhập đầy đủ thông tin"},
            )

        if password != password2:
            return render(
                request,
                "webs/signup.html",
                {"error": "Mật khẩu không khớp"},
            )

        admin_student = AdminStudent.objects.filter(student_code__iexact=username).first()
        if admin_student is None:
            return render(
                request,
                "webs/signup.html",
                {"error": "Mã số sinh viên không tồn tại trong danh sách quản lý."},
            )

        student = Student.objects.filter(mssv__iexact=username).first()
        if student is None:
            student = Student(mssv=username)

        student.mssv = username
        student.full_name = admin_student.full_name
        student.major = admin_student.major or ""
        student.class_name = admin_student.class_name or ""
        student.date_of_birth = admin_student.date_of_birth
        student.email = admin_student.gmail or None

        linked_user = student.user
        if linked_user is not None:
            if linked_user.is_staff:
                return render(
                    request,
                    "webs/signup.html",
                    {"error": "Mã số sinh viên này đang xung đột với tài khoản quản trị."},
                )
            user = linked_user
            user.email = student.email or ""
            user.set_password(password)
            user.save(update_fields=["email", "password"])
        else:
            user = User.objects.filter(username=username, is_staff=False).first()
            if user is not None:
                user.email = student.email or ""
                user.set_password(password)
                user.save(update_fields=["email", "password"])
            else:
                user = User.objects.create_user(
                    username=username,
                    email=student.email or "",
                    password=password,
                )

        student.user = user
        student.save()

        return redirect("webs:signin")

    return render(request, "webs/signup.html")


def forgotpass(request):
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "").strip()
        password2 = request.POST.get("password2", "").strip()

        if not username or not password or not password2:
            return render(
                request,
                "webs/forgotpass.html",
                {"error": "Vui lòng nhập đầy đủ thông tin"},
            )

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            return render(
                request,
                "webs/forgotpass.html",
                {"error": "Mã số sinh viên không tồn tại"},
            )

        if password != password2:
            return render(
                request,
                "webs/forgotpass.html",
                {"error": "Mật khẩu xác nhận không khớp"},
            )

        user.set_password(password)
        user.save()

        return redirect("webs:signin")

    return render(request, "webs/forgotpass.html")


def signout(request):
    logout(request)
    return redirect("webs:signin")
