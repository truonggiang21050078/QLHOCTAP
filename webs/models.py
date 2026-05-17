from django.db import models
from django.contrib.auth.models import User


class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True)
    mssv = models.CharField(max_length=50)
    full_name = models.CharField(max_length=255)
    major = models.CharField(max_length=150, null=True, blank=True, default="")
    class_name = models.CharField(max_length=50, null=True, blank=True, default="")
    date_of_birth = models.DateField(null=True, blank=True)
    email = models.EmailField(max_length=255, null=True, blank=True)

    def __str__(self):
        return self.full_name
