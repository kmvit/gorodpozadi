from django.conf import settings
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from smtplib import SMTPException

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from forum.models import Post, Topic
from home.models import Article
from .forms import EmailForm, ProfileForm
from .models import Notification, Profile, Registration


def available(email):
    return not get_user_model().objects.filter(
        Q(email__iexact=email) | Q(profile__verified_email=email)).exists()


@never_cache
def register(request):
    if not getattr(settings, "REGISTRATION_ENABLED", True):
        return render(request, "accounts/register.html", {"disabled": True})
    if request.user.is_authenticated:
        return redirect("account")
    form = EmailForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].lower()
        throttle = "mail:" + sha256(email.encode()).hexdigest()
        if cache.add(throttle, True, 60) and available(email):
            token = token_urlsafe(32)
            url = request.build_absolute_uri(reverse("verify", args=[token]))
            now = timezone.now()
            Registration.objects.filter(expires__lte=now).delete()
            entry, _ = Registration.objects.update_or_create(email=email, defaults={
                "token_digest": sha256(token.encode()).hexdigest(),
                "expires": now + timedelta(minutes=30),
            })
            try:
                send_mail("Регистрация на портале «Город позади»",
                          f"Перейдите по ссылке и выберите имя и пароль. Ссылка действует 30 минут.\n\n{url}\n\n"
                          "Если вы не запрашивали регистрацию, проигнорируйте письмо.", None, [email])
            except (OSError, SMTPException):
                entry.delete()
                cache.delete(throttle)
                form.add_error(None, "Не удалось отправить письмо. Повторите попытку позже.")
                return render(request, "accounts/register.html", {"form": form})
        return redirect("sent")
    return render(request, "accounts/register.html", {"form": form})


@never_cache
def verify(request, token):
    if not getattr(settings, "REGISTRATION_ENABLED", True):
        return render(request, "accounts/register.html", {"disabled": True})
    if request.user.is_authenticated:
        return redirect("account")
    pending = Registration.objects.filter(token_digest=sha256(token.encode()).hexdigest(),
                                          expires__gt=timezone.now())
    email = pending.values_list("email", flat=True).first()
    if not email or not available(email):
        return render(request, "accounts/register.html", {"expired": True}, status=400)
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                if not pending.delete()[0]:
                    return render(request, "accounts/register.html", {"expired": True}, status=400)
                user = form.save(commit=False)
                user.email = email
                user.save()
                Profile.objects.create(user=user, verified_email=email)
        except IntegrityError:
            form.add_error(None, "Имя или адрес уже используются.")
        else:
            login(request, user)
            return redirect("account")
    return render(request, "accounts/register.html", {"form": form, "verified": True})


@login_required
def account(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    form = ProfileForm(instance=profile)
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Профиль обновлён.")
            return redirect("account")
    from estimates.views import personal
    return render(request, "accounts/account.html", {
        "member": request.user, "form": form,
        "estimates": personal(request),
        "notices": Notification.visible(request.user).select_related("post__topic").order_by("-created"),
        "favorites": profile.bookmarks.filter(visible=True),
        "saved_articles": profile.articles.live().public(),
        "following": profile.subscriptions.filter(visible=True),
        "questions": Topic.public_list().filter(author=request.user),
    })


def member(request, pk):
    user = get_object_or_404(get_user_model(), pk=pk, is_active=True)
    return render(request, "accounts/member.html", {
        "member": user, "questions": Topic.public_list().filter(author=user)[:20],
        "answers": Post.objects.filter(author=user, approved=True, topic__visible=True)
                               .select_related("topic").order_by("-created")[:20],
    })


@login_required
@require_POST
def toggle(request, action, pk):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if action == "articles":
        item = get_object_or_404(Article.objects.live().public(), pk=pk)
        destination = item.get_url(request=request)
    elif action == "helpful":
        item = get_object_or_404(Post.objects.filter(approved=True, topic__visible=True)
                                 .exclude(author=request.user), pk=pk)
        destination = reverse("post_link", args=[item.pk])
    else:
        item = get_object_or_404(Topic, visible=True, pk=pk)
        destination = reverse("discussion", args=[pk])
    manager = getattr(profile, action)
    if manager.filter(pk=pk).exists():
        manager.remove(item)
    else:
        manager.add(item)
    return redirect(destination)


@login_required
@require_POST
def mark_read(request):
    Notification.visible(request.user).update(read=True)
    return redirect(reverse("account") + "#notifications")
