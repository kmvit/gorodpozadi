from django import forms

from .models import Section


class ReplyForm(forms.Form):
    body = forms.CharField(label="Ваш ответ", max_length=5000, widget=forms.Textarea(attrs={"rows": 5}))


class TopicForm(forms.Form):
    section = forms.ModelChoiceField(label="Раздел", queryset=Section.objects.order_by("pk"))
    title = forms.CharField(label="Заголовок", max_length=220,
                            widget=forms.TextInput(attrs={"placeholder": "Например, как сравнить две сметы на фундамент?"}))
    body = forms.CharField(label="Подробности", max_length=5000, widget=forms.Textarea(attrs={
        "rows": 7, "placeholder": "Расскажите, что уже известно и в чём нужна помощь. Не указывайте адрес и телефон."
    }))
