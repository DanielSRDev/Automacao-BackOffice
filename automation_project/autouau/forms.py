# autouau/forms.py
from django import forms

class TipoBaseForm(forms.Form):
    TIPO_CHOICES = [
        ('polis', 'UAU - Polis'),
        ('localiza', 'UAU - Localiza'),
    ]
    tipo_base = forms.ChoiceField(choices=TIPO_CHOICES, required=True)
    files = forms.FileField(widget=forms.ClearableFileInput(attrs={'multiple': True}), required=True)
