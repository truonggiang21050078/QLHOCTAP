# -*- coding: utf-8 -*-
from django.db import models

from adminpanel.models import OpenCourseSection, Student, Subject


class SubjectRegistration(models.Model):
    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Chờ xử lý"),
        (STATUS_CONFIRMED, "Đã xác nhận"),
        (STATUS_CANCELLED, "Đã hủy"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="subject_registrations",
    )
    transaction_code = models.CharField(max_length=40, unique=True)
    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    tuition_per_credit = models.PositiveIntegerField(default=650000)
    confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]

    def __str__(self):
        return f"{self.transaction_code} - {self.student.student_code}"


class SubjectRegistrationItem(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_DROPPED = "dropped"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Đang đăng ký"),
        (STATUS_DROPPED, "Đã hủy"),
    ]

    registration = models.ForeignKey(
        SubjectRegistration,
        on_delete=models.CASCADE,
        related_name="items",
    )
    section = models.ForeignKey(
        OpenCourseSection,
        on_delete=models.CASCADE,
        related_name="registration_items",
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["registration", "section"],
                name="unique_subject_registration_item_per_section",
            )
        ]

    def __str__(self):
        return f"{self.registration.transaction_code} - {self.section.class_code}"


class SubjectRegistrationWishlist(models.Model):
    STATUS_CART = "cart"
    STATUS_PENDING_REVIEW = "pending_review"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_CART, "Trong giỏ đăng ký"),
        (STATUS_PENDING_REVIEW, "Chờ xét duyệt"),
        (STATUS_APPROVED, "Được mở"),
        (STATUS_REJECTED, "Không được mở"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="subject_registration_wishlists",
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="registration_wishlists",
    )
    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default=STATUS_CART)
    confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject", "academic_year", "semester"],
                name="unique_subject_registration_wishlist_student_subject_term",
            )
        ]

    def __str__(self):
        return f"{self.student.student_code} - {self.subject.subject_code} ({self.academic_year} - HK{self.semester})"


class MajorOrientationPreference(models.Model):
    REVIEW_STATUS_PENDING = "pending"
    REVIEW_STATUS_APPROVED = "approved"
    REVIEW_STATUS_REJECTED = "rejected"
    REVIEW_STATUS_CHOICES = [
        (REVIEW_STATUS_PENDING, "Chờ duyệt"),
        (REVIEW_STATUS_APPROVED, "Đã duyệt"),
        (REVIEW_STATUS_REJECTED, "Từ chối"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="major_orientation_preferences",
    )
    period = models.ForeignKey(
        "adminpanel.MajorSelectionPeriod",
        on_delete=models.CASCADE,
        related_name="student_preferences",
    )
    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    preference_1 = models.CharField(max_length=150, default="")
    preference_2 = models.CharField(max_length=150, blank=True, default="")
    preference_3 = models.CharField(max_length=150, blank=True, default="")
    review_status = models.CharField(
        max_length=20,
        choices=REVIEW_STATUS_CHOICES,
        default=REVIEW_STATUS_PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "period"],
                name="unique_major_orientation_preference_student_period",
            )
        ]

    def __str__(self):
        return (
            f"{self.student.student_code} - {self.academic_year} HK{self.semester}: "
            f"{self.preference_1} / {self.preference_2}"
        )
