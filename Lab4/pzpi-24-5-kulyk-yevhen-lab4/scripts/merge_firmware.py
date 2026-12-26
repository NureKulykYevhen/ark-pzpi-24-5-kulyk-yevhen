"""Об'єднує завантажувач, таблицю розділів і мікропрограму в один образ для Wokwi.

Без цього симулятор використовує типову таблицю розділів, у якій немає розділу буфера.
"""

Import("env")  # noqa: F821 – функцію та змінну env надає PlatformIO

parts = [part for image in env["FLASH_EXTRA_IMAGES"] for part in image]  # noqa: F821
command = [
    '"$PYTHONEXE"',
    '"$OBJCOPY"',
    "--chip esp32 merge_bin --flash_mode dio --flash_size 4MB",
    '-o "$BUILD_DIR/merged.bin"',
    *(f'"{part}"' for part in parts),
    '$ESP32_APP_OFFSET "$BUILD_DIR/${PROGNAME}.bin"',
]
env.AddPostAction("$BUILD_DIR/${PROGNAME}.bin", " ".join(command))  # noqa: F821
