# comtcp 0.4.1 — corrección de agrupación

Parche incremental sobre v0.4.0. Sustituir bridge.py en ambos extremos; no modifica JSON, scripts ni protocolo TCP. La versión 0.4.0 sigue siendo compatible en red, pero se recomienda actualizar ambos extremos para probar la agrupación bidireccional.

El hilo TCP ahora registra el tiempo monotónico de llegada de cada trama. El agrupador utiliza ese tiempo, no el tiempo de consumo por el hilo serie. No vence por inactividad mientras queden tramas pendientes en la cola. Conserva el límite de tamaño, el corte por intervalos reales entre tramas y el descarte al perder la conexión. El máximo temporal es nominal y puede superarse si Windows suspende el hilo o hay trabajo en cola.

En el canal CAT de com2tcp.json y tcp2com.json:

    "coalesce_ms": 5,
    "coalesce_max_ms": 20

Si persisten separaciones por intervalos reales, probar 10/30 ms. Con 0 se deshabilita. No agrupar canales de control por esta vía; las tramas LINES se siguen procesando sin espera de agrupación.

28 pruebas superadas en Linux, incluidas tres nuevas regresiones: hilo retrasado con fragmento ya en cola, intervalo real superior al umbral, y corte del lote de ocho tramas. No probado físicamente con HHD/OmniRig. No garantiza que la aplicación lea todos los bytes de una sola vez ni corrige una excepción dentro de OmniRig.
