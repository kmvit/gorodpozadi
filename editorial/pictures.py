from django import forms
from wagtail.images.widgets import AdminImageChooser

from .models import InlinePicture


class PictureForm(forms.ModelForm):
    class Meta:
        model = InlinePicture
        fields = ["image", "after", "alt", "caption", "credit", "prompt"]
        widgets = {"image": AdminImageChooser(), "prompt": forms.Textarea(attrs={"rows":3})}

    def __init__(self, version, number, instance=None, data=None):
        part = version.output["sections"][number]
        proposal = part.get("picture", {})
        instance = instance or InlinePicture(
            version=version, section=number, prompt=proposal.get("prompt",""),
            caption=proposal.get("caption",""), alt=proposal.get("alt",""),
            after=proposal.get("after",1))
        super().__init__(data=data, instance=instance, prefix=f"photo-{version.pk}-{number}")
        self.fields["after"] = forms.TypedChoiceField(label="После абзаца",coerce=int,
            choices=[(i+1, f"{i+1}. {p[:60]}…") for i,p in enumerate(part["paragraphs"])])

    def clean(self):
        values = super().clean()
        if values.get("image") and not values.get("alt"):
            self.add_error("alt","Укажите, что показано на изображении.")
        return values


def prepare(version):
    saved = {p.section:p for p in version.pictures.select_related("image")}
    version.parts = []
    for index, part in enumerate(version.output["sections"]):
        form = PictureForm(version, index, saved.get(index))
        version.parts.append({"part":part,"photo":form.instance,"form":form,"index":index})
    return version
