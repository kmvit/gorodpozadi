"""Authenticated endpoints shared by the laptop worker and the interactive editor."""
import hashlib
import io
import json
import uuid

from PIL import Image, ImageOps, UnidentifiedImageError
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError,transaction
from django.core.exceptions import ObjectDoesNotExist
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_POST
from wagtail.images import get_image_model
from wagtail.models import Site

from home.models import Article, Journal
from . import articles, codex, remote
from .models import Device, InlinePicture, Job, Keyword, Plan, Submission
from .worker import allowed

MAX_FILE = 25_000_000


def save_image(upload, title):
    if not upload or upload.size > MAX_FILE:
        raise ValueError("Требуется изображение до 25 МБ.")
    try:
        upload.seek(0)
        with Image.open(upload, formats=["PNG","JPEG","WEBP"]) as image:
            if image.width * image.height > 20000000:
                raise ValueError("Размер больше 20 Мп.")
            clean=ImageOps.exif_transpose(image).convert("RGBA" if image.has_transparency_data else "RGB")
            clean.thumbnail((2200,2200))
            clean.info.clear()
            out=io.BytesIO()
            clean.save(out,"WEBP",quality=88)
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError("Изображение не удалось прочитать.") from exc
    return get_image_model().objects.create(title=title[:200],
        file=ContentFile(out.getvalue(), name=f"{uuid.uuid4().hex}.webp"))


def library(request):
    return Journal.objects.child_of(Site.find_for_request(request).root_page).live().public().get()


def catalog(request,data):
    journal=library(request)
    q=str(data.get("query","")).strip()[:100]
    pages=Article.objects.child_of(journal).live().public().order_by("-first_published_at")
    if q:
        import re
        pages=pages.filter(title__iregex=re.escape(q))
    start=max(0,int(data.get("offset",0)))
    return {"articles":[{"id":page.pk,"title":page.title,"url":page.get_url(request=request),
                          "revision":page.latest_revision_id} for page in pages[start:start+50]],
            "keywords":list(Keyword.objects.filter(phrase__contains=q.lower()).values(
                "phrase","region","volume","cluster","measured")[:30]) if q else []}


def get_draft(request,data):
    page=Article.objects.child_of(library(request)).public().get(pk=data["article"])
    return {"article":page.pk, "revision":page.latest_revision_id, "slug":page.slug,
            "modified":page.latest_revision_created_at.isoformat() if page.latest_revision_created_at else None,
            "section":page.section, "live":page.live, "text":articles.source_text(page.get_latest_revision_as_object())}


@transaction.atomic
def submit(request, device, data):
    key=uuid.UUID(str(data["idempotency"]))
    fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode())
    if len(request.FILES)>5 or sum(f.size for f in request.FILES.values())>50000000:
        raise ValueError("Максимум 5 изображений общим объёмом до 50 МБ.")
    for name in sorted(request.FILES):
        fingerprint.update(name.encode())
        for chunk in request.FILES[name].chunks():
            fingerprint.update(chunk)
    digest=fingerprint.hexdigest()
    receipt=Submission.objects.filter(device=device,key=key).first()
    if receipt:
        if receipt.digest!=digest:
            raise ValueError("Этот ключ уже использован для другого материала.")
        return receipt.result
    output=codex.validate(data["output"])
    journal=library(request)
    page=None
    if data.get("article"):
        page=Article.objects.child_of(journal).public().select_for_update().get(pk=data["article"])
        if not page.latest_revision_id or data.get("revision")!=page.latest_revision_id or (
                data.get("modified") and data["modified"] != page.latest_revision_created_at.isoformat()):
            raise ValueError("Статья изменилась. Сначала получите свежую версию.")
    elif "cover" not in request.FILES:
        raise ValueError("Для новой статьи нужна обложка.")
    focus=data.get("focus") or output["title"]
    if not isinstance(focus,str) or not focus.strip() or len(focus)>300:
        raise ValueError("Проверьте основной запрос.")
    section=data.get("section",page.section if page else "build")
    if section not in dict(Article.SECTIONS):
        raise ValueError("Выберите раздел build, land или life.")
    plan = Plan.objects.select_for_update().filter(article=page).first() if page else None
    if not plan:
        plan=Plan(journal=journal,article=page,focus=focus,title=output["title"],section=section)
    if plan.journal_id!=journal.pk or (plan.pk and plan.job_set.filter(state__in=["queued","running","ready"]).exists()):
        raise ValueError("Проверьте журнал и незавершённые задания в плане.")
    plan.section=section
    if "sources" in data:
        if not isinstance(data["sources"],str) or len(data["sources"])>30000:
            raise ValueError("Проверьте список источников.")
        plan.sources=data["sources"]
    images={}
    for name,upload in request.FILES.items():
        if name=="cover":
            continue
        if not name.startswith("image_") or not name[6:].isdigit():
            raise ValueError("Некорректное поле изображения.")
        number=int(name[6:])
        if number>=len(output["sections"]):
            raise ValueError("Раздел для иллюстрации отсутствует.")
        pic=output["sections"][number]["picture"]
        if not pic["alt"].strip():
            raise ValueError("У иллюстрации должен быть alt.")
        images[number]=(pic,upload)
    if "cover" in request.FILES:
        plan.cover=save_image(request.FILES["cover"], output["title"])
    elif page:
        plan.cover=page.get_latest_revision_as_object().cover
    plan.full_clean()
    plan.save()
    job=Job.objects.create(kind="draft",plan=plan,state="ready",output=output,
        requester=device.issuer,payload={"stamp":articles.stamp(plan),"device":device.pk})
    for number,(pic,upload) in images.items():
        InlinePicture.objects.create(version=job,section=number,image=save_image(upload,pic["alt"]),
            credit=str(data.get("credit",""))[:200],**pic)
    draft=articles.apply(job.pk,device.issuer)
    Job.objects.filter(pk=job.pk).update(kind="skill")
    result={"article":draft.pk,"revision":draft.latest_revision_id,"plan":plan.pk,
            "preview":reverse("wagtailadmin_pages:view_draft",args=[draft.pk]),
            "edit":reverse("wagtailadmin_pages:edit",args=[draft.pk]),
            "warnings":articles.audit(draft,plan.focus)}
    Submission.objects.create(device=device,key=key,digest=digest,result=result)
    return result


@csrf_exempt
@never_cache
@require_POST
@sensitive_variables()
def endpoint(request, action):
    local = settings.DEBUG and request.get_host().split(":")[0] in ("localhost","127.0.0.1")
    if not request.is_secure() and not local:
        return JsonResponse({"error":"Требуется HTTPS."},status=403)
    auth=request.headers.get("Authorization","")
    if not auth.startswith("Bearer ") or len(auth)<40:
        return JsonResponse({"error":"Нужен ключ."},status=401)
    try:
        with transaction.atomic():
            device=Device.objects.select_for_update().filter(
                digest=hashlib.sha256(auth[7:].encode()).hexdigest(),active=True).first()
            if not device or not allowed(device.issuer):
                return JsonResponse({"error":"Ключ отозван или недействителен."},status=401)
            if int(request.META.get("CONTENT_LENGTH") or 0)>52_000_000:
                raise ValueError("Слишком большой запрос.")
            raw = request.POST.get("data","{}") if request.content_type=="multipart/form-data" else request.body
            if len(raw)>600000:
                raise ValueError("Слишком большой текст.")
            data=json.loads(raw or "{}")
            if not isinstance(data,dict):
                raise ValueError("Ожидается объект JSON.")
            device.seen=timezone.now()
            device.save(update_fields=["seen"])
            if action=="status":
                response={"role":device.role,"name":device.name}
            elif device.role=="worker" and action=="claim":
                response=remote.claim(device)
                if not response.get("job") and not response.get("busy"):
                    device.status="Приостановлен" if response.get("paused") else "Ожидает задание"
                    device.save(update_fields=["status"])
            elif device.role=="worker" and action=="complete":
                response=remote.complete(device,data,request.FILES.get("image"))
            elif device.role=="worker" and action=="heartbeat":
                lease,job=remote.owned(device,data)
                if not lease.completed:
                    lease.until=timezone.now()+remote.TTL
                    lease.save(update_fields=["until"])
                response={"state":job.state}
            elif device.role=="skill" and action=="catalog":
                response=catalog(request,data)
            elif device.role=="skill" and action=="article":
                response=get_draft(request,data)
            elif device.role=="skill" and action=="submit":
                response=submit(request,device,data)
            else:
                return JsonResponse({"error":"Недостаточно прав."},status=403)
            return JsonResponse(response)
    except (ValidationError,ValueError,TypeError,KeyError,AttributeError,OverflowError,
            RecursionError,IntegrityError,PermissionDenied) as exc:
        return JsonResponse({"error":str(exc)[:240] if type(exc) is ValueError else "Проверьте данные и версию материала."},status=409)
    except ObjectDoesNotExist:
        return JsonResponse({"error":"Материал не найден."},status=404)
