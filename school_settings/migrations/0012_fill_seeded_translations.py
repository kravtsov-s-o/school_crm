from django.db import migrations
from django.db.models import F, Q


TRANSLATED = ("Language", "Currency", "LessonType", "TeacherGrade")


def fill_english(apps, schema_editor):
    for model_name in TRANSLATED:
        model = apps.get_model("school_settings", model_name)
        model.objects.filter(Q(name_en=None) | Q(name_en="")).update(name_en=F("name"))


class Migration(migrations.Migration):

    dependencies = [
        ('school_settings', '0011_currency_name_en_currency_name_ru_currency_name_uk_and_more'),
    ]

    operations = [
        migrations.RunPython(fill_english, migrations.RunPython.noop),
    ]
