from django import forms
from django.db.models import Q
from django.utils import timezone

from .models import Funcionario, Indicador, MetaIndividual, PeriodoMedicion

CLASE_INPUT = "input input-bordered w-full"
CLASE_SELECT = "select select-bordered w-full"


class MetaIndividualForm(forms.ModelForm):
    class Meta:
        model = MetaIndividual
        fields = ["funcionario", "indicador", "periodo", "meta"]
        widgets = {
            "funcionario": forms.Select(attrs={"class": CLASE_SELECT}),
            "indicador": forms.Select(attrs={"class": CLASE_SELECT}),
            "periodo": forms.Select(attrs={"class": CLASE_SELECT}),
            "meta": forms.NumberInput(attrs={"class": CLASE_INPUT, "min": 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["funcionario"].queryset = Funcionario.objects.filter(
            activo=True
        ).select_related("cargo")
        self.fields["indicador"].queryset = Indicador.objects.filter(
            activo=True
        ).select_related("cargo")
        periodos = PeriodoMedicion.objects.filter(estado=PeriodoMedicion.Estado.ABIERTO)
        if self.instance.pk:
            periodos = PeriodoMedicion.objects.filter(
                Q(estado=PeriodoMedicion.Estado.ABIERTO) | Q(pk=self.instance.periodo_id)
            )
        self.fields["periodo"].queryset = periodos
        self.fields["periodo"].help_text = "Solo se ofrecen períodos abiertos."
        if not self.instance.pk:
            hoy = timezone.localdate()
            vigente = periodos.filter(fecha_inicio__lte=hoy, fecha_termino__gte=hoy).first()
            if vigente:
                self.fields["periodo"].initial = vigente.pk
