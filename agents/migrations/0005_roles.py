from django.db import migrations


def add_roles(apps, schema_editor):
    agent = apps.get_model("agents", "Agent")
    sections = apps.get_model("forum", "Section")
    agent.objects.filter(name="Редактор", enabled=False).update(mode="start")
    for name, mode, instruction, slugs in [
        ("Помощник по эксплуатации", "reply", "Уточни условия эксплуатации и предложи, какие данные собрать.", ["life","garden","systems","land","build"]),
        ("Составитель итогов", "summary", "Сопоставь варианты, укажи разногласия и вопросы без ответа. Не приписывай участникам согласие.", []),
        ("Аналитик", "idea", "Найди общую задачу читателей и предложи тему для журнала, структуру и список проверок.", []),
    ]:
        row, created = agent.objects.get_or_create(name=name, defaults={
            "instruction":instruction, "mode":mode, "interval":10080 if mode=="idea" else 180})
        if created:
            row.sections.set(sections.objects.filter(slug__in=slugs) if slugs else sections.objects.all())


class Migration(migrations.Migration):
    dependencies = [("agents","0004_forumautomation_alter_agent_options_agent_automatic_and_more")]
    operations = [migrations.RunPython(add_roles,migrations.RunPython.noop)]
