# Hospital Efrata · Recepción y caja

Sistema interno del Hospital Efrata para registrar pacientes, cobrar en caja, imprimir el **pase de servicio** y llevar el **concentrado** (la base maestra), los honorarios médicos, el corte de caja y las facturas.

Es **privado**: solo entra el personal del hospital con su usuario y contraseña, y está pensado para correr en la red interna del hospital, no en internet. Las páginas piden a los buscadores no indexarlas y al navegador no guardarlas en caché.

[![Probar en GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/OCS-maker/hospital-efrata?quickstart=1)

## Probarlo en línea, sin instalar nada

1. Abre **https://codespaces.new/OCS-maker/hospital-efrata?quickstart=1** con tu cuenta de GitHub y pulsa **Create codespace**.
2. Espera 2 o 3 minutos mientras se instala y se cargan los datos de demostración. Al terminar se abre una pestaña nueva con el sistema. Si no se abre, ve a la pestaña **Puertos** (Ports) y abre el puerto **8000**.
3. Entra con cualquiera de estos usuarios. Todos tienen la contraseña `Efrata-Demo-2026`:

| Usuario | Rol | Qué probar |
|---|---|---|
| `recepcion` | Recepción | Registrar un paciente (prueba a escribir «Sanches» para ver el aviso de duplicado) y enviarlo a caja. |
| `caja` | Caja | Ver la cola en tiempo real, cobrar, dividir el pago e imprimir el pase. |
| `cierre` | Cierre y facturación | Cerrar el corte del turno, cancelar un cobro, capturar facturas. |
| `contabilidad` | Contabilidad | Concentrado con colores, descarga en Excel y pago de honorarios. |
| `admin` | Administración | Todo, más catálogos, usuarios, duplicados y bitácora. |

Todos los pacientes, médicos y movimientos de la demostración son ficticios. Abre dos ventanas, una con `recepcion` y otra con `caja`, para ver cómo caja recibe el registro al instante.

El codespace es tuyo y privado: la dirección del sistema solo abre con tu sesión de GitHub. Para que otra persona lo pruebe sin cuenta, en **Puertos** haz clic derecho en el 8000 → *Port visibility* → *Public* y compártele la dirección (cualquiera con la liga podrá entrar mientras el codespace esté encendido). El codespace se apaga solo tras 30 minutos sin uso y conserva los datos; para volver, abre la misma liga. Las cuentas personales de GitHub incluyen horas gratis de Codespaces cada mes.

---

## Cómo funciona

```
Recepción ──registra──▶  una sola base  ◀──ve en tiempo real── Caja ──cobra e imprime el pase──▶ Paciente
                              │
            Cierre (una sola persona): corte del turno y facturas · Contabilidad: concentrado y honorarios
```

1. **Recepción** busca al paciente en el directorio por ID, nombre o teléfono. Si es nuevo, lo da de alta y el sistema avisa si parece repetido. Elige el área, los estudios y el médico, y lo envía a caja. Recepción **no maneja dinero**: le pide al paciente que pase a caja con su nombre.
2. **Caja** ve la cola al instante (se actualiza sola cada 3 segundos), abre el registro y cobra: efectivo, débito, crédito, transferencia o aseguradora. Puede dividir un pago en dos formas, aplicar descuento con motivo, cobrar un anticipo o marcar que el paciente paga directo al médico. Al cobrar, el sistema **asigna el folio** e imprime el pase.
3. **Cierre y facturación** (una sola persona) cierra el corte del turno: escribe el fondo inicial y el efectivo contado, y el sistema calcula lo que debe haber y la diferencia. Los cobros de un corte cerrado ya no se pueden cancelar.
4. **Contabilidad** usa el concentrado con filtros (fechas, turno, médico, especialidad, empresa, forma de pago, factura…) y lo descarga en Excel con las mismas columnas de la base actual. En **Honorarios** registra lo pagado a cada médico.
5. **Facturas**: se capturan los datos fiscales de quien pide factura y, cuando se timbra, el número de la serie B.

## Roles

Cada persona tiene su propio usuario. Lo que puede hacer depende de su rol:

| Rol | Para quién | Puede |
|---|---|---|
| **Recepción** | Recepcionistas | Registrar pacientes y servicios, consultar el directorio. No cobra. |
| **Caja** | Cajeras | Cobrar, imprimir y reimprimir pases, ver el corte preliminar de su turno. No cierra el corte, no factura, no cancela lo cobrado. |
| **Cierre y facturación** | La cajera responsable del cierre (una sola) | Todo lo de caja, más cerrar el corte, cancelar cobros, capturar facturas, concentrado y honorarios. |
| **Contabilidad** | Quien hace las cuentas | Concentrado y Excel, pagos a médicos, consulta de facturas. |
| **Administración** | Dirección / sistemas | Todo lo anterior, más catálogos, usuarios, fusión de duplicados y bitácora. |

**Si se decide que las cajeras de la tarde también facturen:** en *Catálogos y usuarios → Usuarios*, abre a la cajera y agrégale solo el permiso *«Puede capturar facturas»*. Así factura sin poder cerrar el corte, que sigue siendo de una sola persona.

## Respuesta a los pendientes de las reuniones

**Folio del ticket por defecto, sin duplicados.** El folio lo pone el sistema en el momento del cobro, dentro de la misma operación que guarda el pago. Dos cajas cobrando al mismo tiempo nunca reciben el mismo número, y si un cobro falla el número no se gasta. La base no acepta dos pases con el mismo folio. Recepción no consume folios, así que un registro cancelado antes de cobrar no deja huecos. Si se imprime otra vez un pase, sale marcado **REIMPRESIÓN** y queda anotado en la bitácora. El folio inicial (por ejemplo, para seguir después del último ticket de papel) se pone en *Catálogos y usuarios → Consecutivos (folios)*. El sistema no deja regresarlo a un número ya usado.

**Duplicados por ortografía.** Los nombres se guardan en mayúsculas y sin acentos, conservando la Ñ. Además, cada paciente tiene una clave «de cómo suena» su nombre, así que *Sánchez = Sanches = Sanchez*, *Velázquez = Belasquez*, *Hernández = Ernandes*, *Rodríguez = Rodriges*, *Ximena = Jimena* y *Ma. = María*. Al dar de alta a alguien, recepción ve los parecidos (por nombre, teléfono, fecha de nacimiento o CURP). Para crearlo de todos modos tiene que confirmar que revisó la lista con el paciente. Los duplicados que ya existan aparecen en *Pacientes → Posibles duplicados*. Ahí administración los fusiona: las visitas pasan al ID correcto y el ID viejo lleva al nuevo.

**Separar registro y cobro con una sola base.** Recepción y caja trabajan sobre la misma base: recepción captura una vez y caja ve el registro al momento, sin volver a capturar.

**Solo una persona cierra.** Solo el rol *Cierre y facturación* puede cerrar el corte, cancelar cobros y capturar facturas.

**La base no queda abierta a las cajeras.** Caja no puede editar el concentrado, cambiar precios, cancelar lo cobrado ni cerrar el corte. Cada registro, cobro, cancelación, reimpresión, corte y pago a médicos queda en la **bitácora** con el usuario y la hora.

## Colores del concentrado

| Color | Significa |
|---|---|
| Azul claro | El dinero entró al hospital y el hospital le paga al médico (honorario por pagar). |
| Azul turquesa | El paciente le pagó directo al médico. Caja solo cobra la parte del hospital (precio menos honorario). El honorario no entra a la caja y el corte lo muestra aparte. |
| Verde | Ya se le pagó al médico. En *Honorarios* se anota fecha, forma de pago, semana y recibo (RH-…). |

Si el honorario se paga con efectivo de caja, el sistema lo descuenta del efectivo que debe haber en el corte de ese turno.

## El pase de servicio

Trae los mismos datos del ticket actual: logotipo, folio, dirección, teléfonos y RFC del hospital, fecha y hora, paciente, teléfono, municipio, referencia, empresa, médico tratante, especialidad, clave de recepción y turno, concepto, costo, descuento, total, casillas de forma de pago (efectivo, transferencia, débito, crédito, paga directo a médico), ID del paciente, número de registro, el QR de facturación y la leyenda para pedir factura dentro del mes.

Los datos del hospital, el WhatsApp de facturación (con él se arma el QR) y la leyenda se cambian en *Catálogos y usuarios → Configuración del hospital*.

**Impresora térmica de 80 mm.** En Chrome, la primera vez: *Imprimir → Más opciones → Márgenes: Ninguno* y el tamaño de papel de la impresora (80 mm). Para que el pase salga directo sin el cuadro de impresión, abre el sistema en la computadora de caja con un acceso directo de Chrome que agregue `--kiosk-printing` (imprime en la impresora predeterminada de Windows).

---

## Instalación

Necesitas Python 3.12 o más nuevo.

**Windows (PowerShell):**

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env        # luego edita .env: SECRET_KEY y ALLOWED_HOSTS
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
waitress-serve --listen=0.0.0.0:8000 efrata.wsgi:application
```

**Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # luego edita .env: SECRET_KEY y ALLOWED_HOSTS
python manage.py migrate
python manage.py createsuperuser
python manage.py collectstatic --noinput
waitress-serve --listen=0.0.0.0:8000 efrata.wsgi:application
```

Para generar la `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

### Probarlo con datos de demostración

Crea pacientes, médicos y movimientos **ficticios** para conocer el sistema. Úsalo solo en una computadora de prueba, nunca en la base real (el comando se niega si ya hay pacientes).

```bash
DEBUG=1 python manage.py migrate
DEBUG=1 python manage.py datos_demo
DEBUG=1 python manage.py runserver
```

En PowerShell, en lugar de `DEBUG=1` al inicio, escribe primero `$env:DEBUG=1`. Abre http://127.0.0.1:8000. Todos los usuarios de demostración tienen la contraseña `Efrata-Demo-2026`:

| Usuario | Rol |
|---|---|
| `recepcion`, `recepcion2` | Recepción |
| `caja` | Caja |
| `cierre` | Cierre y facturación |
| `contabilidad` | Contabilidad |
| `admin` | Administración |

### Configuración inicial

1. **Configuración del hospital:** nombre, dirección, teléfonos, RFC, WhatsApp de facturación, horario de cada turno (el tercero es opcional) y el descuento máximo que caja puede dar sin autorización.
2. **Catálogos:** áreas o especialidades; médicos con su clave de siempre (la que aparece en el Excel); estudios con precio, honorario médico, médico sugerido, preparación y, si es maquila, el proveedor y su costo; empresas y aseguradoras; y «¿cómo nos conoció?».
3. **Consecutivos (folios):** el número con que debe salir el siguiente pase.
4. **Usuarios:** uno por persona, nunca compartido, con su rol y su clave de 3 letras (la que sale en el pase y en la columna RECEP del concentrado). Marca *Es staff* solo a quien administre catálogos y usuarios.

### Importar el directorio actual

Importa el Excel del directorio **conservando el ID de cada paciente**, así los números que ya conocen siguen valiendo:

```bash
python manage.py importar_directorio "DIRECTORIO.xlsx" --prueba
python manage.py importar_directorio "DIRECTORIO.xlsx"
```

`--prueba` revisa el archivo y dice cuántos se crearían, sin guardar nada. La primera fila debe tener los encabezados (ID, PACIENTE o NOMBRE y apellidos, EMPRESA, ASEGURADORA, TITULAR, DIRECCIÓN o MUNICIPIO, TELÉFONOS, EMAIL, FECHA DE NACIMIENTO…; no importan acentos ni mayúsculas). Si el nombre viene en una sola columna se lee como en la base actual, *PATERNO MATERNO NOMBRE(S)*; si viene al revés, agrega `--nombre-primero`. Otras opciones: `--hoja NOMBRE` y `--actualizar` (completa datos vacíos de un ID que ya existe). Al terminar avisa qué nombres suenan igual para revisarlos en *Posibles duplicados*.

### Respaldos

```bash
python manage.py respaldar
```

Guarda una copia completa en `respaldos/` (o en `CARPETA_RESPALDOS`) y conserva las 30 más recientes. Se puede correr mientras recepción y caja trabajan. Prográmalo todos los días con el *Programador de tareas* de Windows (o `cron` en Linux) y copia la carpeta a otro disco o a una USB de vez en cuando. Para restaurar: detén el sistema, borra `datos/efrata.sqlite3-wal` y `datos/efrata.sqlite3-shm` si existen, reemplaza `datos/efrata.sqlite3` por la copia y vuelve a iniciarlo.

## Uso en la red del hospital

- Usa una computadora como servidor, siempre encendida. Las demás abren `http://IP-del-servidor:8000` y la IP va en `ALLOWED_HOSTS`.
- Para que arranque sola en Windows, crea una tarea en el *Programador de tareas* que, al iniciar el equipo, ejecute `waitress-serve` desde la carpeta del sistema con el entorno `.venv`.
- Abre el puerto en el firewall de Windows solo para la red privada. **No abras el puerto en el módem:** el sistema no debe verse desde internet.

**HTTPS dentro de la red (recomendado).** Con [Caddy](https://caddyserver.com) delante del sistema, las contraseñas viajan cifradas aunque sea red local. Ejemplo de `Caddyfile`:

```
efrata.local {
    tls internal
    reverse_proxy 127.0.0.1:8000
}
```

Inicia waitress solo para el propio equipo (`--listen=127.0.0.1:8000`), instala el certificado de Caddy en cada computadora (`caddy trust`) y haz que `efrata.local` apunte al servidor (en el DNS del módem o en el archivo `hosts` de cada equipo). Después, en `.env`:

```
HTTPS=1
DETRAS_DE_PROXY=1
ALLOWED_HOSTS=efrata.local
CSRF_TRUSTED_ORIGINS=https://efrata.local
```

SQLite alcanza de sobra para la carga de un hospital (el sistema la configura para que dos cajas cobrando a la vez no choquen). Si algún día se necesita PostgreSQL, instala `psycopg[binary]` y llena las variables `DB_*` de `.env`.

## Pruebas

```bash
python manage.py test
```

Revisan, entre otras cosas, que el folio no se repita ni se gaste en un cobro fallido, que no se pueda cobrar dos veces, los permisos de cada rol, los descuentos y anticipos, el pago directo al médico, el corte, las cancelaciones, el aviso de duplicados, la importación del directorio y las columnas del Excel.

## Pendientes por decidir

- ¿Las cajeras de la tarde pueden facturar? El sistema ya lo permite por usuario (ver *Roles*).
- ¿Quién cobrará en hospitalización, urgencias y rayos X? Cualquier usuario con el rol *Caja* puede hacerlo desde su área.
- Dejar de cobrar honorarios por fuera: el sistema ya distingue entre pago directo al médico (turquesa) y pago por el hospital (azul claro).
- El sistema guarda los datos fiscales y el número de factura, pero **no timbra**: el timbrado sigue en el sistema de facturación actual. Tampoco concilia contra el banco; el concentrado trae las referencias de TPV y transferencias para cuadrarlo.
- El texto legal del aviso de privacidad lo debe proporcionar el hospital.

## Estructura

| Carpeta | Contenido |
|---|---|
| `efrata/` | Configuración del proyecto Django. |
| `cuentas/` | Usuarios, roles y permisos, inicio de sesión, bitácora y seguridad. |
| `catalogos/` | Áreas, médicos, estudios y precios, empresas, configuración del hospital y folios. |
| `pacientes/` | Directorio, búsqueda tolerante a faltas de ortografía, duplicados e importación. |
| `operacion/` | Recepción, caja, pase, corte, concentrado, honorarios, facturas y respaldos. |
| `templates/`, `static/` | Pantallas, estilos y scripts (sin dependencias externas). |

La tipografía es Atkinson Hyperlegible Next (licencia SIL Open Font License, ver `static/fonts/OFL.txt`).
