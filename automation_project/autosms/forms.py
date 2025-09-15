# autosms/forms.py
from django import forms

METHOD_CHOICES = [
    ('normal', 'Normal'),
    ('apto',   'Apto a cobrança'),
]

class SMSCampaignForm(forms.Form):
    excel_file    = forms.FileField(label="Arquivo (.xlsx/.xlsm)")
    method        = forms.ChoiceField(choices=METHOD_CHOICES, label="Método de envio")
    campaign_name = forms.CharField(max_length=100, label="Nome da campanha")
    cost_center   = forms.CharField(max_length=50,  label="Centro de Custo")
    description   = forms.CharField(max_length=50,  label="Descrição (ID da campanha)")
    message       = forms.CharField(widget=forms.Textarea, label="Mensagem (use [COLUNA])")
