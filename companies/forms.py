from django import forms

from companies.models import Company
from pricing.validators import validate_attached_plans


class CompanyAdminForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = "__all__"  # noqa: DJ007

    def clean(self):
        cleaned = super().clean()
        errors = validate_attached_plans(
            cleaned.get("personal_plans") or [], cleaned.get("currency"), owner="company"
        )

        if errors:
            raise forms.ValidationError({"personal_plans": errors})

        return cleaned
