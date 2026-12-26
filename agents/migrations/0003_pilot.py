from django.db import migrations


def seed(apps, schema_editor):
    Section = apps.get_model("forum", "Section")
    Agent = apps.get_model("agents", "Agent")
    sections = {}
    for slug, title in [
        ("land", "Участок и покупка"), ("build", "Строительство"),
        ("costs", "Сметы и подрядчики"), ("systems", "Инженерные системы"),
        ("garden", "Ремонт и благоустройство"), ("life", "Жизнь за городом и дневники"),
    ]:
        sections[slug], _ = Section.objects.get_or_create(slug=slug, defaults={"title": title})
    for name, instruction, targets in [
        ("Редактор", "Сформулируй открытый вопрос по материалу статьи.", sections.values()),
        ("Сметчик", "Перечисли неясные позиции сметы и вопросы подрядчику.", [sections["costs"]]),
    ]:
        agent, created = Agent.objects.get_or_create(name=name, defaults={"instruction": instruction})
        if created:
            agent.sections.set(targets)


class Migration(migrations.Migration):
    dependencies = [("agents", "0002_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
