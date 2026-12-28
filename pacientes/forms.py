from django import forms
from django.utils import timezone

from catalogos.models import Empresa, Recomendacion

from .fonetica import limpiar_nombre, telefono_normalizado
from .models import Paciente


class PacienteForm(forms.ModelForm):
    confirmar_telefono = forms.CharField(
        label="Confirma el teléfono", required=False, max_length=20,
    )

    class Meta:
        model = Paciente
        fields = [
            "nombre", "apellido_paterno", "apellido_materno", "fecha_nacimiento", "sexo",
            "telefono", "confirmar_telefono", "telefono_2", "email", "curp",
            "calle_numero", "colonia", "municipio", "codigo_postal", "referencia",
            "empresa", "aseguradora", "titular", "recomendacion", "tutor",
            "acepta_aviso_privacidad", "observaciones",
        ]
        widgets = {
            "fecha_nacimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observaciones": forms.Textarea(attrs={"rows": 2}),
            "sexo": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["empresa"].queryset = Empresa.objects.filter(activo=True)
        self.fields["empresa"].empty_label = "PARTICULAR"
        self.fields["recomendacion"].queryset = Recomendacion.objects.filter(activo=True)
        self.fields["recomendacion"].empty_label = "Sin dato"
        self.fields["sexo"].choices = Paciente.SEXOS
        self.fields["sexo"].required = False
        self.fields["telefono"].widget.attrs.update({"inputmode": "tel", "autocomplete": "off"})
        self.fields["confirmar_telefono"].widget.attrs.update({"inputmode": "tel", "autocomplete": "off"})
        self.fields["codigo_postal"].widget.attrs.update({"inputmode": "numeric", "maxlength": "5"})
        self.fields["curp"].widget.attrs.update({"maxlength": "18", "autocapitalize": "characters"})
        for nombre in ("nombre", "apellido_paterno", "apellido_materno", "municipio", "colonia", "titular", "tutor"):
            self.fields[nombre].widget.attrs.update({"autocapitalize": "characters", "spellcheck": "false"})
        if self.instance.pk:
            self.fields["confirmar_telefono"].widget = forms.HiddenInput()
            self.initial.setdefault("confirmar_telefono", self.instance.telefono)

    def clean_nombre(self):
        valor = limpiar_nombre(self.cleaned_data["nombre"])
        if len(valor) < 2:
            raise forms.ValidationError("Escribe el nombre completo.")
        return valor

    def clean_apellido_paterno(self):
        valor = limpiar_nombre(self.cleaned_data["apellido_paterno"])
        if len(valor) < 2:
            raise forms.ValidationError("Escribe el apellido paterno.")
        return valor

    def clean_fecha_nacimiento(self):
        fecha = self.cleaned_data.get("fecha_nacimiento")
        if fecha and fecha > timezone.localdate():
            raise forms.ValidationError("La fecha de nacimiento no puede ser futura.")
        if fecha and fecha.year < 1900:
            raise forms.ValidationError("Revisa el año de nacimiento.")
        return fecha

    def clean_telefono(self):
        tel = telefono_normalizado(self.cleaned_data.get("telefono", ""))
        if tel and len(tel) != 10:
            raise forms.ValidationError("El teléfono debe tener 10 dígitos.")
        return tel

    def clean_telefono_2(self):
        tel = telefono_normalizado(self.cleaned_data.get("telefono_2", ""))
        if tel and len(tel) != 10:
            raise forms.ValidationError("El teléfono debe tener 10 dígitos.")
        return tel

    def clean_curp(self):
        curp = (self.cleaned_data.get("curp") or "").strip().upper()
        if curp and len(curp) != 18:
            raise forms.ValidationError("La CURP tiene 18 caracteres.")
        return curp

    def clean_codigo_postal(self):
        cp = (self.cleaned_data.get("codigo_postal") or "").strip()
        if cp and (len(cp) != 5 or not cp.isdigit()):
            raise forms.ValidationError("El código postal tiene 5 dígitos.")
        return cp

    def clean(self):
        datos = super().clean()
        tel = datos.get("telefono")
        if tel and not self.instance.pk:
            confirmar = telefono_normalizado(datos.get("confirmar_telefono", ""))
            if confirmar != tel:
                self.add_error("confirmar_telefono", "Los teléfonos no coinciden.")
        fecha = datos.get("fecha_nacimiento")
        if fecha:
            hoy = timezone.localdate()
            edad = hoy.year - fecha.year - ((hoy.month, hoy.day) < (fecha.month, fecha.day))
            if edad < 18 and not datos.get("tutor"):
                self.add_error("tutor", "El paciente es menor de edad: registra al padre, madre o tutor.")
        if not self.instance.pk and not datos.get("acepta_aviso_privacidad"):
            self.add_error("acepta_aviso_privacidad", "El paciente debe aceptar el aviso de privacidad.")
        return datos
