from io import BytesIO
from uuid import uuid4

from django import forms
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

from .models import Profile


class EmailForm(forms.Form):
    email = forms.EmailField(label="Электронная почта", max_length=254)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["name", "bio", "avatar"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 4})}

    def clean_avatar(self):
        file = self.cleaned_data.get("avatar")
        if "avatar" not in self.files or not file:
            return file
        if file.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Выберите изображение до 5 МБ.")
        try:
            with Image.open(file) as source:
                if source.width * source.height > 20000000:
                    raise forms.ValidationError("Выберите изображение до 20 мегапикселей.")
                photo = ImageOps.exif_transpose(source).convert("RGB")
                photo.thumbnail((512, 512))
                output = BytesIO()
                photo.save(output, "WEBP", quality=86)
                return ContentFile(output.getvalue(), name=f"{uuid4().hex}.webp")
        except (OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError("Не удалось прочитать изображение.")
