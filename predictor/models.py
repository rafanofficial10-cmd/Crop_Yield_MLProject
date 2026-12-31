from django.conf import settings
from django.db import models


class PredictionRecord(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="predictions",
    )
    year = models.IntegerField()
    district_code = models.IntegerField()
    district_label = models.CharField(max_length=120)
    crop_code = models.IntegerField()
    crop_label = models.CharField(max_length=120)
    area = models.FloatField()
    predicted_productivity = models.FloatField()
    tree_min = models.FloatField(default=0.0)
    tree_max = models.FloatField(default=0.0)
    tree_median = models.FloatField(default=0.0)
    tree_std = models.FloatField(default=0.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return (
            f"{self.user.username} | Year {self.year}, "
            f"{self.district_label}, {self.crop_label} -> "
            f"{self.predicted_productivity:.2f}"
        )
