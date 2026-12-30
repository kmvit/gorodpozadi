from django.db import migrations


def configure_yandex(apps, schema_editor):
    settings = apps.get_model("seo", "SEOSettings")
    portal = settings.objects.using(schema_editor.connection.alias).filter(
        site__hostname="gorodpozadi.ru", origin="https://gorodpozadi.ru"
    )
    portal.filter(yandex="").update(yandex="cf849653491fdd72")
    portal.filter(counter="", metrica=False).update(counter="116392365")


class Migration(migrations.Migration):
    dependencies = [("seo", "0002_alter_seosettings_routes")]
    operations = [migrations.RunPython(configure_yandex, migrations.RunPython.noop)]
