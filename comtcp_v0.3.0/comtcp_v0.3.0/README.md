# com2tcp / tcp2com v0.3.0

Puente serie multiplexado para una estación remota. Python 3.10+, pyserial. Una conexión TCP full duplex con múltiples canales y autenticación mutua PBKDF2/HMAC; TLS opcional. Sustituye íntegramente la v0.2.0. Conserva el protocolo v2 y los backends anteriores. Usar la misma versión en ambos extremos para contar con la nueva telemetría. No se instala ningún controlador automáticamente al ejecutar los puentes.


## Puesta en marcha mínima: COM6–COM7 hacia un FT-2000 remoto

No se necesita hub4com, multiplexer.bat ni instalar otro puente de puertos. Se presupone que COM6 y COM7 ya funcionan como par virtual en el cliente. No abrir los mismos puertos desde otras aplicaciones. El servidor Windows abre directamente el puerto CAT remoto (COM3 es un ejemplo, editar si no coincide).

```text
cat_test.py -> COM6 <-> COM7 -> com2tcp.py == TCP 9000 ==> tcp2com.py -> COM3 -> FT-2000
```

1. En cliente y servidor, instalar Python 3.10+ y `python -m pip install -r requirements.txt` dentro del ambiente que se usa para ejecutar los programas. No es necesario reiniciar.
2. Editar `com2tcp.json` en cliente y `tcp2com.json` en servidor: misma keyword aleatoria larga; mismo ID 1; ajustar el puerto remoto real. Los ejemplos iniciales configuran 38400, 8N2, handshake none. Igualar al FT-2000 real (menú CAT RATE). Para prueba manual sin handshake, CAT RTS debe permitir operar sin RTS activo; revisar menú CAT RTS. No modificar la radio a distancia si no es seguro. Inhibir TX físicamente y desconectar CW/PTT durante las pruebas.
3. Para aislar el equipo de radio, detener todo proceso que abra su COM y ejecutar **en el servidor**, por ejemplo `python cat_test.py --port COM3 --count 2`. Debe responder FA e IF antes de probar TCP. Cerrar el comprobador.
4. En servidor, detener cualquier hub4com u otro proceso que use el mismo puerto serie o TCP 9000. Ejecutar `python tcp2com.py --config tcp2com.json --port 9000 --verbose` (o `servidor.cmd 9000 --verbose`). Si se utiliza ZeroTier u otra VPN, limitar el acceso a su red de confianza; opcionalmente pasar `--bind IP_LOCAL_VPN` al servidor. TLS sigue disponible en los JSON; HMAC autentica la sesión pero no cifra el tráfico.
5. En cliente, ejecutar `python com2tcp.py --config com2tcp.json --ip zt-lu7dz --port 9000 --verbose` (o `cliente.cmd zt-lu7dz 9000 --verbose`). Esperar en ambos extremos `TCP authenticated`, `serial UP` y `remote UP`. Confirmar que el puerto TCP y el nombre de host corresponden al servidor Python, no al de hub4com.
6. En otra consola del cliente ejecutar `python cat_test.py --port COM6 --count 5` (o `prueba-cat.cmd COM6 --count 5`). Envía únicamente FA; e IF;, espera una respuesta por consulta, registra RTT y errores. `--count 0` repite hasta Ctrl+C, `--baud` y `--stopbits` ajustan los parámetros del puerto, `--timeout` y `--delay` están en segundos. No usar CR/LF. RTS/DTR se configuran en falso antes de abrir; algunos controladores pueden provocar un transitorio al abrir. La prueba no verifica CW/PTT ni decodifica todos los campos IF.
7. Examinar logs de ambos puentes. Con `--verbose`, se muestran DATA con los bytes reales y LINES con estados, además de errores y disponibilidad. Sin `--verbose` se muestran cambios de disponibilidad y resúmenes periódicos (10 s en los JSON de inicio).

**Señales**: la configuración principal usa `com0com_extended=true` en el cliente y requiere las seis señales. El puente existente debe implementar GET/SET_MODEM_CONTROL (OUT1/OUT2) y mapear de forma independiente CTS=rrts, DSR=rdtr, DCD=rout1, RI=rout2 del lado de la aplicación. Si es com0com, consultar `list` y las instrucciones Windows más abajo; no recrear el par operativo. No se puede asegurar la compatibilidad de un puente cuyo controlador no se conoce. Si falla la extensión, existe un perfil **explícitamente parcial** `examples/com2tcp.basic.json` y `examples/tcp2com.basic.json`. Editar keyword/COM y usar AMBOS perfiles a la vez mediante `--config`. Conserva TX/RX, RTS/DTR y CTS/DSR, omite DCD/RI; solo diagnóstico, no solución final para el manipulador.

**Diagnóstico**: `serial unavailable` indica error de apertura o backend/IOCTL; `TCP connect failed` indica red/listener; `connection rejected` indica autenticación/configuración/protocolo; `DATA` en servidor TCP->serial sin DATA de retorno indica que no se está recibiendo respuesta de la radio. `Test-NetConnection zt-lu7dz -Port 9000` en PowerShell comprueba alcance TCP, no autenticación. Un cliente Python no es interoperable con hub4com.

**Pruebas de esta versión:** 15 pruebas automatizadas en Linux, incluyendo integración TCP/TLS con PTY y pruebas del analizador CAT con puerto simulado. No se dispone aquí del driver COM6–COM7, PySerial instalado ni del FT-2000 físico. No se ha validado el backend COM real o la temporización de las señales.

## Estado y límites

- Windows: com0com con cableado virtual explícito de OUT1/OUT2. Requiere driver compatible con los IOCTL MCR. No probado físicamente aquí.
- Debian: vtty (/dev/vtmx, /dev/ttyVn), permite inyectar las cuatro entradas de módem y recibir eventos de RTS/DTR. El módulo es externo, experimental; su autor advierte sobre errores de locking, flujo no probado y falta de TIOCMIWAIT/TIOCGICOUNT. Máximo 16 puertos por módulo upstream. No compilado/cargado en este entorno. Si no compila con su kernel, no se debe simular una capacidad inexistente: use el perfil de hardware o adapte el driver.
- macOS: no se verificó un controlador puramente virtual con seis líneas independientes. El perfil `dual_uart` necesita tres UART USB físicos por canal (o interfaces equivalentes de un adaptador multicanal). Es un puerto local normal, NO virtual puro. También disponible como alternativa Windows/Debian. Su viabilidad eléctrica y API debe comprobarse en banco; no hay certificación macOS. Para virtual nativo haría falta un driver SerialDriverKit firmado y autorizado, no incluido.
- En tcp2com se usa una UART física de seis señales completas por canal. Un puerto virtual remoto también es posible si el controlador y su cableado emulan exactamente la dirección y las seis señales exigidas; verificarlo antes de usar.
- `require_all_lines: true` (por defecto) exige mapas completos en ambos extremos y rechaza PTY. Los perfiles `test` solamente verifican datos y declaran `false`. Validar un mapa no demuestra que un controlador físico implemente todas las señales: ejecutar la prueba de banco.
- Los cambios de configuración de la aplicación (velocidad, paridad, etc.) no se negocian dinámicamente; la configuración de la UART remota es la del JSON. Vtty recibe eventos de termios pero no los reenvía. Configure la aplicación con los mismos parámetros que el dispositivo; para FT-2000 el ejemplo de inicio usa 8N2.
- `handshake: none` en modo estricto: RTS/DTR quedan bajo control manual y CTS/DSR/DCD/RI quedan disponibles a la aplicación. RTS/CTS automático y DTR/DSR automático compiten por esas salidas; XON/XOFF consume bytes de control. Se conservan los modos parciales de v0.1.0 con `require_all_lines: false`, pero no son perfiles para manipulador.
- Señales son estados lógicos, no voltajes. `cd` en el código y JSON es DCD. No se transportan BREAK ni errores de UART. No se promete temporización de CW: el backend UART sondea (2 ms en ejemplos); vtty entrega eventos del driver, pero TCP, USB, OS, colas, reintentos y buffers pueden retrasar o perder pulsos cortos. Sin temporización determinista. No se garantizan apertura múltiple simultánea de un puerto, ni transición al cerrar una aplicación si el driver no informa ese cambio. Una aplicación por puerto; diferentes canales simultáneos.

## 1. Instalación Python

Windows (CMD; no PowerShell requerido):

```bat
scripts\install-python-windows.cmd
.venv\Scripts\python.exe -m serial.tools.list_ports -v
```

Debian (instalar primero python3-venv; instalador vtty también lo instala) y macOS (Python 3.10+ instalado):

```sh
bash scripts/install-python.sh
.venv/bin/python -m serial.tools.list_ports -v
```

Cambie `CAMBIAR_ESTA_CLAVE` por la misma clave aleatoria larga en los JSON de ambos extremos. Genere una, por ejemplo, con `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Proteja los archivos JSON contra lectura por terceros. No se transmite la clave; autenticación por desafío y respuesta. Habilite TLS o use VPN confiable; HMAC del handshake NO cifra ni autentica las tramas posteriores por sí solo.

## 2. Windows: com0com

Descarga oficial: https://sourceforge.net/projects/com0com/files/com0com/ . Use una versión firmada aceptada por su Windows; el paquete firmado histórico no funciona en todas las configuraciones modernas de Secure Boot. No desactive la seguridad del sistema para instalarlo. Si no carga, utilice una solución de hardware y verifique la prueba de banco.

Abra CMD como administrador para crear pares NUEVOS, con nombres COM libres. Los scripts admiten como tercer argumento la ruta real a setupc.exe si no coincide con la predeterminada.

```bat
scripts\create-com0com-pair.cmd COM20 COM21
scripts\create-com0com-pair.cmd COM22 COM23
```

Equivalente manual en setupc:

```
install PortName=COM20,cts=rrts,dsr=rdtr,dcd=rout1,ri=rout2 PortName=COM21,cts=rrts,dsr=rdtr,dcd=rout1,ri=rout2
list
```

Si ya existe un par, no lo recree. Ejecute `list`, identifique sus nombres CNCAx/CNCBx y use `change CNCAx cts=rrts,dsr=rdtr,dcd=rout1,ri=rout2` y lo mismo para CNCBx (verifique la ayuda de su versión). Las señales se cablean a las salidas del otro extremo del par: `rrts`, `rdtr`, `rout1`, `rout2`. La aplicación abre COM20 y COM22; com2tcp abre COM21 y COM23. OUT1 y OUT2 se manejan vía IOCTL_SERIAL_GET/SET_MODEM_CONTROL (MCR), no son pines de una UART RS-232 física. Verifique que el driver instalado realmente los implementa. Cada puerto local tiene `com0com_extended: true`.

Ejecutar (en CMD normal):

```bat
scripts\tcp2com-windows.cmd 9000 examples\tcp2com.windows.json
scripts\com2tcp-windows.cmd radio.midominio.net 9000 examples\com2tcp.windows.json
```

Ejecute cada comando en su respectiva máquina. No abra el puerto de com2tcp en un programa de radio.

## 3. Debian: vtty

Fuente: https://github.com/anszom/vtty . Lea las advertencias del mantenedor. No se incluye el módulo ni se garantiza compilación en su kernel.

```sh
bash scripts/install-vtty-debian.sh
# Cerrar sesión, volver a entrar para aplicar grupo dialout.
ls -l /dev/vtmx
bash scripts/install-python.sh
```

El instalador clona el módulo (o reutiliza el repositorio local indicado como argumento), registra el commit, compila para el kernel en ejecución, instala y carga el módulo. Si Secure Boot exige firma, firme según la política del sistema o utilice el perfil de hardware. No desactive Secure Boot. Tras reiniciar se puede requerir `sudo modprobe vtty` de nuevo. Revise permisos del grupo dialout también para los `/dev/ttyUSB*` remotos.

```sh
bash scripts/tcp2com-debian.sh 9000 examples/tcp2com.debian.json
bash scripts/com2tcp-debian.sh radio.midominio.net 9000 examples/com2tcp.debian.json
```

com2tcp abre /dev/vtmx por canal; vtty crea /dev/ttyV0, /dev/ttyV1, etc. El número puede cambiar. Los ejemplos publican enlaces `/tmp/comtcp-cat` y `/tmp/comtcp-rotator`, impresos en telemetría. Configure las aplicaciones con esas rutas o con el ttyV real. Los enlaces no sustituyen archivos existentes. Tras un SIGKILL, si queda un enlace propio obsoleto, compruebe `ls -l` y que no hay otra instancia activa antes de eliminarlo manualmente. Si un puerto virtual se destruye y recrea, las aplicaciones con descriptor antiguo deberán reabrirlo. El código consume eventos TAG_SET_MODEM y escribe la máscara de entradas mediante ioctl TIOCMSET. No usa tty0tty, que puede acoplar señales DCD/DSR. No use socat/PTY para este requisito.

## 4. macOS (y alternativa universal): hardware USB-UART

Instale o utilice un controlador VCP FTDI compatible con su versión de macOS, Intel/Apple Silicon: https://ftdichip.com/drivers/vcp-drivers/ . Compruebe la detección y las seis señales; que aparezca `/dev/cu.*` no certifica el comportamiento de RI/DCD. No desactive SIP ni Secure Boot. No se requiere com0com ni un kext virtual. En Windows/Debian la misma arquitectura utiliza los VCP respectivos.

Por canal necesita un UART A para la aplicación, B para com2tcp (datos + dos salidas), C para com2tcp (dos salidas auxiliares). Seleccione módulos UART TTL con TODAS las señales necesarias accesibles; no sirven los módulos con sólo TX/RX/GND ni los cables null-modem que unen DSR/DCD. FT232R es un ejemplo de chip con esos pines, no se garantiza que cualquier placa los exponga. Consulte datasheet y driver. Todos los módulos en el mismo equipo de control; un adaptador multicanal puede sustituir B y C si expone las señales. Use igual nivel lógico VCCIO compatible y masa común, NO conecte las alimentaciones de módulos entre sí. No mezcle niveles TTL con RS-232 de tensión bipolar; en caso de duda haga revisar el circuito. No conecte dos salidas juntas.

| Salida | Entrada |
|---|---|
| A TXD | B RXD |
| B TXD | A RXD |
| A RTS# | B CTS# |
| A DTR# | B DSR# |
| B RTS# | A CTS# |
| B DTR# | A DSR# |
| C RTS# | A DCD# |
| C DTR# | A RI# |
| GND | GND A/B/C |

En FT232R las señales con # son activas bajas. Conecte por nombre de pin, confirme polaridad. C no transporta datos. Las entradas no utilizadas de B y C no deben quedar en estados eléctricamente indeterminados; seguir recomendaciones del fabricante. No conecte los equipos de radio hasta aprobar las pruebas de banco.

```sh
ls /dev/cu.*
.venv/bin/python -m serial.tools.list_ports -v
```

Edite `examples/com2tcp.macos.json`: `application_port` = A (lo abre la aplicación, no el bridge), `device` = B, `aux_device` = C. Use rutas reales; los nombres BRIDGE/APP en el ejemplo son marcadores. Configure los puertos con el mismo baudrate y formato. Para el servidor edite `examples/tcp2com.macos.json` con los puertos físicos conectados a los dispositivos remotos.

```sh
bash scripts/tcp2com-macos.sh 9000 examples/tcp2com.macos.json
bash scripts/com2tcp-macos.sh radio.midominio.net 9000 examples/com2tcp.macos.json
```

Para hardware en Debian/Windows use `examples/com2tcp.debian.hardware.json` o `examples/com2tcp.windows.hardware.json` con el script de arranque correspondiente. El perfil es `dual_uart`. En Debian puede usar nombres estables `/dev/serial/by-id/` cuando existan.

Alternativa si se exige virtualización estricta en una Mac: ejecutar tanto la aplicación de radio como com2tcp en una VM Debian/Windows con el driver correspondiente. Esto NO crea un puerto serie para aplicaciones nativas del host macOS. Para eso se requiere un controlador nativo adicional, fuera del alcance de este paquete Python.

## 5. Configuración y ejecución

Los scripts se sitúan en la raíz del paquete; las rutas relativas de configuración se resuelven allí. Los argumentos opcionales extra (`--verbose`, `--bind ...` para el servidor) se colocan después del config. Puede usar `PYTHON` para indicar otro ejecutable Python.

Ejemplo de cliente Windows para un canal:

```json
{"keyword":"REEMPLAZAR_CON_CLAVE_ALEATORIA_LARGA","ports":[{"id":1,"name":"KEYER","backend":"serial","device":"COM21","application_port":"COM20","com0com_extended":true,"baudrate":9600,"bytesize":8,"parity":"N","stopbits":1,"handshake":"none","poll_ms":2,"require_all_lines":true}]}
```

Servidor para el mismo canal:

```json
{"keyword":"REEMPLAZAR_CON_CLAVE_ALEATORIA_LARGA","ports":[{"id":1,"name":"KEYER","device":"COM3","baudrate":9600,"bytesize":8,"parity":"N","stopbits":1,"handshake":"none","poll_ms":2,"safe_outputs":{"rts":false,"dtr":false},"arm_on_low":["rts","dtr"]}]}
```

- Los `id` deben coincidir en ambos extremos; cada uno es independiente. Nombres, dispositivos y baudrate son configurables. `poll_ms` es 1–1000 ms (objetivo de sondeo, no garantía). `application_port` es una referencia documental.
- `read_lines` y `write_lines` permiten definir explícitamente los mapas. Clave = nombre lógico en red, valor = señal del backend local. Por defecto los mapas se derivan del backend. El protocolo comprueba conjuntos de señales, no cableado físico.
- `retry_seconds` por defecto 2; `queue_frames` por defecto 128; `telemetry_seconds` por defecto 30. Heartbeat tras 2 s sin transmisión; sesión se cierra tras 8 s sin tramas completas. No es un watchdog de seguridad para PTT.
- Conexión perdida o cola desbordada: se descartan tramas de sesión antigua, se aplican salidas seguras y se resincroniza. Un puerto abierto que falla reinicia la sesión TCP. Las aplicaciones pueden necesitar reabrir su puerto. El servidor escucha por defecto en 0.0.0.0:9000; permite `--bind`.
- `safe_outputs` indica el estado lógico de salidas al desconectar. `arm_on_low` impide la activación inicial tras reconexión hasta observar false. Los ejemplos de servidor lo habilitan para RTS/DTR; puede no corresponder a todas las polaridades. Compruebe el estado de reposo con el equipo desconectado; no cambie la protección sin verificar. Abrir/cerrar ciertos UARTs puede generar transitorios.
- Una aplicación puede cambiar RTS/DTR; la otra dirección transporta CTS/DSR/DCD/RI. No se trata de seis salidas controlables por la aplicación.

Ejecución directa en cualquier SO:

```sh
python tcp2com.py --config mi-servidor.json --port 9000
python com2tcp.py --config mi-cliente.json --ip radio.midominio.net --port 9000
```

### TLS

En servidor agregue `"tls":{"enabled":true,"certfile":"server.pem","keyfile":"server-key.pem"}`. En cliente agregue `"tls":{"enabled":true,"cafile":"ca.pem","server_hostname":"radio.midominio.net"}`. Certificado emitido por CA confiable o CA privada instalada y nombre SAN apropiado. No se deshabilita la validación de certificados. No incluimos claves ni certificados de producción. Si no utiliza TLS, use una VPN y restrinja acceso al puerto por firewall.

## 6. Pruebas

```sh
python -m unittest discover -s tests -v
```

Pruebas automatizadas: autenticación, fragmentación, colas, rearmado, perfiles estrictos, máscara vtty simulada, 16 combinaciones de las salidas dual_uart simuladas, TCP y TLS de dos canales con reconexión sobre PTY en Linux. Consulte test-results.txt. No se ha ejecutado con drivers reales.

### Prueba física extremo a extremo (sin radio)

Utilice `verify_lines.py`. En cada canal, sustituya el equipo remoto por un fixture compuesto por dos UARTs: la UART abierta por tcp2com juega el rol A de la tabla de cableado anterior; el fixture abre B y C. El fixture lee CTS/DSR (reflejan RTS/DTR remotos) y produce RTS/DTR en B y C para devolver cuatro señales independientes hacia A. No conecte un transmisor, rotor ni otro equipo a los puertos de prueba. Ambos puentes deben estar conectados y el canal UP. Configure 8N1 y baudrate igual a `--baud`. Cierre las aplicaciones que normalmente usan ese canal.

En la máquina remota, ejecute primero (ejemplo Windows):

```bat
.venv\Scripts\python.exe verify_lines.py fixture --port COM31 --aux COM32 --baud 9600 --bench-only
```

En la máquina de control (ejemplo macOS):

```sh
.venv/bin/python verify_lines.py app --port /dev/cu.usbserial-APP1 --baud 9600 --bench-only
```

En Windows local use COM20, en Debian `/tmp/comtcp-cat` o ttyV real. Se comprueban cuatro combinaciones RTS/DTR y dieciséis CTS/DSR/DCD/RI, con datos binarios de sincronización en ambos sentidos. El script es una prueba de estados estacionarios, NO de ancho de pulsos, jitter ni aislamiento entre canales bajo saturación. Repetir por canal y luego comprobar con instrumental: pulsos de 10/20/40/60 ms, carga simultánea de CAT, latencia variable, desconexión, recuperación y polaridad. Ante error se detiene y devuelve código distinto de cero. `--bench-only` es confirmación explícita del modo de prueba, no un interlock físico.

**Seguridad PTT/CW**: no instalar en una estación operativa sin watchdog de hardware independiente y límite de transmisión. Un enlace TCP no es un mecanismo de tiempo real, y la ventana de fallo de 8 s es demasiado larga para usarla como protección exclusiva. Recomendación para CW fiable: enviar elementos o texto al manipulador remoto y generar los tiempos localmente. Si se usa extensión de líneas para CW, medir pérdida de flancos, jitter y latencia antes de autorizar uso real. No reenviar automáticamente comandos antiguos.

## 7. Referencias externas

- com0com: https://sourceforge.net/projects/com0com/ ; mapeo OUT1/OUT2 en https://github.com/tanvir-ahmed-m4/com0com
- Windows IOCTL: https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddser/ni-ntddser-ioctl_serial_get_modem_control
- vtty: https://github.com/anszom/vtty ; interface: https://raw.githubusercontent.com/anszom/vtty/master/vtty.h
- Apple: https://developer.apple.com/documentation/serialdriverkit/iouserserial/setmodemstatus
- FTDI: https://ftdichip.com/drivers/vcp-drivers/ ; https://www.ftdichip.com/Support/Documents/DataSheets/ICs/DS_FT232R_V212.pdf
