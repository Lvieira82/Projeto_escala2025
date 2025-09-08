from django.db import models

class Pessoa(models.Model):
    id = models.IntegerField(primary_key=True)
    nome = models.CharField(max_length=100)
    posto = models.CharField(max_length=50, blank=True, null=True)
    matricula = models.CharField(max_length=50, blank=True, null=True)

    def __str__(self):
        return f"{self.id} - {self.nome}"
