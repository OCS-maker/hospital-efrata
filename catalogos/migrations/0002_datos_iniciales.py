from django.db import migrations

ESPECIALIDADES = [
    "LABORATORIO", "RAYOS X", "ULTRASONIDO", "ELECTROCARDIOGRAMA", "COLONOSCOPIA",
    "MEDICINA GENERAL", "PEDIATRÍA", "URGENCIAS", "HOSPITALIZACIÓN", "ENFERMERÍA", "FARMACIA",
]

RECOMENDACIONES = [
    "YA HABÍA VENIDO", "PASANDO", "FACEBOOK", "GOOGLE / INTERNET",
    "RECOMENDACIÓN DE MÉDICO", "RECOMENDACIÓN DE FAMILIAR O CONOCIDO", "OTRO",
]


def cargar(apps, schema_editor):
    Especialidad = apps.get_model("catalogos", "Especialidad")
    Recomendacion = apps.get_model("catalogos", "Recomendacion")
    Empresa = apps.get_model("catalogos", "Empresa")
    Configuracion = apps.get_model("catalogos", "ConfiguracionHospital")
    Contador = apps.get_model("catalogos", "Contador")

    for orden, nombre in enumerate(ESPECIALIDADES, start=1):
        Especialidad.objects.get_or_create(nombre=nombre, defaults={"orden": orden * 10})
    for nombre in RECOMENDACIONES:
        Recomendacion.objects.get_or_create(nombre=nombre)
    Empresa.objects.get_or_create(nombre="PARTICULAR", defaults={"tipo": "PARTICULAR"})
    Configuracion.objects.get_or_create(pk=1)
    Contador.objects.get_or_create(nombre="folio_pase", defaults={"siguiente": 1})


class Migration(migrations.Migration):
    dependencies = [("catalogos", "0001_initial")]
    operations = [migrations.RunPython(cargar, migrations.RunPython.noop)]
