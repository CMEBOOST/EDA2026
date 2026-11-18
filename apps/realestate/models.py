from django.db import models

class Realestate_model(models.Model):
    challenge = models.JSONField(default=dict, blank=True)
    data = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
