from django.db import migrations


def set_indexing(apps, schema_editor, enabled):
    settings = apps.get_model("seo", "SEOSettings")
    settings.objects.using(schema_editor.connection.alias).filter(
        site__hostname="gorodpozadi.ru", origin="https://gorodpozadi.ru"
    ).update(indexing=enabled)


def open_portal(apps, schema_editor):
    set_indexing(apps, schema_editor, True)


def close_portal(apps, schema_editor):
    set_indexing(apps, schema_editor, False)


class Migration(migrations.Migration):
    dependencies = [("seo", "0003_portal_yandex_settings")]
    operations = [migrations.RunPython(open_portal, close_portal)]
