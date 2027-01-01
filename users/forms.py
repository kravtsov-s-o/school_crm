from django import forms
from nh3 import nh3

from core.widgets.quill_admin_widget import QuillAdminWidget
from pricing.validators import validate_attached_plans
from users.models import StudentProfile, TeacherProfile


class StudentProfileAdminForm(forms.ModelForm):
    class Meta:
        model = StudentProfile
        fields = '__all__'  # noqa: DJ007

    def clean(self):
        cleaned = super().clean()
        errors = validate_attached_plans(
            cleaned.get("personal_plans") or [], cleaned.get("currency"), owner="student"
        )

        if errors:
            raise forms.ValidationError({"personal_plans": errors})

        return cleaned


class TeacherProfileAdminForm(forms.ModelForm):
    class Meta:
        model = TeacherProfile
        fields = '__all__'  # noqa: DJ007
        widgets = {"about_me": QuillAdminWidget()}

    def clean(self):
        cleaned = super().clean()

        for name in list(cleaned):
            if name == "about_me" or name.startswith("about_me_"):
                cleaned[name] = nh3.clean(cleaned[name] or "")
        return cleaned
