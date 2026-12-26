import hashlib
import json
import re
from collections import Counter

from anyascii import anyascii
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils.html import escape, strip_tags
from django.utils.text import slugify

from home.models import Article
from .codex import validate
from .models import Job, Plan


def source_text(page):
    if not page:
        return ""
    return "\n".join([page.title, page.lead, strip_tags(page.body),
                       strip_tags(str(page.content))])[:40000]


def normalized(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("ё", "е")))


def quality_checks(page, others):
    """Report exact repeated passages and near-identical titles for editorial review."""
    issues = []
    sections = [block.value for block in page.content if block.block_type == "heading"]
    if any(n > 1 for n in Counter(map(normalized, sections)).values()):
        issues.append("Повторяются заголовки разделов.")
    chunks = [page.body, *(b.value.source for b in page.content if b.block_type == "text")]
    paragraphs = [normalized(strip_tags(p)) for chunk in chunks for p in chunk.split("</p>")]
    passages = [p for p in paragraphs if len(p.split()) >= 12]
    if len(set(passages)) != len(passages):
        issues.append("Внутри текста повторяется абзац из 12 или более слов.")
    words = set(normalized(page.title).split())
    if words:
        for title in others.values_list("title", flat=True).iterator():
            peer = set(normalized(title).split())
            if title != page.title and len(words & peer) / len(words | peer) >= 0.8:
                issues.append(f"Проверьте пересечение тем с публикацией «{title}».")
                break
    if len(passages) >= 6 and not any(b.block_type in ("illustration", "gallery") for b in page.content):
        issues.append("В длинной статье нет иллюстраций между абзацами.")
    return issues


def audit(page, focus=""):
    issues = []
    text = source_text(page)
    if not page.seo_title.strip():
        issues.append("Не задан SEO-заголовок.")
    elif len(page.seo_title) > 75:
        issues.append("Длинный SEO-заголовок. Проверьте отображение в поиске.")
    if not page.search_description.strip() or len(page.search_description) > 200:
        issues.append("Проверьте описание для поиска.")
    if not page.lead.strip():
        issues.append("Нет вступления.")
    if not page.cover_id:
        issues.append("Не выбрана обложка.")
    if focus and focus.casefold() not in text.casefold():
        issues.append("Проверьте соответствие материала основному запросу.")
    if "<h2" not in page.body and not any(b.block_type in ("budget", "heading") or
            (b.block_type == "text" and "<h2" in b.value.source) for b in page.content):
        issues.append("Нет разделов второго уровня для оглавления.")
    if page.noindex or page.canonical or not page.in_sitemap:
        issues.append("Проверьте настройки индексации, canonical и XML.")
    others = Article.objects.exclude(pk=page.pk)
    issues.extend(quality_checks(page, others))
    if others.filter(title__iexact=page.title).exists() or (
            page.seo_title and others.filter(seo_title__iexact=page.seo_title).exists()):
        issues.append("Похожий заголовок уже используется в журнале.")
    if page.search_description and others.filter(search_description=page.search_description).exists():
        issues.append("Описание совпадает с другой статьёй.")
    return issues


def editable(plan, user):
    target = plan.article or plan.journal
    permission = target.permissions_for_user(user)
    return permission.can_edit() if plan.article_id else permission.can_add_subpage()


def stamp(plan):
    fields = [plan.title, plan.journal_id, plan.section, plan.focus, plan.region,
              plan.keywords, plan.brief, plan.sources, plan.notes]
    return {"inputs":hashlib.sha256(json.dumps(fields).encode()).hexdigest(), "article":plan.article_id,
            "revision":plan.article.latest_revision_id if plan.article_id else None}


@transaction.atomic
def apply(job_id, user):
    job = Job.objects.select_for_update().get(pk=job_id, state="ready", kind="draft")
    plan = Plan.objects.select_for_update().get(pk=job.plan_id)
    if not editable(plan, user):
        raise PermissionDenied
    if stamp(plan) != job.payload["stamp"]:
        raise ValueError("План или статья изменены. Создайте новый вариант, чтобы не потерять правки.")
    data = validate(job.output)
    parent = plan.journal
    if plan.article_id:
        page = Article.objects.select_for_update().get(pk=plan.article_id)
        if (page.latest_revision_id != job.payload["stamp"]["revision"] or page.locked
                or page.get_parent().pk != parent.pk or page.scheduled_revision or page.current_workflow_state):
            raise ValueError("Проверьте блокировку, редакционный процесс, журнал и расписание статьи.")
        page = page.get_latest_revision_as_object()
    else:
        if not plan.cover_id:
            raise ValueError("Нужна обложка. Выберите её в плане до подготовки черновика.")
        slug = slugify(anyascii(plan.focus))[:100] or f"material-{plan.pk}"
        if parent.get_children().filter(slug=slug).exists():
            raise ValueError("Такой URL уже есть. Свяжите план с существующей статьёй или уточните запрос.")
        page = Article(title=data["title"], slug=slug, live=False, owner=user, cover=plan.cover)
    if plan.cover_id:
        page.cover = plan.cover
    page.section = plan.section
    page.title, page.lead = data["title"], data["lead"]
    page.seo_title, page.search_description = data["seo_title"], data["description"]
    page.body = ""
    content = []
    if data["expenses"]:
        rows = [dict(row, icon="other") for row in data["expenses"]]
        content.append(("budget", {"title":"Пример бюджета", "note":data["expense_note"],
                        "heading":"Смета по этапам","rows":rows}))
    pictures = {p.section:p for p in job.pictures.select_related("image") if p.image_id}
    if plan.job_set.filter(kind="art", state__in=["queued","running"],
                           payload__picture__in=list(job.pictures.values_list("pk",flat=True))).exists():
        raise ValueError("Дождитесь генерации иллюстраций или отмените задания.")
    # Preserve existing photos under matching headings when updating an article.
    previous = {}
    heading = ""
    for block in page.content:
        if block.block_type == "heading":
            heading = str(block.value).strip().casefold()
        elif block.block_type in ("illustration", "gallery", "table", "advice") or (
                block.block_type == "budget" and not data["expenses"]):
            previous.setdefault(heading, []).append((block.block_type, block.value))
    for index, part in enumerate(data["sections"]):
        content.append(("heading", part["heading"]))
        photo = pictures.get(index)
        paragraphs = []
        for number, text in enumerate(part["paragraphs"], start=1):
            paragraphs.append(f"<p>{escape(text)}</p>")
            if photo and number == photo.after:
                content.append(("text", "".join(paragraphs)))
                paragraphs = []
                content.append(("illustration", {"image":photo.image,"alt":photo.alt,
                                                  "caption":photo.caption,"credit":photo.credit}))
        if paragraphs:
            content.append(("text", "".join(paragraphs)))
        content.extend(previous.pop(part["heading"].strip().casefold(), []))
    for remaining in previous.values():
        content.extend(remaining)
    page.content = content
    page.content.stream_block.clean(page.content)
    if not page.pk:
        parent.add_child(instance=page)
    page.save_revision(user=user)
    plan.article = page
    if not plan.illustration:
        plan.illustration = data["illustration"]
    plan.save()
    job.state = "applied"
    job.result = "Черновик сохранён в журнале."
    job.save()
    return page
