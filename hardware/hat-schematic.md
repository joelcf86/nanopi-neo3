# HAT industrial NEXO-3 · notas de diseño

Placa "shield" que se encaja en el header de 26 pines del NEO3 y convierte al
equipo en un gateway de campo: **24 V**, **RS-485 aislado**, **RTC** y
protecciones de nivel industrial.

## 1. Diagrama de bloques

```
 24V ──[F1]──[D1 TVS]──┬── TPS54360 ── 5V ──┬── NEO3 (pin 2/4)
                       │                     └── B0505S ── 5V_ISO
                       └── GND

 NEO3 GPIO3_A4/A6 ── ADuM1201 ── ADM2587E ──[L1]──[F2]──[SM712]── A/B (J2)
      (UART1 TX/RX)                (aislado 2.5kV)        │
  (GPIO3_A5 RTS: no        DE/RE unidos = auto-direccion  120Ω + bias
   muxado por el DTBO del fabricante: no se usa)

 NEO3 GPIO2_D0/D1 (I2C0) ── 4k7 ── DS3231SN ── BT1 (CR2032)
```

## 2. Decisiones y valores

| Bloque | Decisión | Por qué |
|---|---|---|
| Entrada | 24 V nominal (9–36 V), TVS SMBJ33A, fusible 1.1 A | Típico en planta; el TVS recorta picos inductivos |
| 24→5 V | TPS54360 (60 V, 3 A) a 400 kHz | Margen ante sobretensiones; 5 V/3 A cubre NEO3 + SSD |
| Aislamiento | ADM2587E (2.5 kV) + B0505S-1W | Rompe bucles de tierra entre PLC y gateway |
| Terminación | 120 Ω con jumper + bias 680 Ω | Seleccionable: solo en los extremos del bus |
| Protección bus | SM712 + PTC 350 mA + choque 100 Ω | SM712 está pensado para RS-485 (±15 kV ESD) |
| RTC | DS3231SN (±2 ppm) + CR2032 | El RK805 del PMIC tiene RTC pero **sin pila**: el kernel arranca en 2016 hasta que NTP ajusta. El DS3231 mantiene la hora entre cortes y da temperatura |
| I2C | 4k7 a 3.3 V, bus a 100 kHz | El SoC solo tiene pull-ups débiles; el DTBO del fabricante deja el bus a **200 kHz** (verificar pull-ups a esa velocidad) |
| LEDs | Verde = MQTT, ámbar = Modbus | Diagnóstico en campo sin consola |

## 3. Presupuesto de potencia

| Carga | Típico | Pico |
|---|---|---|
| NEO3 idle | 1.2 W | — |
| NEO3 4×A53 + GbE | 3.5 W | 5.0 W |
| RS-485 (ADM2587E) | 0.15 W | 0.25 W |
| RTC + LEDs | 0.02 W | 0.03 W |
| **Total en 5 V** | **~3.9 W** | **~5.3 W** |
| Corriente en 24 V (η=85 %) | 0.19 A | 0.26 A |

Con 24 V/0.5 A (12 W) hay margen 4×. Con SSD USB3 añadir 1.5–2.5 W.

## 4. Reglas de layout

1. Plano de masa continuo en la capa 2; **una sola conexión** entre GND y
   GND_ISO (bajo el ADM2587E).
2. A/B como par diferencial de 120 Ω, lo más corto posible, sin stub.
3. El lazo del buck (TPS54360) mínimo: entrada → C9 → SW → L → C10 → GND.
4. Mantener el cristal del DS3231 lejos del buck y del oscilador del SoC.
5. El conector del header debe dejar libre el pad del pin 1 (no invertir).
6. Serigrafía: A/B, 24V, GND y "120Ω SOLO EXTREMOS".

## 5. Pinout del header usado

| Pin header | Señal NEO3 | Uso en el HAT |
|---|---|---|
| 1, 17 | 3V3 | pull-ups I2C, VCC DS3231 |
| 2, 4 | 5V | alimentación desde el buck |
| 6, 9, 14, 20, 25 | GND | referencia |
| 8 | GPIO3_A4 / UART1_TX | TX aislado |
| 10 | GPIO3_A6 / UART1_RX | RX aislado |
| 11 | GPIO3_A5 / UART1_RTS | **no usar**: el DTBO del fabricante no muxa RTS; DE/RE van unidos |
| 3 | GPIO2_D0 / I2C0_SDA | SDA RTC |
| 5 | GPIO2_D1 / I2C0_SCL | SCL RTC |
| 19 | GPIO3_A1 / SPI0_MOSI | HAT de radio (opcional) |
| 21 | GPIO3_A2 / SPI0_MISO | HAT de radio (opcional) |
| 23 | GPIO3_A0 / SPI0_CLK | HAT de radio (opcional) |
| 24 | GPIO3_B0 / SPI0_CS0 | HAT de radio (opcional) |

> **Verificar el pinout físico contra el esquema oficial del NEO3 antes de
> fabricar.** La numeración de arriba es la del header de 26 pines del NEO3 y
> debe confirmarse con continuidad en la placa real.
>
> **Estado real del bus I2C0 (medido el 2026-12-01):** el bus funciona a 200 kHz
> y responde un dispositivo en **0x51**. Se caracterizó: todas las celdas leen
> `0xFF` y cualquier byte escrito se lee idéntico, así que es una **memoria I2C
> tipo 24Cxx vacía**, no un RTC (un PCF8563 enmascara bits y cuenta segundos).
> No colisiona con el DS3231 (0x68). Si se quiere usar esa EEPROM para el ID del
> HAT, hay que confirmar el mapa de direcciones del chip antes de fabricar.

## 6. Riesgos del HAT

| Riesgo | Mitigación |
|---|---|
| Invertir A/B | Serigrafía + protección SM712 tolera inversión temporal |
| 24 V en el header | Diodo TVS + fusible; nunca conectar 24 V directo al NEO3 |
| Bucle de tierra | Aislamiento 2.5 kV; si no se aísla, usar solo en buses cortos |
| Corrosión en ambiente húmedo | Conformal coating en la cara inferior |
| Vibración | Borneras atornilladas + fijación mecánica del HAT |
