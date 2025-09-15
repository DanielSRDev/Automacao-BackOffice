from django.db import models

class Campaign(models.Model):
    name              = models.CharField("Nome", max_length=100)
    message_template  = models.TextField("Template da Mensagem")
    cost_center       = models.CharField(
        "Centro de Custo",
        max_length=50,
        default="",        # ← valor padrão para linhas antigas
        blank=True         # ← permite form vazio no admin/form
    )
    description       = models.CharField(
        "Descrição",
        max_length=50,
        default="",
        blank=True
    )
    created_at        = models.DateTimeField(auto_now_add=True)


class SMSLog(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="logs")
    phone = models.CharField("Telefone", max_length=20)
    recipient_data = models.JSONField("Dados do destinatário")  # armazena o dict das colunas usadas
    message = models.TextField("Mensagem enviada")
    status_code = models.IntegerField("HTTP Status")
    response_text = models.TextField("Resposta da API")
    sent_at = models.DateTimeField(auto_now_add=True)
    
