# Середовище для тестів логіки: компілятор C++ і PlatformIO.
FROM python:3.13-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir platformio==6.2.0
WORKDIR /project
COPY platformio.ini ./
RUN pio pkg install -e native
COPY lib lib
COPY test test
CMD ["pio", "test", "-e", "native"]
