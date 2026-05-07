# Instrucciones para instalar y correr la app Guardias Pasivas

## Resumen

La aplicacion es un servidor Python simple que publica paginas HTML y una API local.
No usa Django, Flask, Node ni dependencias externas. Solo requiere Python 3 y escribe los datos en una base SQLite llamada `guardias.db`.

Archivos principales:

- `server.py`: servidor web y API.
- `index.html`: pantalla principal de guardias.
- `agentes.html`: administracion de agentes.
- `usuarios.html`: administracion de usuarios.
- `resumen.html`: resumen anual.
- `login.html`: inicio de sesion.
- `guardias.db`: base de datos SQLite con usuarios, sesiones y datos cargados.

## Requisitos del servidor

- Windows Server o Linux.
- Python 3.10 o superior recomendado.
- Permitir acceso TCP al puerto `8080`, o al puerto que defina informatica si modifican `server.py`.
- La carpeta de la aplicacion debe tener permisos de escritura, porque SQLite necesita modificar `guardias.db`.

## Instalacion

1. Copiar todos los archivos del proyecto a una carpeta del servidor, por ejemplo:

   ```powershell
   C:\guardias_pasivas
   ```

2. Verificar Python:

   ```powershell
   python --version
   ```

3. Entrar a la carpeta:

   ```powershell
   cd C:\guardias_pasivas
   ```

4. Ejecutar el servidor:

   ```powershell
   python server.py
   ```

5. Desde el servidor se puede probar en:

   ```text
   http://localhost:8080
   ```

6. Desde otra PC de la red se debe abrir:

   ```text
   http://IP-DEL-SERVIDOR:8080
   ```

## Usuario inicial

Si la base de datos no tiene usuarios, el sistema crea un usuario administrador inicial.

Por defecto:

- Usuario/DNI: `admin`
- Clave: `admin123`

Para cambiar esos valores antes del primer inicio, definir variables de entorno:

```powershell
$env:GUARDIAS_USER="usuario_admin"
$env:GUARDIAS_PASS="clave_segura"
python server.py
```

Importante: esas variables solo se usan para crear el primer administrador cuando la tabla de usuarios esta vacia. Si ya existe `guardias.db` con usuarios, hay que cambiar usuarios desde la pantalla `usuarios.html` o editar la base con herramientas SQLite.

## Base de datos

La base de datos esta en el archivo:

```text
guardias.db
```

Recomendaciones:

- Si se quiere conservar la informacion actual, enviar tambien `guardias.db`.
- Si se quiere iniciar limpio, no enviar `guardias.db`; el sistema lo crea automaticamente al iniciar.
- Hacer backups periodicos copiando `guardias.db` con el servidor detenido, o usando una herramienta compatible con SQLite.
- No ejecutar dos instancias de `server.py` usando el mismo archivo `guardias.db`.

## Dejarlo corriendo en Windows Server

Para produccion conviene que informatica lo ejecute como servicio o tarea programada.

Opcion simple con Programador de tareas:

1. Crear una tarea que se ejecute al iniciar el servidor.
2. Programa:

   ```text
   python
   ```

3. Argumentos:

   ```text
   server.py
   ```

4. Iniciar en:

   ```text
   C:\guardias_pasivas
   ```

5. Configurar que se reinicie si falla.

Tambien pueden usar NSSM, WinSW o el mecanismo estandar que use el area de infraestructura para servicios Python.

## Firewall y red

Abrir el puerto `8080` en el firewall del servidor para las PCs autorizadas de la red interna.

Ejemplo en Windows, ejecutar como administrador:

```powershell
New-NetFirewallRule -DisplayName "Guardias Pasivas 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
```

Luego ingresar desde una PC cliente:

```text
http://IP-DEL-SERVIDOR:8080
```

## Seguridad recomendada

- Cambiar el usuario y clave inicial inmediatamente.
- Crear usuarios personales para cada operador.
- Restringir el puerto `8080` solo a la red interna o a las IP autorizadas.
- Si se publica fuera de la red interna, ponerlo detras de un proxy HTTPS con autenticacion y certificados administrados por informatica.
- Hacer backups de `guardias.db`.

## Prueba rapida de funcionamiento

1. Abrir `http://localhost:8080`.
2. Iniciar sesion.
3. Cargar o modificar agentes.
4. Generar o guardar guardias.
5. Cerrar y volver a abrir el navegador.
6. Confirmar que los datos siguen cargados.

Si esos pasos funcionan desde el servidor y desde una PC cliente, la aplicacion quedo operativa.
