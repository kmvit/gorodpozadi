from django.urls import path
from django.views.generic import TemplateView

from . import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/sent/", TemplateView.as_view(template_name="accounts/register.html",
         extra_context={"sent": True}), name="sent"),
    path("register/verify/<str:token>/", views.verify, name="verify"),
    path("account/", views.account, name="account"),
    path("account/read/", views.mark_read, name="mark_read"),
    path("members/<int:pk>/", views.member, name="member"),
]
for action in ("bookmarks", "subscriptions", "articles", "helpful"):
    urlpatterns.append(path(f"account/{action}/<int:pk>/", views.toggle, {"action": action}, name=action))
