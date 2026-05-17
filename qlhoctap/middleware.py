from django.db.utils import OperationalError, ProgrammingError
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse

from adminpanel.models import GeneralSetting


class StudentMaintenanceModeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)

        # Áp dụng timeout phiên theo cấu hình hệ thống (rolling timeout).
        # Mỗi request hợp lệ sẽ gia hạn session theo số phút đã cấu hình.
        if user is not None and getattr(user, "is_authenticated", False):
            try:
                timeout_minutes = int(
                    getattr(
                        GeneralSetting.objects.order_by("id").only("session_timeout_minutes").first(),
                        "session_timeout_minutes",
                        3,
                    )
                    or 3
                )
            except (TypeError, ValueError, OperationalError, ProgrammingError):
                timeout_minutes = 3
            timeout_minutes = max(1, min(timeout_minutes, 24 * 60))
            request.session.set_expiry(timeout_minutes * 60)

        path = str(getattr(request, "path", "") or "")
        if not path.startswith("/student/"):
            return self.get_response(request)

        if user is not None and getattr(user, "is_authenticated", False) and getattr(user, "is_staff", False):
            return self.get_response(request)

        try:
            setting = GeneralSetting.objects.order_by("id").first()
            maintenance_on = bool(getattr(setting, "maintenance_mode", False))
        except (OperationalError, ProgrammingError):
            maintenance_on = False

        if not maintenance_on:
            return self.get_response(request)

        accept = str(request.headers.get("Accept", "") or "").lower()
        is_json_request = "application/json" in accept or path.startswith("/student/") and "/api/" in path
        if is_json_request:
            return JsonResponse(
                {"error": "Hệ thống đang bảo trì. Vui lòng thử lại sau."},
                status=503,
                json_dumps_params={"ensure_ascii": False},
            )

        signin_url = reverse("webs:signin")
        return redirect(f"{signin_url}?role=student&maintenance=1")
