import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import InvalidPage, Paginator
from django.db.models import Count, Q, Exists, OuterRef
from django.urls import reverse
from django.db.models.functions import Coalesce
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from wagtail.models import Page

from seo.pagination import first_page_redirect
from .forms import ReplyForm, TopicForm
from .models import Post, Section, Topic

PAGE_SIZE = 30


def forum_page(request, items, page_size):
    try:
        return Paginator(items, page_size).page(request.GET.get("page", "1"))
    except InvalidPage as exc:
        raise Http404("На форуме нет такой страницы.") from exc


def listing(request, section=None):
    sections = list(Section.objects.annotate(
        total=Count("topic", filter=Q(topic__visible=True))).order_by("pk"))
    active = get_object_or_404(Section, slug=section) if section else None
    if response := first_page_redirect(request):
        return response
    topics = Topic.public_list().select_related("author__profile")
    if active:
        topics = topics.filter(section=active)
    query = request.GET.get("q", "").strip()[:120]
    if query:
        # SQLite's LIKE only folds ASCII, so use an escaped literal for Cyrillic.
        pattern = re.escape(query)
        topics = topics.filter(Q(title__iregex=pattern) | Q(body__iregex=pattern))
    tab = request.GET.get("tab", "recent")
    if tab == "popular":
        topics = topics.order_by("-replies", "-pk")
    elif tab == "open":
        topics = topics.filter(replies=0, closed=False)
    else:
        tab = "recent"
        topics = topics.order_by(Coalesce("last_reply", "created").desc(), "-pk")
    return render(request, "forum/list.html", {
        "sections": sections, "active": active, "total": sum(s.total for s in sections),
        "topics": forum_page(request, topics, 15),
        "query": query, "tab": tab,
    })


@login_required
def create_topic(request):
    form = TopicForm(request.POST if request.method == "POST" else None,
                     initial={"section": request.GET.get("section")})
    if request.method == "POST" and form.is_valid():
        topic = Topic.objects.create(author=request.user, **form.cleaned_data)
        messages.success(request, "Вопрос отправлен на модерацию. После проверки он появится в этом разделе.")
        return redirect("forum_section", section=topic.section.slug)
    return render(request, "forum/new.html", {"form": form})


def _thread(request, topic, form):
    posts = topic.posts.filter(approved=True).select_related(
        "author__profile", "quote__author__profile").annotate(
        votes=Count("likes")).order_by("created", "pk")
    if request.user.is_authenticated:
        posts = posts.annotate(voted=Exists(Post.objects.filter(pk=OuterRef("pk"), likes__user=request.user)))
    quote = None
    quote_id = request.POST.get("quote") or request.GET.get("quote")
    if quote_id and quote_id.isascii() and quote_id.isdigit() and len(quote_id) < 19:
        quote = posts.filter(pk=quote_id).first()
    source = Page.objects.live().public().filter(pk=topic.page_id).first() if topic.page_id else None
    profile = getattr(request.user, "profile", None)
    return render(request, "forum/thread.html", {
        "topic": topic, "quote": quote,
        "saved": profile and profile.bookmarks.filter(pk=topic.pk).exists(),
        "following": request.user.is_authenticated and topic.subscribers.filter(user=request.user).exists(),
        "posts": forum_page(request, posts, PAGE_SIZE),
        "source": source, "form": form,
    })


def discussion(request, pk):
    topic = get_object_or_404(Topic.public_list().select_related("author__profile"), pk=pk)
    return first_page_redirect(request) or _thread(request, topic, ReplyForm())


@login_required
@require_POST
def reply(request, pk):
    topic = get_object_or_404(Topic.public_list(), closed=False, pk=pk)
    form = ReplyForm(request.POST)
    if not form.is_valid():
        return _thread(request, topic, form)
    quote = None
    if request.POST.get("quote"):
        key = request.POST["quote"]
        if not (key.isascii() and key.isdigit() and len(key) < 19):
            raise Http404
        quote = get_object_or_404(topic.posts.filter(approved=True), pk=key)
    topic.posts.create(author=request.user, body=form.cleaned_data["body"], quote=quote)
    messages.success(request, "Ответ отправлен на модерацию.")
    return redirect("discussion", pk=pk)


def post_link(request, pk):
    post = get_object_or_404(Post, pk=pk, approved=True, topic__visible=True)
    before = post.topic.posts.filter(approved=True).filter(
        Q(created__lt=post.created) | Q(created=post.created, pk__lt=pk)).count()
    url = reverse("discussion", args=[post.topic_id])
    if before >= PAGE_SIZE:
        url += f"?page={before // PAGE_SIZE + 1}"
    return redirect(f"{url}#post-{pk}")
