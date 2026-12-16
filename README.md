# Kukulcán — Gestión de Pagos Periódicos y Ahorro CoDi®

Aplicación web progresiva (PWA) responsiva para **PC, tablet y móvil** que divide suscripciones, rentas y servicios periódicos en cuotas diarias accesibles y permite apartar o cobrar en grupo **directamente entre cuentas bancarias en México mediante CoDi® vía la API de Pey**, sin comisiones y sin intermediar ni retener fondos.

Desarrollada como proyecto independiente para **Hackatón México 2026** (organizado por Pey, AI Builders México y SpaceXAI).

---

## Arquitectura y 6 Secciones Principales

1. **Inicio:** Indicador semicircular de progreso, dinero ahorrado total (con opción de ocultar saldo), filtro de alcance (`Todas` / `Individual` / `Grupal`), racha diaria, selector de plan (**Forma Pluma** equitativa vs. **Forma Serpiente** variable con semilla reproducible y suma exacta, siempre con margen de corte anticipado `-1 día`), carrusel de próximos días, botón directo **Pagar con CoDi** (cobro consolidado del Plan diario completo con reparto automático al acreditarse) y carrusel rankeable de pagos periódicos.
2. **Pagos:** Totales separados entre **Cuenta Individual** y **Cuenta Grupal**, filtros por categoría, alta de nuevos pagos con **8 plantillas genéricas libres de marcas de terceros** (`Streaming`, `Música`, `Agua`, `Luz`, `Internet`, `Gas`, `Renta`, `Comida`), control de participantes (`2–10` personas), pila visual de avatares en pagos grupales y límite estricto de cupo con confirmación explícita para ampliar el plan.
3. **Tarjetas y fondos:** Administración de fondos destino (individual y grupal), vinculación de cuenta bancaria (CLABE interbancaria validada con algoritmo Banxico o últimos 4 dígitos), registro opcional en Pey/Banxico (`POST /bank-account`) e **Historial de movimientos**.
4. **Amigos:** Búsqueda por **ID público de usuario** (`KK-XXXXXX`), lista de amigos con perfil individual (racha y tira de 7 días), e invitación visual en un clic a pagos grupales.
5. **Perfil:** Personalización de nombre, ID único copiable, 3 avatares ilustrados propios o carga de **foto de perfil personalizada** (redimensionada localmente a `320×320` JPEG y validada en servidor), racha y tabla comparativa.
6. **Ajustes y privacidad:** Preferencias de ahorro y sonido, reinicio del tutorial guiado interactivo (arrastrable y sin obstruir el objetivo), cierre de sesión, **Aviso de privacidad (LFPDPPP)**, **Aviso legal y propiedad intelectual (LFPPI/LFDA)** y **Términos y condiciones de uso** (9 cláusulas bajo marco legal mexicano).

---

## Integración Real con CoDi® (Pey API) y Seguridad

- **Mensajes de cobro reales:**
  - `POST /codi/qr` — Códigos QR CoDi® individuales, grupales multipago (monto fijo o abierto `$0`) y de Plan diario completo. Respeta la vigencia mínima oficial (`0` sin expiración o `360–604800` segundos).
  - `POST /codi/pn` — Notificaciones Push CoDi® a celular de 10 dígitos.
  - `POST /bank-account` y `GET /bank-account/:id` — Registro y consulta de estatus CoDi® de cuentas CLABE.
  - `GET /transaction/codi/qr/:id` — Sincronización directa de transacciones pagadas (botón **Ya pagué — Confirmar**).
- **Reacción automática vía Standard Webhooks (`POST /webhooks/pey`):**
  - Verificación criptográfica HMAC-SHA256 con protección anti-replay y **idempotencia** por `transactionId` en SQLite (`contributions`).
  - **Fail-closed:** si `PEY_WEBHOOK_SECRET` no está configurado en `.env`, el endpoint público responde `503` y rechaza cualquier intento sin firma.
  - Procesa `codi.qr.payment_received`, `codi.pn.payment_received` y `bank.account.updated`.
- **Seguridad y privacidad del usuario:**
  - Contraseñas hasheadas con sal criptográfica y sesiones `HttpOnly; SameSite=Lax` (con bandera `Secure` automática detrás de `X-Forwarded-Proto: https`).
  - Cifrado en reposo (`HMAC-SHA256-CTR-EtM-v1`) para `clabe`, `tax_id` y `phone` en SQLite usando clave local `.kukulcan_key` (excluida de Git).
  - **Enmascaramiento en red:** las respuestas HTTP nunca devuelven CLABE completa, RFC ni el payload interno crudo de Pey; las rutas públicas de enlaces compartidos (`/?qr=ID`) solo exponen datos mínimos del QR y bloquean solicitudes `PUSH`.
  - Protección CSRF por cabecera `Origin`, limitación de intentos (rate limiting) en inicio de sesión y registro (`429`), cabeceras de seguridad (`CSP`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `COOP`, `CORP`), límite de cuerpo HTTP (`1 MB` -> `413`), bloqueo de *Path Traversal* y bloqueo de SVG/scripts en avatares cargados.
  - Ninguna credencial (`.env`, `PEY.API.KEY`, `PEY_WEBHOOK_SECRET`, `.kukulcan_key`) se incluye en el repositorio ni se expone al navegador.

---

## Instrucciones de Prueba (Hackatón México)

### 1. Requisitos e instalación
- Python 3.10 o superior.
- Instalar dependencias:
  ```bash
  pip install -r requirements.txt
  ```

### 2. Configurar variables de entorno
Crea un archivo `.env` en la raíz del proyecto (nunca lo subas a Git):
```env
PEY.API.KEY=sk_live_o_test_de_tu_cuenta_pey
PEY_WEBHOOK_SECRET=whsec_tu_secreto_de_webhook_de_pey
```
*(Opcionales: `KUKULCAN_PORT=8000`, `KUKULCAN_ENABLE_DEMO_WEBHOOK=0` para desactivar el simulador local de pruebas en modo productivo.)*

### 3. Iniciar la aplicación
```bash
python main.py
```
Abre `http://127.0.0.1:8000` en tu navegador. También puedes presionar **Esc** en cualquier momento para cerrar menús o ventanas emergentes.

### 4. Flujo de prueba recomendado (2 minutos)
1. **Acceso:** En la pantalla inicial haz clic en **Entrar como usuario de prueba** (o crea una cuenta nueva con correo y contraseña). Sigue u omite el tutorial guiado interactivo.
2. **Explorar planes diarios:** En **Inicio**, alterna entre **Pluma** y **Serpiente**, cambia la semilla aleatoria y comprueba que la suma total se conserva exacta con el corte `-1 día`.
3. **Vincular un fondo bancario:** Ve a **Tarjetas**, haz clic en **Vincular cuenta bancaria** sobre `Fondo Personal`, selecciona tu banco e ingresa una CLABE válida de 18 dígitos (o últimos 4 dígitos). Para enrutar a esa CLABE específica en Pey, marca *Activar cobros CoDi directos en esta CLABE*.
4. **Generar un cobro CoDi® real:** En **Inicio** (o desde cualquier tarjeta en **Pagos**), haz clic en **Pagar con CoDi** o **QR Grupal CoDi**, elige monto (recomendado `$1.00 MXN` para la primera verificación real) y confirma. Se llamará en vivo a `POST /codi/qr` (o `POST /codi/pn`) y se renderizará el código QR CoDi® real junto con el enlace compartible `/?qr=ID`.
5. **Confirmar acreditación:**
   - **Con pago real y webhook:** Expón el puerto local por HTTPS (por ejemplo, Cloudflare Tunnel o ngrok), registra `https://<tu-dominio>/webhooks/pey` en `pey.build`, pega `PEY_WEBHOOK_SECRET` en `.env` y escanea el QR desde tu app bancaria. El saldo y la racha se actualizarán automáticamente.
   - **Con pago real sin túnel público:** Después de pagar desde tu app bancaria, haz clic en **Ya pagué — Confirmar** para sincronizar directamente con Pey (`GET /transaction/codi/qr/:id`).
   - **Verificación local del pipeline de webhooks:** Dentro del modal del QR, abre *Simular confirmación de pago (modo demostración)* para ejecutar una petición firmada internamente con Standard Webhooks y verificar la acreditación idempotente.
6. **Pruebas automatizadas:**
   ```bash
   python -m unittest discover -s tests -v
   ```

---

## Declaración de Componentes Previos o de Terceros

En cumplimiento con las reglas oficiales de **Hackatón México 2026**, se declaran los componentes externos utilizados:

| Componente | Uso en Kukulcán | Licencia / Proveedor |
|---|---|---|
| **Pey API** (`api.pey.mx`) | Generación de mensajes de cobro CoDi® (QR y Push), registro de cuentas bancarias y consulta de transacciones. | Servicio oficial del concurso (sujeto a Términos del API de Pey) |
| **Python 3 Standard Library** | Servidor HTTP (`http.server`), `sqlite3`, `hmac`, `hashlib`, `secrets`, `urllib`. | PSF License |
| **`requests`** | Cliente HTTP seguro del lado del servidor hacia la API de Pey. | Apache 2.0 |
| **`python-dotenv`** | Carga local de variables desde `.env` en el servidor. | BSD-3-Clause |
| **`qrcode-generator` 1.4.4** (CDN) | Renderizado SVG del código QR CoDi® en el navegador. | MIT |
| **Google Fonts (`Unbounded` y `Plus Jakarta Sans`)** | Tipografías de encabezados e interfaz. | SIL Open Font License (OFL) |
| **Activos propios** | Código fuente completo, 8 íconos SVG de categorías genéricas, 3 avatares ilustrados, logotipo de Kukulcán y diseño UI. | Originales del proyecto |

*Nota sobre IA:* Se utilizaron herramientas de asistencia con inteligencia artificial para acelerar el desarrollo, pruebas y revisión de código conforme a lo permitido por la convocatoria de Hackatón México 2026.

---

## Aviso Legal y Prelación

Kukulcán **no es una institución bancaria ni una ITF** y no capta ni retiene dinero. CoDi® es marca registrada del Banco de México. El uso de este proyecto se rige, en orden de prelación, por la legislación mexicana aplicable, los Términos del API de Pey y las Reglas Oficiales de Hackatón México 2026.
