from datetime import timedelta

from django.contrib import messages
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from wagtail.admin.auth import user_passes_test

from .models import DeskSettings, Device, Job
from .remote import issue
from .worker import allowed, remote_mode


@never_cache
@user_passes_test(allowed)
def devices(request):
    secret = None
    if request.method=="POST":
        if request.POST.get("action")=="revoke":
            pk=request.POST.get("device")
            Device.objects.filter(pk=pk).update(active=False)
            Job.objects.filter(lease__device_id=pk,state="running").update(
                state="cancelled",result="Устройство отозвано.")
            messages.success(request,"Доступ устройства отозван.")
            return redirect("editorial_devices")
        try:
            _,secret=issue(request.POST.get("name",""),request.POST.get("role"),request.user)
        except ValueError as exc:
            messages.error(request,str(exc))
    cfg=DeskSettings.load()
    return render(request,"editorial/devices.html",dict(
        devices=Device.objects.order_by("-active","-seen"),roles=Device.ROLES,secret=secret,
        online_since=timezone.now()-timedelta(seconds=100), remote=remote_mode(cfg),cfg=cfg))
