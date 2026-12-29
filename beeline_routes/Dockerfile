ARG BUILD_FROM
FROM ${BUILD_FROM}
RUN apk add --no-cache python3 py3-pillow py3-paho-mqtt
COPY app /app
WORKDIR /app
CMD ["python3", "-u", "/app/server.py"]
